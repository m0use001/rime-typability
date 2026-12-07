"""Typability 引擎侧车：HTTP 服务包装 ONNX 解码器。

适配层（C++ 插件）通过 HTTP 调这里；模型改动只重启本进程，不碰 rime.dll。

协议（纯文本行协议，见 docs 契约）：
    POST /decode    body: ctx \t syl1 syl2 ... [\t 右上下文 [\t app]] \n
                    resp: 每行 "text\tscore"，最后空行结尾
    GET  /health    resp: ok

用法：
    python server.py [--port 8137] [--model vocab.json 的目录（默认当前目录）]
"""

import argparse
import json
import os
import sys
import time

# 让 engine/server.py 能 import training/ 下的 dataset / infer_cpu / vocab
_TRAINING = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "training")
if _TRAINING not in sys.path:
    sys.path.insert(0, _TRAINING)
# vocab.json / onnx_*.onnx 都在 training/ 下，必须从那里读
os.chdir(_TRAINING)

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dataset import Vocab
from infer_cpu import Decoder

DEC = None  # 延迟初始化
CTX_LEN = 48     # serving 上文长度（M6.5 起 v2 可开到 64=训练分布上限）
EARLY_STOP = 3.0  # beam 置信度早停阈值（按长度归一的 logprob 差；None=关）

FREQ = {}           # 音节 → 语料出现次数（make_syl_freq.py 产出）
SYL_ALLOW = set()   # 频率地板之上的合法音节
SYL_PREFIX = set()  # 合法音节的全部前缀（尾部截断兜底用）
MAX_SYL_LEN = 6
MIN_FREQ = 100      # 低于此出现次数视为噪声（yo/ei/汉字残渣等 44 个）

# ---- 场景画像先验（ROADMAP 2.9 路线 A）----
# app_profiles.json 由 nightly 按 App 聚合 feedback 产出（app_profile.py）。
# 热加载：每次 decode stat 一次 mtime（微秒级），变了才重读。
PROFILE_PATH = os.path.join(_TRAINING, "data", "app_profiles.json")
APP_MIN_COUNT = 3   # 画像中出现 <3 次的词不足以做先验（噪声地板）
_prof_mtime = None
APP_PROFILES = {}


def load_profiles():
    global _prof_mtime, APP_PROFILES
    try:
        m = os.path.getmtime(PROFILE_PATH)
    except OSError:
        APP_PROFILES, _prof_mtime = {}, None
        return
    if m == _prof_mtime:
        return
    try:
        with open(PROFILE_PATH, encoding="utf-8") as f:
            APP_PROFILES = json.load(f)
        _prof_mtime = m
    except (OSError, ValueError):
        pass  # 半写状态/坏文件：沿用旧画像


def apply_app_prior(cands, app):
    """场景先验（原位稳定重排）：本 App 画像中出现 ≥MIN_COUNT 次的候选浮到
    神经列表前部（组内保持模型原序）。只动神经候选的相对顺序，绝不新增/删除。"""
    prof = APP_PROFILES.get(app)
    if not prof:
        return cands
    matched = [c for c in cands if prof.get(c, 0) >= APP_MIN_COUNT]
    if not matched:
        return cands
    rest = [c for c in cands if prof.get(c, 0) < APP_MIN_COUNT]
    matched.sort(key=lambda c: -prof[c])
    return matched + rest


# ---- kNN 用户记忆（ROADMAP 2.2）----
# knn_store.json 由 nightly 从 feedback select 事件聚合（knn_store.py）：
# 拼音串 → [{t:历史实选词, n:次数, x:最近左上文尾}]。
# 同一拼音的历史实选 = 对该输入合法的强记忆；beam 出不出的新词/人名靠它补。
KNN_PATH = os.path.join(_TRAINING, "data", "knn_store.json")
_knn_mtime = None
KNN_STORE = {}
KNN_SUFFIX = 2      # ctx 公共后缀 ≥2 字 → 强信号（同上文背景）
KNN_FLOAT_N = 5     # 或历史次数 ≥5 → 强信号
KNN_EXTRAS_MAX = 3  # beam 外最多补几条（filter 只取前 8 行，给 beam 留位）


def load_knn():
    global _knn_mtime, KNN_STORE
    try:
        m = os.path.getmtime(KNN_PATH)
    except OSError:
        KNN_STORE, _knn_mtime = {}, None
        return
    if m == _knn_mtime:
        return
    try:
        with open(KNN_PATH, encoding="utf-8") as f:
            KNN_STORE = json.load(f)
        _knn_mtime = m
    except (OSError, ValueError):
        pass  # 半写状态：沿用旧库


def _suffix_len(a, b):
    n = 0
    for ca, cb in zip(reversed(a), reversed(b)):
        if ca != cb:
            break
        n += 1
    return n


def apply_knn(cands, inp, ctx):
    """kNN-LM 的工程形态：p = λ·p_model + (1-λ)·p_knn 退化成候选级重排/补充。
    - 历史 (+强信号) 且已在 beam → 浮到神经列表前部（按次数降序）
    - 历史词 beam 没出 → 尾部补充（用户打过=对这个拼音合法；这就是
      「人名/新词当天可用」的通路，不改模型不重训）"""
    items = KNN_STORE.get(inp)
    if not items:
        return cands
    have = set(cands)
    floats, extras = [], []
    for it in items:
        strong = (_suffix_len(ctx, it.get("x", "")) >= KNN_SUFFIX
                  or it.get("n", 0) >= KNN_FLOAT_N)
        if it["t"] in have:
            if strong:
                floats.append(it)
        elif len(extras) < KNN_EXTRAS_MAX:
            extras.append(it["t"])
    floats.sort(key=lambda it: -it["n"])
    out = [it["t"] for it in floats]
    out += [c for c in cands if c not in {f["t"] for f in floats}]
    out.extend(extras)
    return out


def candidate_evidence(text, inp, ctx, app):
    """输出候选的证据级（2.6 融合排序的注解，filter 据此决定能否提顶）：
    3=强 kNN（同上文/高频记忆） 2=kNN 命中 1=场景画像命中 0=纯模型。"""
    for it in KNN_STORE.get(inp, []):
        if it["t"] == text:
            if (_suffix_len(ctx, it.get("x", "")) >= KNN_SUFFIX
                    or it.get("n", 0) >= KNN_FLOAT_N):
                return 3
            return 2
    if APP_PROFILES.get(app, {}).get(text, 0) >= APP_MIN_COUNT:
        return 1
    return 0


def load_syllables(path="data/syl_freq.json"):
    """读音节频率表；缺失时退化为 vocab 音节表（等先验）。"""
    global FREQ, SYL_ALLOW, SYL_PREFIX
    try:
        with open(path, encoding="utf-8") as f:
            FREQ = json.load(f).get("freq", {})
    except OSError:
        FREQ = {}
    if FREQ:
        SYL_ALLOW = {s for s, c in FREQ.items() if c >= MIN_FREQ}
    else:
        v = Vocab("vocab.json")
        SYL_ALLOW = {s for s in v.syl2id
                     if s not in ("<pad>", "<sep>", "<unk>") and s.isascii()}
    SYL_PREFIX = {s[:k] for s in SYL_ALLOW for k in range(1, len(s) + 1)}


def _seg_chunk(ch):
    """一块连续字母的切分：左最长优先（对齐 Rime 全拼惯例：连续输入=最大音节，
    撇号=强制边界）。可达性 DP 排除死路，重建时每个位置取最长合法音节。
    切不完时丢掉尾部的音节前缀——输入没打完，打全后自然切全。"""
    n = len(ch)
    reach = [False] * (n + 1)
    reach[0] = True
    for i in range(1, n + 1):
        for j in range(max(0, i - MAX_SYL_LEN), i):
            if reach[j] and ch[j:i] in SYL_ALLOW:
                reach[i] = True
                break
    end = n if reach[n] else None
    if end is None:
        # 尾前缀兜底：最长可切分前缀 + 剩余是某音节的前缀（输入未打完）
        for k in range(n - 1, 0, -1):
            if reach[k] and ch[k:] in SYL_PREFIX:
                end = k
                break
        if end is None:
            return None
    out = []
    p = 0
    while p < end:
        for q in range(min(MAX_SYL_LEN, end - p), 0, -1):
            if reach[p + q] and ch[p:p + q] in SYL_ALLOW:
                out.append(ch[p:p + q])
                p += q
                break
        else:
            return None  # 理论不可达，防御性兜底
    return out


def segment_pinyin(raw):
    """原始拼音串 → 音节列表。撇号强制分界；无法处理的输入返回 []（原生兜底）。"""
    out = []
    for part in raw.lower().split("'"):
        t = "".join(ch for ch in part if "a" <= ch <= "z")
        if not t:
            continue
        segs = _seg_chunk(t)
        if segs is None:
            return []
        out.extend(segs)
    return out


def est_syllables(py):
    """v2 长度上限用的音节数估计。
    逐段切分：完整段计音节数 + 被丢弃的尾段计 1（输入没打完，模型补全）；
    完全切不开的段：纯声母串（简拼 bjdx）按字母数，带元音的垃圾串计 0
    （返回空候选 → 原生兜底，不给英文单词出 [T] 噪声）。"""
    est = 0
    for part in py.lower().split("'"):
        t = "".join(ch for ch in part if "a" <= ch <= "z")
        if not t:
            continue
        segs = _seg_chunk(t)
        if segs is not None:
            est += len(segs) + (1 if "".join(segs) != t else 0)
        else:
            runs = 0
            prev_vowel = False
            for ch in t:
                vowel = ch in "aeiouv"
                if vowel and not prev_vowel:
                    runs += 1
                prev_vowel = vowel
            est += len(t) if runs == 0 else 0
    return est


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # 静默：击键路径上不打日志

    def _send(self, code, body: bytes, ctype="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, b"ok")
        else:
            self._send(404, b"not found")

    def do_POST(self):
        if self.path != "/decode":
            self._send(404, b"not found")
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(n).decode("utf-8")
            t0 = time.perf_counter()
            parts = body.split("\t")
            ctx = parts[0] if parts else ""
            syl_str = parts[1] if len(parts) > 1 else ""
            ca = parts[2].strip() if len(parts) > 2 else ""  # 右上下文（v2 可选）
            app = parts[3].strip() if len(parts) > 3 else ""  # 前台 App（2.9 场景先验）
            title = parts[4].strip() if len(parts) > 4 else ""  # 窗口标题（场景细化）
            # 交互路径：上文截断（v2 建议 64=训练分布上限；48 更快）
            ctx = ctx[-CTX_LEN:]
            if getattr(DEC, "is_v2", False):
                # v2 字母级：原始拼音串直接进模型（不切分），est 只用于估长度上限
                py = "".join(ch for ch in syl_str.strip().lower() if "a" <= ch <= "z")
                if not py:
                    self._send(200, b"")
                    return
                est = est_syllables(py)
                if est <= 0:
                    # 切不开且非简拼形态（英文单词等）→ 空候选，原生兜底
                    self._send(200, b"")
                    return
                cands = DEC.beam(ctx, py, ca=ca, est_syl=est, beam=2,
                                 margin=EARLY_STOP)
                if app:
                    load_profiles()
                    cands = apply_app_prior(cands, app)
                load_knn()
                cands = apply_knn(cands, py, ctx)
            else:
                # 已空格分隔 → 直接用；否则当作原始连续拼音切分
                if " " in syl_str.strip():
                    syl = syl_str.strip().split()
                else:
                    syl = segment_pinyin(syl_str.strip())
                if not syl:
                    # 部分输入（如单个声母）切分不出音节：返回空候选，不是错误
                    print(f"[decode] 无法切分（视为无候选）: {syl_str!r}", file=sys.stderr)
                    self._send(200, b"")
                    return
                cands = DEC.beam(ctx, syl, beam=2)
                if app:
                    load_profiles()
                    cands = apply_app_prior(cands, app)
                load_knn()
                key = "".join(ch for ch in syl_str.lower() if "a" <= ch <= "z")
                cands = apply_knn(cands, key, ctx)
            dt = (time.perf_counter() - t0) * 1000
            print(f"[decode] {dt:5.1f}ms ctx={len(ctx)} in={syl_str!r} "
                  f"app={app!r} title={title[:24]!r} -> {cands[:1]}", file=sys.stderr)
            kin = py if getattr(DEC, "is_v2", False) else key  # kNN 查表键
            lines = "".join(
                f"{t}\t{-i}\t{candidate_evidence(t, kin, ctx, app)}\n"
                for i, t in enumerate(cands))
            self._send(200, lines.encode("utf-8"))
        except Exception as e:  # 引擎任何异常都不能拖死输入法
            print(f"[decode] error: {e}", file=sys.stderr)
            self._send(500, f"engine error: {e}".encode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8137)
    ap.add_argument("--v2", action="store_true",
                    help="用 2.0 字母级模型（vocab2 + onnx_*{prefix}.onnx）")
    ap.add_argument("--prefix", default="auto",
                    help="v2 模型文件名后缀；auto=读 engine/model_active.txt")
    ap.add_argument("--ctx-len", type=int, default=48,
                    help="serving 上文长度（v2 建议 64）")
    ap.add_argument("--early-stop", type=float, default=3.0,
                    help="beam 置信度早停阈值（负数=关闭）")
    args = ap.parse_args()

    global DEC, CTX_LEN, EARLY_STOP
    CTX_LEN = args.ctx_len
    EARLY_STOP = None if args.early_stop and args.early_stop < 0 else args.early_stop
    if args.prefix == "auto":
        # 指针文件：nightly 发布新模型时只改这个文件，绝不覆盖在线进程正在用的 onnx
        ptr = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "model_active.txt")
        try:
            with open(ptr, encoding="utf-8") as f:
                args.prefix = f.read().strip()
        except OSError:
            args.prefix = ""
        print(f"active model prefix: '{args.prefix}'", file=sys.stderr)
    load_syllables()  # 两条路径都要：1.x 切分输入，v2 估计输出长度上限
    if args.v2:
        from dataset import Vocab2
        from infer_cpu import DecoderV2
        v = Vocab2("vocab2.json")
        DEC = DecoderV2(v, prefix=args.prefix)
        print(f"engine ready (v2{args.prefix}) on 127.0.0.1:{args.port}",
              file=sys.stderr)
    else:
        v = Vocab("vocab.json")
        DEC = Decoder(v)
        print(f"engine ready on 127.0.0.1:{args.port}", file=sys.stderr)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
