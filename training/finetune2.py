"""M7：v2 字母级个性化微调（加权 MLE + replay 混采 + 门禁发布）。

流程：
    真实反馈样本（aggregate_real.py 产出，w 加权）+ pairs2 replay 混采
    → 微调 model_{tag}.pt 数百步
    → 门禁：干净 holdout top-1 不回退（用导出 ONNX 走 DecoderV2 逐样本贪心）
    → 通过才发布（model_{tag}_prev.pt 备份 + 重导出 ONNX）；拒绝则丢弃候选

用法：
    python finetune2.py --tag max320 --feedback data/feedback_user_v2.jsonl
    python finetune2.py --tag max320 --dry-run     # 不写任何发布文件
"""

import argparse
import math
import random
import shutil
import sys
from pathlib import Path

import torch
import torch.nn.functional as F

from dataset import Vocab2, load_pairs, make_batch2
from model import Config, Model

CKPT = "model_{tag}.pt"
PREV = "model_{tag}_prev.pt"
CAND = "model_cand.pt"


def lr_lambda(step, warmup, total):
    if step < warmup:
        return step / max(1, warmup)
    p = (step - warmup) / max(1, total - warmup)
    return 0.5 * (1 + math.cos(math.pi * min(1.0, p)))


def gate_top1(v, prefix, pairs, n, rng_seed=123):
    """干净通用 holdout 逐样本贪心 top-1（ONNX 单线程，与线上同路径）。"""
    import numpy as np
    from infer_cpu import DecoderV2
    d = DecoderV2(v, prefix=prefix)
    recs = load_pairs(pairs, limit=None)[-n:]
    ok = 0
    for r in recs:
        py = (r.get("raw") or "".join(r["syl"])).lower()
        est = len(r.get("syl")) if r.get("syl") else None
        pred = d.greedy(r["ctx"], py, ca=r.get("ctx_after") or "", est_syl=est)
        ok += (pred == "".join(r["out"]))
    return ok / max(1, len(recs))


def gate_user_metrics(v, prefix, samples):
    """个人留出集上的排序指标（收益轴）：
      hit1  = 目标词排第一的比例
      hit5  = 目标词在前 5 的比例
      mrr   = 平均倒数排名（1/rank，缺失记 0）——统计效力远高于 hit1
    留出样本全是"模型当初没排第一、你选了对"的词，hit1 天然很低，
    所以用 mrr/hit5 才有分辨力。"""
    from infer_cpu import DecoderV2
    if not samples:
        return None
    d = DecoderV2(v, prefix=prefix)
    hit1 = hit5 = 0
    rr = 0.0
    n = 0
    for r in samples:
        py = (r.get("raw") or "").lower()
        tgt = "".join(r.get("out") or [])
        if not py or not tgt:
            continue
        est = max(1, len(py) // 3)
        results = d.beam(r.get("ctx", ""), py, est_syl=est, beam=5)
        n += 1
        if not results:
            continue
        if results[0] == tgt:
            hit1 += 1
        if tgt in results[:5]:
            hit5 += 1
        try:
            rank = results.index(tgt) + 1
            rr += 1.0 / rank
        except ValueError:
            pass
    if n == 0:
        return None
    return {"hit1": hit1 / n, "hit5": hit5 / n, "mrr": rr / n, "n": n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="max320")
    ap.add_argument("--feedback", default="data/feedback_user_v2.jsonl")
    ap.add_argument("--holdout", default="data/feedback_user_holdout.jsonl",
                    help="个人留出集（收益轴：个性化必须在这里赢）")
    ap.add_argument("--replay", default="data/pairs2.jsonl")
    ap.add_argument("--distill", default="data/replay_heavy.jsonl",
                    help="S3 蒸馏信号：max384 teacher 重放的救回 case（不存在则跳过）")
    ap.add_argument("--steps", type=int, default=100)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--replay-ratio", type=float, default=0.85,
                    help="每批里 replay 占比（防遗忘）")
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--warmup", type=int, default=10)
    ap.add_argument("--gate-n", type=int, default=500,
                    help="安全轴通用 holdout 样本数（越大标准误越小）")
    ap.add_argument("--gate-prefix", default="",
                    help="门禁基准模型前缀（默认 = _{tag}；nightly 用在线前缀）")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--lora", action="store_true",
                    help="2.3 画像对象化：底座冻结，只训 LoRA 适配器（几 MB）；"
                         "发布仍合并回全量（ONNX/门禁路径零改动）")
    ap.add_argument("--base", default="model_max320.pt",
                    help="--lora 时的冻结底座（默认 master；nightly 的 "
                         "model_max320_nightly.pt 是滚动产物，LoRA 模式不累积它）")
    ap.add_argument("--lora-r", type=int, default=8)
    ap.add_argument("--lora-alpha", type=float, default=16.0)
    ap.add_argument("--dry-run", action="store_true",
                    help="只训+评，不落盘发布（网格实验用）")
    args = ap.parse_args()

    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        sys.exit("必须在 training/ 目录下运行")
    import numpy as np
    rng = np.random.Generator(np.random.PCG64(args.seed))
    torch.manual_seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    v = Vocab2("vocab2.json")
    ckpt_path = args.base if args.lora else CKPT.format(tag=args.tag)
    ck = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    cfg = Config(**ck["cfg"])
    model = Model(cfg)
    model.load_state_dict(ck["state"])
    lora_path = f"model_{args.tag}_lora.pt"
    if args.lora:
        from lora import apply_lora, load_lora
        n = apply_lora(model, r=args.lora_r, alpha=args.lora_alpha)
        n_lora = sum(p.numel() for p in model.parameters() if p.requires_grad)
        if Path(lora_path).exists():
            # 适配器演化：昨天的画像接着练（底座=master 不动）
            prev_lora = torch.load(lora_path, map_location="cpu",
                                   weights_only=True)
            load_lora(model, prev_lora["lora"])
            print(f"LoRA: 底座 {ckpt_path} 冻结，续训画像 {lora_path}",
                  file=sys.stderr)
        else:
            print(f"LoRA: 底座 {ckpt_path} 冻结，新建适配器 "
                  f"({n} 层, {n_lora} 参数)", file=sys.stderr)
    model = model.to(device)  # LoRA 注入之后（否则新参数留在 CPU）
    model.train()

    user = load_pairs(args.feedback, limit=None) if Path(args.feedback).exists() else []
    user = [r for r in user if r.get("w", 0) > 0]
    # S3 蒸馏：吃 S1 产出的 replay_heavy.jsonl（max384 teacher 的"救回第一"case），
    # 用 teacher 的首选作训练目标——把重模型的判断沉淀进在线小模型。
    # 文件不存在（首次/未跑 S1）则跳过，不影响正常微调。
    n_distill = 0
    distill_path = Path(args.distill)
    if distill_path.exists():
        import json as _json
        for line in distill_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = _json.loads(line)
            except Exception:
                continue
            if (r.get("rank_heavy", 9) < r.get("rank_light", 9)
                    and r.get("heavy_top")):
                user.append({"ctx": r.get("ctx", ""), "raw": r["raw"],
                             "out": list(r["heavy_top"]), "w": 1.5, "tag": "distill"})
                n_distill += 1
        print(f"蒸馏样本 {n_distill}（teacher 救回 case）", file=sys.stderr)
    if not user:
        print("无有效反馈样本，退出（门禁视为未触发）", file=sys.stderr)
        sys.exit(3)  # 3 = 未发布（nightly 据此不更新指针）
    replay_pool = load_pairs(args.replay, limit=None)
    random.shuffle(replay_pool)
    print(f"反馈样本 {len(user)}  replay 池 {len(replay_pool)}", file=sys.stderr)

    cls_w = torch.ones(cfg.char_size, device=device)
    cls_w[v.pad] = 0.0
    cls_w[v.eos] = 0.5

    opt = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad),
        lr=args.lr, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: lr_lambda(s, args.warmup, args.steps))
    aug_rng = np.random.Generator(np.random.PCG64(args.seed + 1))
    nan_steps = 0

    for step in range(args.steps):
        recs_b = []
        n_re = max(1, int(args.batch * args.replay_ratio))
        n_user = args.batch - n_re
        recs_b += [user[(step * n_user + k) % len(user)] for k in range(min(n_user, len(user)))]
        recs_b += [replay_pool[(step * n_re + k) % len(replay_pool)]
                   for k in range(n_re)]
        # 有权重的反馈样本在批内按权重复制一次（粗粒度加权）
        weighted = []
        for r in recs_b:
            weighted.append(r)
            w = r.get("w", 0)
            if w > 1.0 and rng.random() < (w - 1.0) / 3.0:
                weighted.append(r)
        batch = make_batch2(weighted, v, device, rng=aug_rng)
        with torch.autocast(device_type=device, dtype=torch.bfloat16,
                            enabled=(device == "cuda")):
            logits = model(batch["char_ids"], batch["syl_tok"], batch["dec_ids"])
            labels = batch["labels"]
            losses = F.cross_entropy(logits.view(-1, logits.size(-1)),
                                     labels.view(-1), weight=cls_w,
                                     ignore_index=-100, reduction="none")
            losses = losses.view(labels.shape)
            mask = (labels != -100).float()
            per = (losses * mask).sum(1) / mask.sum(1).clamp(min=1)
            loss = per.mean()
        opt.zero_grad(set_to_none=True)
        if not torch.isfinite(loss):
            # 防御：坏数据导致的 NaN 绝不能污染权重（跳过这一步）
            nan_steps += 1
            opt.zero_grad(set_to_none=True)
            continue
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        if (step + 1) % 25 == 0:
            print(f"step {step+1}/{args.steps} loss {loss.item():.3f}",
                  file=sys.stderr)

    # 门禁：候选导出 + 干净 holdout 不回退
    if nan_steps:
        print(f"警告：跳过 {nan_steps} 个 NaN 步（坏数据已过滤）", file=sys.stderr)
    cand_lora = "model_cand_lora.pt"
    if args.lora:
        # 画像对象先落一份（几 MB，可分享/回滚/多端同步）；再合并进底座，
        # 之后的全量保存/导出/门禁与原路径完全一致
        from lora import merge_lora, lora_state
        torch.save({"cfg": cfg.__dict__, "lora": lora_state(model),
                    "r": args.lora_r, "alpha": args.lora_alpha}, cand_lora)
        merge_lora(model)
    torch.save({"cfg": cfg.__dict__, "state": model.state_dict()}, CAND)
    from export_onnx import main as export_main
    sys.argv = ["export_onnx.py", "--ckpt", CAND, "--prefix", "_cand"]
    export_main()
    gate_prefix = args.gate_prefix or f"_{args.tag}"
    base = gate_top1(v, gate_prefix, "data/pairs_holdout.jsonl", args.gate_n)
    cand = gate_top1(v, "_cand", "data/pairs_holdout.jsonl", args.gate_n)
    print(f"安全轴(通用集): 现役 {gate_prefix} {base:.3f}  候选 {cand:.3f}",
          file=sys.stderr)

    # 收益轴：个人留出集（训练没见过）。没有留出集就不判收益（只报不拦）。
    hold = []
    if Path(args.holdout).exists():
        hold = [r for r in load_pairs(args.holdout, limit=None)
                if r.get("out") and r.get("raw")]
    u_base = gate_user_metrics(v, gate_prefix, hold) if hold else None
    u_cand = gate_user_metrics(v, "_cand", hold) if hold else None
    if u_base is not None:
        print(f"收益轴(个人留出 n={u_base['n']}): 现役 hit1 {u_base['hit1']:.3f} "
              f"hit5 {u_base['hit5']:.3f} mrr {u_base['mrr']:.3f}", file=sys.stderr)
        print(f"              候选 hit1 {u_cand['hit1']:.3f} "
              f"hit5 {u_cand['hit5']:.3f} mrr {u_cand['mrr']:.3f}", file=sys.stderr)

    # 安全轴：通用能力不许明显退。
    # 容差必须比"测量噪声"大——n=300 时标准误约 2.9pt，用 0.5pt 的尺子量 0.6pt 的
    # 变化等于用噪声的尺子量噪声，会把无害的更新全部拒掉。
    # 判据：跌幅 > 1pt 且 > 1.5×标准误 才算真的退。
    n_gate = args.gate_n
    p_base = base
    se = (max(p_base * (1 - p_base), 1e-6) / max(1, n_gate)) ** 0.5
    tol = max(0.01, 1.5 * se)
    safety_ok = cand >= base - tol
    print(f"安全轴容差: {tol*100:.1f}pt（n={n_gate} 的 1.5×标准误）", file=sys.stderr)
    if u_base is None:
        benefit_ok = True                                 # 没有留出集就不拦
    else:
        # 收益轴：MRR 不许退，且 hit5 不许退（MRR 统计效力最高，hit5 兜底）
        benefit_ok = (u_cand["mrr"] + 0.001 >= u_base["mrr"]
                      and u_cand["hit5"] + 0.001 >= u_base["hit5"])
    print(f"门禁判定: 安全轴 {'PASS' if safety_ok else 'FAIL'}  "
          f"收益轴 {'PASS' if benefit_ok else 'FAIL'}", file=sys.stderr)

    if args.dry_run:
        print("dry-run：不发布", file=sys.stderr)
        sys.exit(3)
    if safety_ok and benefit_ok:
        prev = PREV.format(tag=args.tag)
        if Path(CKPT.format(tag=args.tag)).exists():
            shutil.copy(CKPT.format(tag=args.tag), prev)
        shutil.copy(CAND, CKPT.format(tag=args.tag))
        if args.lora and Path(cand_lora).exists():
            shutil.copy(cand_lora, lora_path)
        sys.argv = ["export_onnx.py", "--ckpt", CKPT.format(tag=args.tag),
                    "--prefix", f"_{args.tag}"]
        export_main()
        print(f"发布: {CKPT.format(tag=args.tag)}（旧版备份 {prev}）", file=sys.stderr)
        sys.exit(0)
    else:
        print("门禁拒绝（安全轴或收益轴未过），候选已丢弃", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
