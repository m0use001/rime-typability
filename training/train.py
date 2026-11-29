"""训练入口。产物固定为字面量文件名 model.pt（cwd=training/ 下运行）。

用法：
    python train.py --epochs 3 --batch 64
"""

import argparse
import math
import random
import sys
import time
from pathlib import Path

import torch

from dataset import load_pairs, make_batch, CTX_MAX, SYL_MAX, OUT_MAX
from model import Config, Model, n_params

CKPT = "model.pt"  # 字面量：检查点路径不来自任何变量


def lr_lambda(step, warmup, total):
    if step < warmup:
        return step / max(1, warmup)
    p = (step - warmup) / max(1, total - warmup)
    return 0.5 * (1 + math.cos(math.pi * min(1.0, p)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=4e-4)
    ap.add_argument("--warmup", type=int, default=400)
    ap.add_argument("--eos-weight", type=float, default=0.3,
                    help="eos token 的 loss 权重（降权治早停；1.0=不降）")
    ap.add_argument("--val-ratio", type=float, default=0.02)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--resume", action="store_true", help="从 last.ckpt 续训")
    ap.add_argument("--save-every", type=int, default=2000,
                    help="每多少步存一次 last.ckpt（断电最多丢这么多步）")
    args = ap.parse_args()

    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        sys.exit("必须在 training/ 目录下运行")
    torch.manual_seed(args.seed)
    random.seed(args.seed)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {device}", file=sys.stderr)

    cfg = Config.from_vocab("vocab.json")
    model = Model(cfg).to(device)
    print(f"参数量: {n_params(model)/1e6:.1f}M", file=sys.stderr)

    recs = load_pairs("pairs.jsonl")
    random.shuffle(recs)
    n_val = max(50, int(len(recs) * args.val_ratio))
    val, train = recs[:n_val], recs[n_val:]
    print(f"train {len(train)}  val {n_val}", file=sys.stderr)

    # eos 降权：把 eos 类的 loss 权重压低，避免模型过早学会"结束"
    cls_w = torch.ones(cfg.char_size, device=device)
    cls_w[_V.pad] = 0.0
    cls_w[_V.eos] = args.eos_weight
    ce = torch.nn.CrossEntropyLoss(weight=cls_w, ignore_index=-100)

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps_per_epoch = math.ceil(len(train) / args.batch)
    total_steps = steps_per_epoch * args.epochs
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: lr_lambda(s, args.warmup, total_steps)
    )

    best = float("inf")
    step = 0
    start_epoch, start_i = 0, 0
    if args.resume and Path("last.ckpt").exists():
        ck = torch.load("last.ckpt", map_location=device, weights_only=True)
        model.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        sched.load_state_dict(ck["sched"])
        start_epoch, start_i, step = ck["epoch"], ck["i"], ck["step"]
        print(f"resumed: epoch {start_epoch} i {start_i} step {step}",
              file=sys.stderr)

    def save_ckpt(epoch, i):
        torch.save({"model": model.state_dict(), "opt": opt.state_dict(),
                    "sched": sched.state_dict(), "epoch": epoch,
                    "i": i, "step": step}, "last.ckpt")

    for epoch in range(start_epoch, args.epochs):
        random.shuffle(train)  # 续训后同 epoch 内批次顺序会变；SGD 可接受
        model.train()
        t0, running = time.time(), 0.0
        for i in range(start_i if epoch == start_epoch else 0, len(train), args.batch):
            recs_b = train[i:i + args.batch]
            batch = make_batch(recs_b, _V, device)
            with torch.autocast(device_type=device, dtype=torch.bfloat16,
                                enabled=(device == "cuda")):
                logits = model(batch["char_ids"], batch["syl_tok"],
                               batch["dec_ids"])
                loss = ce(logits.view(-1, logits.size(-1)), batch["labels"].view(-1))
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            running += loss.item()
            step += 1
            if step % 100 == 0:
                print(f"e{epoch} step {step} loss {running/100:.3f} "
                      f"lr {sched.get_last_lr()[0]:.2e} "
                      f"{(time.time()-t0):.0f}s", file=sys.stderr)
                running, t0 = 0.0, time.time()
            if step % args.save_every == 0:
                save_ckpt(epoch, i + args.batch)

        # 验证
        model.eval()
        with torch.no_grad():
            vl, nb = 0.0, 0
            for i in range(0, len(val), args.batch):
                batch = make_batch(val[i:i + args.batch], _V, device)
                logits = model(batch["char_ids"], batch["syl_tok"],
                               batch["dec_ids"])
                vl += ce(logits.view(-1, logits.size(-1)),
                         batch["labels"].view(-1)).item()
                nb += 1
        vl /= max(1, nb)
        print(f"epoch {epoch} val_loss {vl:.4f} ppl {math.exp(min(vl, 20)):.2f}",
              file=sys.stderr)
        if vl < best:
            best = vl
            torch.save({"cfg": cfg.__dict__, "state": model.state_dict()}, CKPT)
            print(f"saved {CKPT} (val {vl:.4f})", file=sys.stderr)

    print(f"done. best val {best:.4f}", file=sys.stderr)


_V = None  # 延迟初始化的全局词表


def _init_vocab():
    global _V
    from dataset import Vocab
    _V = Vocab("vocab.json")


if __name__ == "__main__":
    _init_vocab()
    main()
