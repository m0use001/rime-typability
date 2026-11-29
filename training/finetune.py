"""M3 微调 + 门控：反馈样本加权 MLE + replay 防遗忘 + 留出集门控发布。

用法：
    python finetune.py --feedback data/feedback.jsonl --steps 600

流程：
1. 基线：当前 model.pt 在留出集（data/pairs_holdout.jsonl）上评 top-1
2. 微调：反馈样本（w 加权）+ replay（pairs.jsonl 混采防遗忘），小步数小学习率
3. 门控：微调后在同一留出集重评；top-1 不降才发布（备份旧版为 model_prev.pt）
"""

import argparse
import math
import random
import sys
import time
from pathlib import Path

import torch

from dataset import Vocab, load_pairs, make_batch
from model import Config, Model
from feedback import load_samples


def eval_top1(model, recs, vocab, device, batch=96, max_n=300):
    """贪心 top-1 命中率（走 ONNX 太绕，这里直接 torch 前向 + 逐 token argmax）。"""
    model.eval()
    recs = recs[:max_n]
    hit = 0
    with torch.no_grad():
        for i in range(0, len(recs), batch):
            chunk = recs[i:i + batch]
            for r in chunk:
                b = make_batch([r], vocab, device)
                dec = [vocab.bos]
                for _ in range(64):
                    logits = model(b["char_ids"], b["syl_tok"],
                                   torch.tensor([dec], device=device))
                    nxt = int(logits[0, -1].argmax())
                    if nxt == vocab.eos:
                        break
                    dec.append(nxt)
                if vocab.dec_chars(dec[1:]) == "".join(r["out"]):
                    hit += 1
    return hit / len(chunk and recs[:max_n])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feedback", default="data/feedback.jsonl")
    ap.add_argument("--replay", default="pairs.jsonl")
    ap.add_argument("--replay-ratio", type=float, default=0.5,
                    help="每个 batch 里 replay 样本占比")
    ap.add_argument("--steps", type=int, default=600)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--gate", default="data/pairs_holdout.jsonl")
    ap.add_argument("--gate-n", type=int, default=300)
    ap.add_argument("--extra-gate", default="",
                    help="辅助评测集（如用户测试短语），只打印指标不参与发布判定")
    ap.add_argument("--lambda-out", type=float, default=4.0)
    ap.add_argument("--dry-run", action="store_true",
                    help="只评测不发布（网格实验用）")
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()

    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        sys.exit("必须在 training/ 目录下运行")
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {device}", file=sys.stderr)

    vocab = Vocab("vocab.json")
    cfg = Config.from_vocab("vocab.json")
    model = Model(cfg).to(device)
    ck = torch.load("model.pt", map_location=device, weights_only=True)
    model.load_state_dict(ck["state"])

    # --- 1. 基线 ---
    holdout = load_pairs(args.gate)
    t0 = time.time()
    base_top1 = eval_top1(model, holdout, vocab, device, max_n=args.gate_n)
    print(f"基线 top-1: {base_top1:.1%}（{(time.time()-t0):.0f}s）", file=sys.stderr)

    # --- 2. 微调数据 ---
    fb = load_samples(args.feedback, lambda_out=args.lambda_out)
    if not fb:
        sys.exit("反馈样本为空，无可学习内容")
    replay = load_pairs(args.replay)
    random.shuffle(replay)
    print(f"反馈样本 {len(fb)}  replay 池 {len(replay)}", file=sys.stderr)

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    model.train()
    step = 0
    t0 = time.time()
    while step < args.steps:
        n_replay = int(args.batch * args.replay_ratio)
        n_fb = args.batch - n_replay
        fb_batch = random.sample(fb, min(n_fb, len(fb)))
        rp_batch = random.sample(replay, n_replay)
        recs_b = fb_batch + rp_batch
        batch = make_batch(recs_b, vocab, device)
        with torch.autocast(device_type=device, dtype=torch.bfloat16,
                            enabled=(device == "cuda")):
            logits = model(batch["char_ids"], batch["syl_tok"], batch["dec_ids"])
        # 逐样本加权 CE：每样本 token 平均 CE × w，再加权平均
        labels = batch["labels"]
        mask = labels != -100
        tok_ce = torch.nn.functional.cross_entropy(
            logits.view(-1, logits.size(-1)), labels.view(-1),
            reduction="none", ignore_index=-100,
        ).view(labels.shape)
        per_sample = (tok_ce * mask).sum(1) / mask.sum(1).clamp(min=1)
        w = torch.tensor([r.get("w", 1.0) for r in recs_b],
                         device=device, dtype=per_sample.dtype)
        loss = (per_sample * w).sum() / w.sum()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        step += 1
        if step % 100 == 0:
            print(f"step {step} loss {loss.item():.3f} "
                  f"{(time.time()-t0):.0f}s", file=sys.stderr)

    # --- 3. 门控 ---
    model.eval()
    ft_top1 = eval_top1(model, holdout, vocab, device, max_n=args.gate_n)
    print(f"微调后 top-1: {ft_top1:.1%}（基线 {base_top1:.1%}）", file=sys.stderr)
    if args.extra_gate:
        extra = load_pairs(args.extra_gate)
        base_e = eval_top1(model, extra, vocab, device, max_n=len(extra))
        print(f"辅助集 top-1: {base_e:.1%}（{args.extra_gate}）", file=sys.stderr)

    if args.dry_run:
        print(f"[dry-run] 候选 top-1 {ft_top1:.1%} vs 基线 {base_top1:.1%}，"
              f"不发布", file=sys.stderr)
        return
    if ft_top1 >= base_top1:
        import shutil
        shutil.copy("model.pt", "model_prev.pt")
        torch.save({"cfg": cfg.__dict__, "state": model.state_dict()}, "model.pt")
        print(f"✅ 门控通过（+{(ft_top1-base_top1):.1%}），已发布。旧版备份为 model_prev.pt",
              file=sys.stderr)
    else:
        print(f"❌ 门控拒绝（{(ft_top1-base_top1):.1%}），保留旧版", file=sys.stderr)


if __name__ == "__main__":
    main()
