"""CPU 推理（onnxruntime）：贪心 + beam search，走 KV 缓存增量解码。

图：onnx_enc（编码一次）→ onnx_dec_init（首 token + cross-K/V 一次算好）
    → onnx_dec_step（每步单 token，O(1)）

用法：
    python infer_cpu.py --syl "bei jing da xue" --ctx ""            # 贪心单句
    python infer_cpu.py --syl "bei jing da xue" --beam 5            # beam=5
"""

import argparse
import time

import numpy as np
import onnxruntime as ort

from dataset import (Vocab, CTX_MAX, SYL_MAX, OUT_MAX,
                     PINYIN_MAX, CTX_AFTER_MAX, TOTAL_MAX, prefix_mask_np)

ENC = "onnx_enc.onnx"
INIT = "onnx_dec_init.onnx"
STEP = "onnx_dec_step.onnx"


def _log_softmax(x, axis=-1):
    m = x.max(axis=axis, keepdims=True)
    return x - m - np.log(np.exp(x - m).sum(axis=axis, keepdims=True))


def _rep_penalize(row, toks, rep, no_repeat=False):
    """Ctrl+X 式重复惩罚：已生成 token 正 logit 除、负 logit 乘。
    no_repeat=True 时硬禁止「与上一个字相同」（单音节输入用：模型不会收尾）。"""
    if no_repeat and len(toks) > 1:
        row[toks[-1]] = -1e9
    if rep <= 1.0 or len(toks) <= 1:
        return row
    for t in set(toks[1:]):
        v = row[t]
        row[t] = v / rep if v > 0 else v * rep
    return row


class Decoder:
    def __init__(self, vocab: Vocab):
        # 输入法路径：单线程推理，避免与系统其他负载争抢线程池导致抖动
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        self.enc = ort.InferenceSession(ENC, so)
        self.init = ort.InferenceSession(INIT, so)
        self.step = ort.InferenceSession(STEP, so)
        self.v = vocab

    def encode(self, ctx, syl):
        """紧排联合序列（与训练 make_batch 同构）：[ctx 汉字][音节]，pad 只在末尾。"""
        v = self.v
        c = v.enc_chars(ctx)[-CTX_MAX:]
        s = v.enc_syl(syl)[:SYL_MAX]
        if not c and not s:
            raise ValueError("ctx 与 syl 不能同时为空")
        char_ids = np.array([c + [0] * len(s)], dtype=np.int64)
        syl_tok = np.array([[0] * len(c) + s], dtype=np.int64)
        mem, mem_mask = self.enc.run(
            None, {"char_ids": char_ids, "syl_tok": syl_tok}
        )
        return mem, mem_mask

    def _start(self, ctx, syl):
        mem, mem_mask = self.encode(ctx, syl)
        logits, sk, sv, ck, cv = self.init.run(None, {
            "tok": np.array([[self.v.bos]], dtype=np.int64),
            "memory": mem, "mem_mask": mem_mask,
        })
        return logits, sk, sv, ck, cv, mem_mask

    def greedy(self, ctx, syl, max_len=None, rep=1.2):
        v = self.v
        # 输出长度上限按音节数：单音节只出单字，多音节 ~1.5 字/音节
        if max_len is None:
            # 中文约 1.1~1.3 字/音节；1.2 上限避免「2 音节出 3 字」如 泥巴巴
            max_len = 1 if len(syl) <= 1 else max(2, int(round(1.2 * len(syl))))
        logits, sk, sv, ck, cv, mem_mask = self._start(ctx, syl)
        toks = [v.bos]
        pos = 1
        for _ in range(max_len):
            row = _rep_penalize(logits[0, -1].astype(np.float64).copy(), toks, rep,
                                no_repeat=(len(syl) <= 1))
            nxt = int(row.argmax())
            if nxt == v.eos:
                break
            toks.append(nxt)
            logits, sk, sv = self.step.run(None, {
                "tok": np.array([[nxt]], dtype=np.int64),
                "pos": np.array([pos], dtype=np.int64),
                "sk": sk, "sv": sv, "ck": ck, "cv": cv, "mem_mask": mem_mask,
            })
            pos += 1
        return v.dec_chars(toks[1:])

    def beam(self, ctx, syl, beam=5, max_len=None, length_penalty=0.6, rep=1.2):
        """批式 beam + KV 缓存。每条 beam 带 pidx（父在 sk batch 维的索引），
        保留时按 pidx 从 sk_a 里 gather，杜绝索引错位。"""
        v = self.v
        if max_len is None:
            # 单音节只出单字；多音节 ~1.5 字/音节（防无限重复）
            # 中文约 1.1~1.3 字/音节；1.2 上限避免「2 音节出 3 字」如 泥巴巴
            max_len = 1 if len(syl) <= 1 else max(2, int(round(1.2 * len(syl))))
        logits, sk, sv, ck, cv, mem_mask = self._start(ctx, syl)
        row = _rep_penalize(logits[0, -1].astype(np.float64).copy(), [v.bos], rep)
        logp = _log_softmax(row)
        top = np.argpartition(logp, -beam)[-beam:]
        # beam = (tokens, score, pidx)；pidx 是 beam 在 sk 副本维的位置（0..beam-1），
        # 不是 token id（token id 进 tokens 列表）
        beams = [([v.bos, int(tok)], float(logp[tok]), pi)
                 for pi, tok in enumerate(top)]
        sk = np.repeat(sk, beam, axis=1)   # [L, beam, H, 1, dk]
        sv = np.repeat(sv, beam, axis=1)
        finished = []
        pos = 1
        # 初始 beam 已含 [BOS, t1]，故循环上界用 < max_len，输出恰好 max_len 个字
        while beams and pos < max_len:
            active = [(i, b) for i, b in enumerate(beams) if b[0][-1] != v.eos]
            if not active:
                break
            aidx = [i for i, _ in active]
            pidx = [b[2] for _, b in active]
            sub_sk = np.ascontiguousarray(sk[:, pidx])
            sub_sv = np.ascontiguousarray(sv[:, pidx])
            tok = np.array([[beams[i][0][-1]] for i in aidx], dtype=np.int64)
            mm = np.broadcast_to(mem_mask, (len(aidx), mem_mask.shape[1])).copy()
            logits, sk_a, sv_a = self.step.run(None, {
                "tok": tok, "pos": np.array([pos], dtype=np.int64),
                "sk": sub_sk, "sv": sub_sv, "ck": ck, "cv": cv, "mem_mask": mm})
            cands = []
            for j, (_, b) in enumerate(active):
                toks, score, _ = b
                row = _rep_penalize(logits[j, -1].astype(np.float64).copy(), toks, rep,
                                    no_repeat=(len(syl) <= 1))
                lp = _log_softmax(row)
                for k in np.argpartition(lp, -beam)[-beam:]:
                    cands.append((toks + [int(k)], score + float(lp[k]), j))
            cands.extend((t, s, -1) for t, s in finished)
            cands.sort(key=lambda b: b[1] / (len(b[0]) ** length_penalty), reverse=True)
            kept = cands[:beam]
            new_beams, new_finished = [], []
            for t, s, p in kept:
                if t[-1] == v.eos:
                    new_finished.append((t, s))
                else:
                    new_beams.append((t, s, p))
            if new_beams:
                pidx_new = [p for _, _, p in new_beams]
                sk = np.ascontiguousarray(sk_a[:, pidx_new])
                sv = np.ascontiguousarray(sv_a[:, pidx_new])
                # 重新编号：pidx 必须指向新 sk 的行号，而不是旧父索引
                beams = [(t, s, i) for i, (t, s, _) in enumerate(new_beams)]
            else:
                beams = []
            finished = new_finished
            pos += 1
        allb = [(t, s) for t, s, _ in beams] + finished
        allb.sort(key=lambda b: b[1] / (len(b[0]) ** length_penalty), reverse=True)
        return [v.dec_chars(t[1:]) for t, s in allb]


class DecoderV2:
    """2.0 字母级解码器：输入原始拼音串（不再切分，切分是模型的事）+ 可选右上下文。
    beam/greedy 逻辑与 Decoder 一致（M2.5 的 pidx 重编号等修复已同步）。
    est_syl：预期音节数，只用于输出长度上限；不知道时按 len(拼音)//3 估。"""

    is_v2 = True  # server 据此走字母级解码路径

    def __init__(self, vocab, prefix=""):
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        self.enc = ort.InferenceSession(f"onnx_enc{prefix}.onnx", so)
        self.init = ort.InferenceSession(f"onnx_dec_init{prefix}.onnx", so)
        self.step = ort.InferenceSession(f"onnx_dec_step{prefix}.onnx", so)
        # M7.5 之后导出的 enc 图带 enc_mask 输入；老图没有。自动探测，
        # 让基座/个人化老模型继续按训练时的全双向掩码跑。
        self._enc_has_mask = any(
            i.name == "enc_mask" for i in self.enc.get_inputs())
        # M7.5 阶段二：上文缓存图（可选，缺文件时自动回落到联合路径）。
        # 同一段上文只编码一次，之后每键只跑 tail → 长上文省 1.7x。
        self.ectx = self.etaily = None
        try:
            self.ectx = ort.InferenceSession(
                f"onnx_enc_ctx{prefix}_int8.onnx", so)
            self.etaily = ort.InferenceSession(
                f"onnx_enc_tail{prefix}_int8.onnx", so)
        except Exception:
            self.ectx = self.etaily = None
        self._ctx_cache = {}       # ctx 串 -> (mem_ctx, ek, ev, C)
        self._ctx_cache_max = 8    # 只留最近几段上文
        self.v = vocab

    def _encode_cached(self, cb, letters):
        """M7.5 阶段二：上文走缓存、拼音走增量。返回 (mem, mem_mask)。

        与联合编码数值等价（已验证 int8 后差 0.10）。上文为空时退回联合路径
        （enc_ctx 不接受 C=0，且空上文的收益本来就为零）。
        """
        v = self.v
        C, P = len(cb), len(letters)
        key = tuple(cb)
        hit = self._ctx_cache.get(key)
        if hit is None:
            ctx_ids = np.array([cb], dtype=np.int64)
            ctx_mask = np.ones((1, C), dtype=np.int64)
            mem_ctx, ek, ev = self.ectx.run(
                None, {"ctx_ids": ctx_ids, "ctx_mask": ctx_mask})
            hit = (mem_ctx, ek, ev, ctx_mask)
            if len(self._ctx_cache) >= self._ctx_cache_max:
                self._ctx_cache.pop(next(iter(self._ctx_cache)))
            self._ctx_cache[key] = hit
        mem_ctx, ek, ev, ctx_mask = hit
        py_ids = np.array([letters], dtype=np.int64)
        py_mask = np.ones((1, P), dtype=np.int64)
        mem = self.etaily.run(None, {
            "ctx_mem": mem_ctx, "ctx_k": ek, "ctx_v": ev,
            "ctx_mask": ctx_mask, "py_ids": py_ids, "py_mask": py_mask,
        })[0]
        return mem, np.ones((1, C + P), dtype=np.int64)

    def encode(self, ctx, py, ca=""):
        """紧排联合序列：[左文汉字][拼音字母][<sep>][右文汉字]，pad 只在末尾。"""
        v = self.v
        cb = v.enc_chars(ctx)[-CTX_MAX:]
        letters = v.enc_letters(py.lower())[:PINYIN_MAX]
        # 缓存路径只在「无右上下文 + 有上文」时启用：
        # 右上下文会让分界符参与，布局超出两段式图的能力；空上文无收益。
        if self.ectx is not None and cb and not ca:
            return self._encode_cached(cb, letters)
        room = TOTAL_MAX - len(cb) - len(letters) - 1
        ca_ids = v.enc_chars(ca)[: max(0, min(CTX_AFTER_MAX, room))]
        chars = cb + [0] * len(letters)
        lt = [0] * len(cb) + letters
        if ca_ids or ca:  # 有右文（哪怕被预算截空）就放分界符，与训练布局一致
            chars += [v.sep] + ca_ids
            lt += [0] * (1 + len(ca_ids))
        char_ids = np.array([chars], dtype=np.int64)
        letter_tok = np.array([lt], dtype=np.int64)
        feed = {"char_ids": char_ids, "syl_tok": letter_tok}
        if self._enc_has_mask:
            # M7.5 prefix-LM 掩码：与训练完全一致，否则 train/infer 错配会掉点
            feed["enc_mask"] = prefix_mask_np(len(cb), len(letters), len(chars))
        mem, mem_mask = self.enc.run(None, feed)
        return mem, mem_mask

    def _start(self, ctx, py, ca):
        mem, mem_mask = self.encode(ctx, py, ca)
        logits, sk, sv, ck, cv = self.init.run(None, {
            "tok": np.array([[self.v.bos]], dtype=np.int64),
            "memory": mem, "mem_mask": mem_mask,
        })
        return logits, sk, sv, ck, cv, mem_mask

    @staticmethod
    def _cap(est_syl):
        return 1 if est_syl <= 1 else max(2, int(round(1.2 * est_syl)))

    def greedy(self, ctx, py, ca="", est_syl=None, max_len=None, rep=1.2):
        v = self.v
        if est_syl is None:
            est_syl = max(1, len(py) // 3)
        if max_len is None:
            max_len = self._cap(est_syl)
        logits, sk, sv, ck, cv, mem_mask = self._start(ctx, py, ca)
        toks = [v.bos]
        pos = 1
        for _ in range(max_len):
            row = _rep_penalize(logits[0, -1].astype(np.float64).copy(), toks, rep,
                                no_repeat=(est_syl <= 1))
            nxt = int(row.argmax())
            if nxt == v.eos:
                break
            toks.append(nxt)
            logits, sk, sv = self.step.run(None, {
                "tok": np.array([[nxt]], dtype=np.int64),
                "pos": np.array([pos], dtype=np.int64),
                "sk": sk, "sv": sv, "ck": ck, "cv": cv, "mem_mask": mem_mask,
            })
            pos += 1
        return v.dec_chars(toks[1:])

    def beam(self, ctx, py, ca="", est_syl=None, beam=5, max_len=None,
             length_penalty=0.6, rep=1.2, margin=None):
        v = self.v
        if est_syl is None:
            est_syl = max(1, len(py) // 3)
        if max_len is None:
            max_len = self._cap(est_syl)
        logits, sk, sv, ck, cv, mem_mask = self._start(ctx, py, ca)
        row = _rep_penalize(logits[0, -1].astype(np.float64).copy(), [v.bos], rep)
        logp = _log_softmax(row)
        top = np.argpartition(logp, -beam)[-beam:]
        beams = [([v.bos, int(tok)], float(logp[tok]), pi)
                 for pi, tok in enumerate(top)]
        sk = np.repeat(sk, beam, axis=1)
        sv = np.repeat(sv, beam, axis=1)
        finished = []
        pos = 1
        while beams and pos < max_len:
            active = [(i, b) for i, b in enumerate(beams) if b[0][-1] != v.eos]
            if not active:
                break
            aidx = [i for i, _ in active]
            pidx = [b[2] for _, b in active]
            sub_sk = np.ascontiguousarray(sk[:, pidx])
            sub_sv = np.ascontiguousarray(sv[:, pidx])
            tok = np.array([[beams[i][0][-1]] for i in aidx], dtype=np.int64)
            mm = np.broadcast_to(mem_mask, (len(aidx), mem_mask.shape[1])).copy()
            logits, sk_a, sv_a = self.step.run(None, {
                "tok": tok, "pos": np.array([pos], dtype=np.int64),
                "sk": sub_sk, "sv": sub_sv, "ck": ck, "cv": cv, "mem_mask": mm})
            import os, sys as _sys
            if os.environ.get("TYBEAM_DEBUG"):
                print(f"  step pos={pos} aidx={aidx} pidx={pidx} tok={tok.flatten().tolist()} "
                      f"sk_a {sk_a.shape} sum={float(sk_a.sum()):.4f} sv_sum={float(sv_a.sum()):.4f}",
                      file=_sys.stderr)
            cands = []
            for j, (_, b) in enumerate(active):
                toks, score, _ = b
                row = _rep_penalize(logits[j, -1].astype(np.float64).copy(), toks,
                                    rep, no_repeat=(est_syl <= 1))
                lp = _log_softmax(row)
                for k in np.argpartition(lp, -beam)[-beam:]:
                    cands.append((toks + [int(k)], score + float(lp[k]), j))
            cands.extend((t, s, -1) for t, s in finished)
            cands.sort(key=lambda b: b[1] / (len(b[0]) ** length_penalty),
                       reverse=True)
            kept = cands[:beam]
            new_beams, new_finished = [], []
            for t, s, p in kept:
                if t[-1] == v.eos:
                    new_finished.append((t, s))
                else:
                    new_beams.append((t, s, p))
            # 置信度早停（M6.5）：完整句已按长度归一明显压过所有活 beam → 收工
            if (margin is not None and new_finished and new_beams
                    and all(t[-1] == v.eos for t, _ in new_finished)):
                top_f = max(s for t, s in new_finished)
                top_a = max(s for t, s, _ in new_beams)
                ln = max(1, len(new_finished[0][0]) - 1)
                if (top_f - top_a) / ln > margin:
                    beams = []
                    finished = new_finished
                    break
            if new_beams:
                pidx_new = [p for _, _, p in new_beams]
                sk = np.ascontiguousarray(sk_a[:, pidx_new])
                sv = np.ascontiguousarray(sv_a[:, pidx_new])
                beams = [(t, s, i) for i, (t, s, _) in enumerate(new_beams)]
            else:
                beams = []
            finished = new_finished
            pos += 1
        allb = [(t, s) for t, s, _ in beams] + finished
        allb.sort(key=lambda b: b[1] / (len(b[0]) ** length_penalty), reverse=True)
        return [v.dec_chars(t[1:]) for t, s in allb]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--syl", required=True)
    ap.add_argument("--ctx", default="")
    ap.add_argument("--beam", type=int, default=0, help="0=贪心，>0=beam search")
    args = ap.parse_args()

    d = Decoder(Vocab("vocab.json"))
    syl = args.syl.split()
    t0 = time.time()
    if args.beam > 0:
        results = d.beam(args.ctx, syl, beam=args.beam)
        dt = (time.time() - t0) * 1000
        for i, r in enumerate(results):
            print(f"  [{i}] {r}")
        print(f"延迟: {dt:.1f} ms (beam={args.beam})")
    else:
        out = d.greedy(args.ctx, syl)
        dt = (time.time() - t0) * 1000
        print(f"音节 : {' '.join(syl)}")
        print(f"上文 : {args.ctx}")
        print(f"输出 : {out}")
        print(f"延迟 : {dt:.1f} ms")


if __name__ == "__main__":
    main()
