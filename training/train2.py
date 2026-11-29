"""2.0 字母级训练入口（M5）。产物带 --tag 隔离，不碰 1.x 的 model.pt / last.ckpt。

用法：
    python train2.py --tag flash --d 256 --enc-layers 4 --dec-layers 4
    python train2.py --tag max --d 320 --enc-layers 6 --dec-layers 6 --resume

差异 vs train.py（1.x）：
  - 输入是「左文汉字 + 拼音字母（连续，不切分）+ <sep> + 右上下文」紧排序列
  - 在线增强（截短/简拼/模糊音/错拼 + 右上下文丢弃），验证集永远干净
  - config 参数化（pilot 选型用），eos-weight 默认 0.5（M1.5 教训：0.3 会循环不停）
"""

import argparse
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch

from dataset import load_pairs, make_batch2, Vocab2
from model import Config, Model, n_params


def lr_lambda(step, warmup, total):
    if step < warmup:
        return step / max(1, warmup)
    p = (step - warmup) / max(1, total - warmup)
    return 0.5 * (1 + math.cos(math.pi * min(1.0, p)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="", help="产物后缀（pilot 隔离；空=正式名）")
    ap.add_argument("--pairs", default="data/pairs2.jsonl")
    ap.add_argument("--vocab", default="vocab2.json")
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--steps", type=int, default=0,
                    help=">0 时按步数截断（pilot 短训用），否则按 epochs 跑满")
    ap.add_argument("--batch", type=int, default=128)
    ap.add_argument("--lr", type=float, default=4e-4)
    ap.add_argument("--warmup", type=int, default=400)
    ap.add_argument("--d", type=int, default=256)
    ap.add_argument("--heads", type=int, default=8)
    ap.add_argument("--enc-layers", type=int, default=4)
    ap.add_argument("--dec-layers", type=int, default=4)
    ap.add_argument("--eos-weight", type=float, default=0.5)
    ap.add_argument("--typo-p", type=float, default=0.05,
                    help="错拼增强概率（M6 续训提到 0.10 补 typo 短板）")
    ap.add_argument("--val-ratio", type=float, default=0.02)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--resume", action="store_true", help="从 last{tag}.ckpt 续训")
    ap.add_argument("--init", default="", help="从指定权重初始化（如 model_max320.pt）")
    ap.add_argument("--save-every", type=int, default=2000)
    args = ap.parse_args()

    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        sys.exit("必须在 training/ 目录下运行")
    ckpt_name = f"model_{args.tag}.pt" if args.tag else "model.pt"
    last_name = f"last_{args.tag}.ckpt" if args.tag else "last.ckpt"
    torch.manual_seed(args.seed)
    random.seed(args.seed)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {device}", file=sys.stderr)

    v = Vocab2(args.vocab)
    meta = json_meta(args.vocab)
    cfg = Config(char_size=meta["char_size"], syl_size=meta["letter_size"],
                 d=args.d, heads=args.heads,
                 enc_layers=args.enc_layers, dec_layers=args.dec_layers)
    model = Model(cfg).to(device)
    print(f"参数量: {n_params(model)/1e6:.1f}M  "
          f"char={cfg.char_size} letter={cfg.syl_size} d={cfg.d} "
          f"layers={cfg.enc_layers}+{cfg.dec_layers}", file=sys.stderr)

    recs = load_pairs(args.pairs)
    random.shuffle(recs)
    n_val = max(50, int(len(recs) * args.val_ratio))
    val, train = recs[:n_val], recs[n_val:]
    print(f"train {len(train)}  val {n_val}", file=sys.stderr)

    cls_w = torch.ones(cfg.char_size, device=device)
    cls_w[v.pad] = 0.0
    cls_w[v.eos] = args.eos_weight
    ce = torch.nn.CrossEntropyLoss(weight=cls_w, ignore_index=-100)

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    total_steps = args.steps if args.steps > 0 else \
        math.ceil(len(train) / args.batch) * args.epochs
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: lr_lambda(s, args.warmup, total_steps)
    )

    # 在线增强用（训练批）；验证批永远干净
    aug_rng = np.random.Generator(np.random.PCG64(args.seed))

    step = 0
    if args.init:
        ck = torch.load(args.init, map_location=device, weights_only=True)
        model.load_state_dict(ck.get("state", ck.get("model", ck)))
        print(f"initialized from {args.init}", file=sys.stderr)
    if args.resume and Path(last_name).exists():
        ck = torch.load(last_name, map_location=device, weights_only=True)
        model.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        sched.load_state_dict(ck["sched"])
        step = ck["step"]
        print(f"resumed: step {step}", file=sys.stderr)

    def save_ckpt(i_end):
        torch.save({"model": model.state_dict(), "opt": opt.state_dict(),
                    "sched": sched.state_dict(), "step": step},
                   last_name)

    def val_loss():
        model.eval()
        with torch.no_grad():
            vl, nb = 0.0, 0
            for i in range(0, len(val), args.batch):
                batch = make_batch2(val[i:i + args.batch], v, device)
                logits = model(batch["char_ids"], batch["syl_tok"],
                               batch["dec_ids"], batch["enc_mask"])
                vl += ce(logits.view(-1, logits.size(-1)),
                         batch["labels"].view(-1)).item()
                nb += 1
        model.train()
        return vl / max(1, nb)

    model.train()
    t0, running = time.time(), 0.0
    i = 0
    while step < total_steps:
        recs_b = train[i:i + args.batch]
        if not recs_b:
            random.shuffle(train)  # epoch 边界：按步数训时循环采
            i = 0
            continue
        i += args.batch
        batch = make_batch2(recs_b, v, device, rng=aug_rng, p_typo=args.typo_p)
        with torch.autocast(device_type=device, dtype=torch.bfloat16,
                            enabled=(device == "cuda")):
            logits = model(batch["char_ids"], batch["syl_tok"],
                           batch["dec_ids"], batch["enc_mask"])
            loss = ce(logits.view(-1, logits.size(-1)), batch["labels"].view(-1))
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        running += loss.item()
        step += 1
        if step % 100 == 0:
            print(f"step {step}/{total_steps} loss {running/100:.3f} "
                  f"lr {sched.get_last_lr()[0]:.2e} "
                  f"{(time.time()-t0):.0f}s", file=sys.stderr)
            running, t0 = 0.0, time.time()
        if step % args.save_every == 0:
            save_ckpt(i)

    vl = val_loss()
    print(f"final val_loss {vl:.4f} ppl {math.exp(min(vl, 20)):.2f}", file=sys.stderr)
    # pilot 产物总是保存（是否发布由 M6 的评测门控决定）
    torch.save({"cfg": cfg.__dict__, "state": model.state_dict()}, ckpt_name)
    print(f"saved {ckpt_name} (val {vl:.4f})", file=sys.stderr)
    print(f"done. val {vl:.4f}", file=sys.stderr)


def json_meta(path):
    import json
    with open(path, encoding="utf-8") as f:
        return json.load(f)["meta"]


if __name__ == "__main__":
    main()
