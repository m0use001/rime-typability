// Typability 进程内推理（Android）：ORT C++ API 直跑 enc/dec_init/dec_step 三件套，
// beam=2 与 training/infer_cpu.py DecoderV2.beam 逐行对齐。
//
// 移植三连 bug 教训（2026-12-09 Kotlin 探针实录，写本文件时逐条对照）：
//   1. top-k 必须 O(V log k)——sortedByDescending 是 O(V log V)+装箱，手机多 30ms；
//   2. 张量 buffer 只能读一次（get 耗尽 position）——跨步数据循环外拷一次；
//   3. KV 形状是 [L,B,H,T,dk]，T 每步 +1——写死 T=1 第一步恰好对、第二步起全错。
// 模型：<user_data_dir>/typability/onnx_{enc,dec_init,dec_step}_max320_nightly_int8.onnx
//       + vocab2.json（拼音字母走 letter2id，不是 char2id）。

#include "inference_android.h"

#ifdef __ANDROID__

#include <algorithm>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include <dlfcn.h>
#include <rime_api.h>
#include <rime/logging.h>  // LOG(ERROR)：librime 内置 glog 兼容层（无 rime/log.h）

#include "ort/onnxruntime_cxx_api.h"

namespace typability {
namespace {

// ---------- 词表（vocab2.json 手写状态机；Android 正则解析 JSON 会踩 ICU 转义坑） ----------

struct Vocab {
  std::unordered_map<std::string, int> char2id;
  std::unordered_map<std::string, int> letter2id;
  std::unordered_map<int, std::string> id2char;
  int bos = 1, eos = 2, pad = 0, unk = 3, sep = 4;

  bool load(const std::string& path) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    std::string json(n, '\0');
    if (fread(&json[0], 1, n, f) != (size_t)n) { fclose(f); return false; }
    fclose(f);
    if (!parse_flat(json, "char2id", char2id) ||
        !parse_flat(json, "letter2id", letter2id) || char2id.empty())
      return false;
    for (auto& kv : char2id) id2char[kv.second] = kv.first;
    auto need = [&](const char* k) -> int {
      auto it = char2id.find(k);
      return it == char2id.end() ? -1 : it->second;
    };
    bos = need("<bos>"); eos = need("<eos>");
    pad = need("<pad>"); unk = need("<unk>"); sep = need("<sep>");
    return bos >= 0 && eos >= 0;
  }

  // 扁平 {"key": {"k": v, ...}} 解析；\uXXXX 转义要处理（汉字可能被转义）
  static bool parse_flat(const std::string& j, const std::string& key,
                         std::unordered_map<std::string, int>& out) {
    std::string pat = "\"" + key + "\"";
    size_t i = j.find(pat);
    if (i == std::string::npos) return false;
    i = j.find('{', i + pat.size());
    if (i == std::string::npos) return false;
    ++i;
    auto hex4 = [&](size_t p) -> int {
      int v = 0;
      for (int k = 0; k < 4 && p + k < j.size(); ++k) {
        char c = j[p + k];
        int d = (c >= '0' && c <= '9') ? c - '0'
              : (c >= 'a' && c <= 'f') ? c - 'a' + 10
              : (c >= 'A' && c <= 'F') ? c - 'A' + 10 : -1;
        if (d < 0) return -1;
        v = v * 16 + d;
      }
      return v;
    };
    while (i < j.size()) {
      while (i < j.size() && isspace((unsigned char)j[i])) ++i;
      if (i >= j.size() || j[i] == '}') break;
      if (j[i] == ',') { ++i; continue; }
      if (j[i] != '"') break;
      ++i;
      std::string k;
      while (i < j.size() && j[i] != '"') {
        if (j[i] == '\\' && i + 1 < j.size()) {
          ++i;
          switch (j[i]) {
            case 'n': k += '\n'; break;
            case 't': k += '\t'; break;
            case 'r': k += '\r'; break;
            case 'u': {
              int cp = hex4(i + 1);
              if (cp < 0) break;
              i += 4;
              // BMP 内 UTF-8 编码
              if (cp < 0x80) k += (char)cp;
              else if (cp < 0x800) {
                k += (char)(0xC0 | (cp >> 6));
                k += (char)(0x80 | (cp & 0x3F));
              } else {
                k += (char)(0xE0 | (cp >> 12));
                k += (char)(0x80 | ((cp >> 6) & 0x3F));
                k += (char)(0x80 | (cp & 0x3F));
              }
              break;
            }
            default: k += j[i];
          }
        } else {
          k += j[i];
        }
        ++i;
      }
      if (i >= j.size()) break;
      ++i;  // closing quote
      while (i < j.size() && (isspace((unsigned char)j[i]) || j[i] == ':')) ++i;
      size_t ns = i;
      if (i < j.size() && (j[i] == '-' || isdigit((unsigned char)j[i]))) {
        if (j[i] == '-') ++i;
        while (i < j.size() && isdigit((unsigned char)j[i])) ++i;
        out[k] = atoi(j.c_str() + ns);
      }
    }
    return !out.empty();
  }
};

// ---------- 数值工具 ----------

void log_softmax(const float* row, int n, double* out) {
  float mx = -INFINITY;
  for (int i = 0; i < n; ++i) if (row[i] > mx) mx = row[i];
  double sum = 0;
  for (int i = 0; i < n; ++i) sum += exp((double)row[i] - mx);
  double lse = log(sum) + mx;
  for (int i = 0; i < n; ++i) out[i] = (double)row[i] - lse;
}

// top-k（O(V log k) 小顶堆）。**绝不能用 std::partial_sort 全排序**——
// 对应 Python 的 np.argpartition（O(V) 选择），装箱/全排在手机上是几十 ms 级。
void top_k(const double* lp, int n, int k, std::vector<int>& out) {
  out.clear();
  // 手写小顶堆（存分数最小的 k 个索引；堆顶=当前第 k 大的下界）
  auto less_ = [&](int a, int b) { return lp[a] > lp[b]; };  // 使堆顶为最小
  for (int i = 0; i < n; ++i) {
    if ((int)out.size() < k) {
      out.push_back(i);
      std::push_heap(out.begin(), out.end(), less_);
    } else if (lp[i] > lp[out.front()]) {
      std::pop_heap(out.begin(), out.end(), less_);
      out.back() = i;
      std::push_heap(out.begin(), out.end(), less_);
    }
  }
}

// 重复惩罚（对齐 infer_cpu._rep_penalize）
void rep_penalize(float* row, const std::vector<int>& toks, double rep,
                  bool no_repeat) {
  int last = toks.back();
  if (no_repeat && toks.size() > 1) row[last] = -1e9f;
  if (rep <= 1.0 || toks.size() <= 1) return;
  std::vector<int> seen(toks.begin() + 1, toks.end());
  std::sort(seen.begin(), seen.end());
  seen.erase(std::unique(seen.begin(), seen.end()), seen.end());
  for (int t : seen) {
    float v = row[t];
    row[t] = v > 0 ? (float)(v / rep) : (float)(v * rep);
  }
}

// ---------- 解码状态（单例 + 互斥；rime 工作线程调用） ----------

struct Decoder {
  Ort::Env env{ORT_LOGGING_LEVEL_WARNING, "typability"};
  std::unique_ptr<Ort::Session> enc, dec_init, dec_step;
  Vocab v;
  bool ready = false;
  std::string err;
};
Decoder g_dec;
std::mutex g_mu;

// FlorisBoard 等不初始化 librime 的宿主可显式设置模型根目录；
// 空串 = 走 librime user_data_dir 默认行为。
std::string g_model_dir_override;

std::string user_data_dir() {
  {
    std::lock_guard<std::mutex> lk(g_mu);
    if (!g_model_dir_override.empty()) return g_model_dir_override;
  }
  const RimeApi* rime = rime_get_api();
  if (rime && rime->get_user_data_dir_s) {
    char buf[1024] = {};
    rime->get_user_data_dir_s(buf, sizeof(buf));  // 新 API，不需 free
    if (buf[0]) return buf;
  }
  if (rime && rime->get_user_data_dir) {
    const char* d = rime->get_user_data_dir();  // deprecated：内部缓冲，**不 free**
    if (d && d[0]) return d;
  }
  return "";
}

bool ensure_loaded() {
  if (g_dec.ready) return true;
  std::string dir = user_data_dir();
  if (dir.empty()) { g_dec.err = "no rime user dir"; return false; }
  std::string base = dir + "/typability/";
  Ort::SessionOptions opts;
  opts.SetIntraOpNumThreads(1);   // 手机端实测单线程最优（NNAPI 慢 3~7x）
  opts.SetInterOpNumThreads(1);
  try {
    g_dec.enc = std::make_unique<Ort::Session>(
        g_dec.env, (base + "onnx_enc_max320_nightly_int8.onnx").c_str(), opts);
    g_dec.dec_init = std::make_unique<Ort::Session>(
        g_dec.env, (base + "onnx_dec_init_max320_nightly_int8.onnx").c_str(), opts);
    g_dec.dec_step = std::make_unique<Ort::Session>(
        g_dec.env, (base + "onnx_dec_step_max320_nightly_int8.onnx").c_str(), opts);
  } catch (const std::exception& e) {
    g_dec.err = std::string("session: ") + e.what();
    return false;
  }
  if (!g_dec.v.load(base + "vocab2.json")) {
    g_dec.err = "vocab2.json missing";
    return false;
  }
  g_dec.ready = true;
  return true;
}

// KV 缓存（[L,B,H,T,dk]；T 每步增长——教训 #3）
struct Kv {
  std::vector<float> data;
  std::vector<int64_t> shape;  // 全维保留，绝不写死
  int64_t inner() const {  // 每 (L,B) 单元块大小，含 T
    return shape[2] * shape[3] * shape[4];
  }
  int64_t b() const { return shape[1]; }

  Kv gather(const std::vector<int>& pidx) const {
    int64_t l = shape[0], h = shape[2], t = shape[3], dk = shape[4];
    int64_t in = inner();
    Kv out;
    out.shape = {l, (int64_t)pidx.size(), h, t, dk};
    out.data.resize(l * pidx.size() * in);
    for (int64_t li = 0; li < l; ++li)
      for (size_t bi = 0; bi < pidx.size(); ++bi)
        memcpy(out.data.data() + (li * pidx.size() + bi) * in,
               data.data() + li * b() * in + pidx[bi] * in, in * sizeof(float));
    return out;
  }

  Kv repeat_batch(int times) const {
    int64_t l = shape[0], h = shape[2], t = shape[3], dk = shape[4];
    int64_t in = inner(), bb = b();
    Kv out;
    out.shape = {l, bb * times, h, t, dk};
    out.data.resize(l * bb * times * in);
    for (int64_t li = 0; li < l; ++li)
      for (int64_t bi = 0; bi < bb; ++bi)
        for (int k = 0; k < times; ++k)
          memcpy(out.data.data() + ((li * bb * times) + bi * times + k) * in,
                 data.data() + (li * bb + bi) * in, in * sizeof(float));
    return out;
  }
};

Kv read_kv(const Ort::Value& t) {
  const float* p = t.GetTensorData<float>();
  auto sh = t.GetTensorTypeAndShapeInfo().GetShape();
  Kv kv;
  kv.shape = sh;
  int64_t n = 1;
  for (auto d : sh) n *= d;
  kv.data.assign(p, p + n);
  return kv;
}

}  // namespace

void android_set_model_dir(const std::string& dir) {
  std::lock_guard<std::mutex> lk(g_mu);
  g_model_dir_override = dir;
}

bool android_decode_impl(const std::string& req, std::string* resp) {
  std::lock_guard<std::mutex> lk(g_mu);
  if (!ensure_loaded()) return false;

  // 解析 req："ctx\tinput\tca\tapp\ttitle\n"
  std::string ctx, input;
  {
    size_t t1 = req.find('\t');
    if (t1 == std::string::npos) return false;
    ctx = req.substr(0, t1);
    size_t t2 = req.find('\t', t1 + 1);
    input = req.substr(t1 + 1, (t2 == std::string::npos ? req.size() : t2) - t1 - 1);
  }
  // 只留 a-z（协议层已保证，兜底）
  std::string py;
  for (char c : input)
    if (c >= 'a' && c <= 'z') py += c;
  if (py.empty()) { resp->clear(); return true; }

  const Vocab& v = g_dec.v;
  int est = std::max(1, (int)py.size() / 3);
  int64_t cap = est <= 1 ? 1 : std::max<int64_t>(2, (int64_t)std::lround(1.2 * est));
  int beam = 2;
  const double length_penalty = 0.6, rep = 1.2, margin = 3.0;

  // 字母 id（letter2id；未知落 0=pad）
  std::vector<int64_t> letters;
  for (char c : py) {
    auto it = v.letter2id.find(std::string(1, c));
    letters.push_back(it == v.letter2id.end() ? 0 : it->second);
  }

  Ort::MemoryInfo meminfo =
      Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);

  // ---- enc：紧排联合序列 [ctx 汉字][拼音字母] → memory / mem_mask ----
  // 对齐 infer_cpu.DecoderV2.encode（ca 为空的手机路径）：
  //   char_ids = cb + [0]*len(letters)
  //   syl_tok  = [0]*len(cb) + letters
  // enc_chars = char2id.get(c, unk)（unk 兜底，不是跳过）；CTX_MAX=128, PINYIN_MAX=96
  std::vector<int64_t> cb;
  {
    size_t i = 0;
    while (i < ctx.size() && cb.size() < 128) {
      unsigned char c = ctx[i];
      int len = c < 0x80 ? 1 : (c >= 0xF0 ? 4 : (c >= 0xE0 ? 3 : (c >= 0xC0 ? 2 : 1)));
      if (i + len > ctx.size()) break;
      std::string ch = ctx.substr(i, len);
      auto it = v.char2id.find(ch);
      cb.push_back(it == v.char2id.end() ? v.unk : it->second);
      i += len;
    }
  }
  if (letters.size() > 96) letters.resize(96);
  if (cb.empty() && letters.empty()) { resp->clear(); return true; }

  std::vector<int64_t> char_ids, syl_tok;
  char_ids.reserve(cb.size() + letters.size());
  syl_tok.reserve(cb.size() + letters.size());
  for (int64_t id : cb) char_ids.push_back(id);
  for (size_t i = 0; i < letters.size(); ++i) char_ids.push_back(0);
  for (size_t i = 0; i < cb.size(); ++i) syl_tok.push_back(0);
  for (int64_t id : letters) syl_tok.push_back(id);
  // rank 2 [1, seq]：模型带 batch 维，传 rank 1 会 Ort::Exception（SIGABRT 闪退）
  std::vector<int64_t> seq_shape = {1, (int64_t)char_ids.size()};

  Ort::Value char_v = Ort::Value::CreateTensor<int64_t>(
      meminfo, char_ids.data(), char_ids.size(), seq_shape.data(), 2);
  Ort::Value syl_v = Ort::Value::CreateTensor<int64_t>(
      meminfo, syl_tok.data(), syl_tok.size(), seq_shape.data(), 2);

  const char* enc_in[] = {"char_ids", "syl_tok"};
  const char* enc_out[] = {"memory", "mem_mask"};
  std::vector<Ort::Value> enc_out_v;
  {
    Ort::RunOptions ro;
    std::vector<Ort::Value> ins;
    ins.push_back(std::move(char_v));
    ins.push_back(std::move(syl_v));
    enc_out_v = g_dec.enc->Run(ro, enc_in, ins.data(), 2, enc_out, 2);
  }
  // mem/mem_mask 数据拷出（教训 #2：Use/释放后不能再读）
  Ort::Value mem_val = std::move(enc_out_v[0]);
  Ort::Value mask_val = std::move(enc_out_v[1]);

  // mem_mask 行（循环外读一次）
  std::vector<int64_t> mask_shape =
      mask_val.GetTensorTypeAndShapeInfo().GetShape();
  int64_t mm_len = mask_shape.size() >= 2 ? mask_shape[1] : 0;
  std::vector<int64_t> mm_row(mm_len);
  if (mm_len > 0) {
    const int64_t* mp = mask_val.GetTensorData<int64_t>();
    memcpy(mm_row.data(), mp, mm_len * sizeof(int64_t));
  }

  // ---- dec_init：[BOS] → 首 logits + sk/sv + ck/cv（输入无 pos，与图一致） ----
  std::vector<int64_t> tok0 = {v.bos};
  std::vector<int64_t> tok0_shape = {1, 1};
  Ort::Value tok0v = Ort::Value::CreateTensor<int64_t>(
      meminfo, tok0.data(), 2, tok0_shape.data(), 2);

  const char* init_in[] = {"tok", "memory", "mem_mask"};
  const char* init_out[] = {"logits", "sk", "sv", "ck", "cv"};
  std::vector<Ort::Value> init_out_v;
  {
    Ort::RunOptions ro;
    std::vector<Ort::Value> ins;
    ins.push_back(std::move(tok0v));
    ins.push_back(std::move(mem_val));
    ins.push_back(std::move(mask_val));
    init_out_v = g_dec.dec_init->Run(ro, init_in, ins.data(), 3, init_out, 5);
  }

  auto logits0 = std::move(init_out_v[0]);
  Kv sk = read_kv(init_out_v[1]);
  Kv sv = read_kv(init_out_v[2]);
  // ck/cv 拷出（Ort::Value move-only，不能跨步复用同一 Value 对象）；
  // 每步用 CreateTensor 包装同一个 buffer，零拷贝
  Kv ck = read_kv(init_out_v[3]);
  Kv cv = read_kv(init_out_v[4]);

  // ---- beam 初始化 ----
  const float* lg0 = logits0.GetTensorData<float>();
  int64_t vocab_n = logits0.GetTensorTypeAndShapeInfo().GetElementCount();
  std::vector<double> lp0(vocab_n);
  log_softmax(lg0, (int)vocab_n, lp0.data());
  std::vector<int> top0;
  top_k(lp0.data(), (int)vocab_n, beam, top0);

  struct Beam { std::vector<int> toks; double score; int pidx; };
  std::vector<Beam> beams;
  for (size_t i = 0; i < top0.size(); ++i)
    beams.push_back({{v.bos, top0[i]}, lp0[top0[i]], (int)i});
  sk = sk.repeat_batch(beam);
  sv = sv.repeat_batch(beam);
  std::vector<std::pair<std::vector<int>, double>> finished;
  int64_t pos = 1;

  auto cap_tokens = cap;  // 输出上限（含 bos）

  while (!beams.empty() && pos < cap_tokens) {
    std::vector<int> active;
    for (int i = 0; i < (int)beams.size(); ++i)
      if (beams[i].toks.back() != v.eos) active.push_back(i);
    if (active.empty()) break;

    std::vector<int> pidx;
    for (int i : active) pidx.push_back(beams[i].pidx);
    Kv sub_sk = sk.gather(pidx);
    Kv sub_sv = sv.gather(pidx);

    int64_t an = active.size();
    std::vector<int64_t> tok_a(an), tok_a_shape = {an, 1};
    for (int64_t i = 0; i < an; ++i)
      tok_a[i] = beams[active[i]].toks.back();
    std::vector<int64_t> pos_a = {pos}, pos_a_shape = {1};
    // mem_mask 广播到 active 行（从缓存行复制——教训 #2）
    std::vector<int64_t> mm_data(an * mm_len);
    for (int64_t r = 0; r < an; ++r)
      memcpy(mm_data.data() + r * mm_len, mm_row.data(), mm_len * sizeof(int64_t));

    Ort::Value tok_av = Ort::Value::CreateTensor<int64_t>(
        meminfo, tok_a.data(), tok_a.size(), tok_a_shape.data(), 2);
    Ort::Value pos_av = Ort::Value::CreateTensor<int64_t>(
        meminfo, pos_a.data(), 1, pos_a_shape.data(), 1);
    Ort::Value sk_v = Ort::Value::CreateTensor<float>(
        meminfo, sub_sk.data.data(), sub_sk.data.size(),
        const_cast<int64_t*>(sub_sk.shape.data()), sub_sk.shape.size());
    Ort::Value sv_v = Ort::Value::CreateTensor<float>(
        meminfo, sub_sv.data.data(), sub_sv.data.size(),
        const_cast<int64_t*>(sub_sv.shape.data()), sub_sv.shape.size());
    std::vector<int64_t> mm_shape = {an, mm_len};
    Ort::Value mm_v = Ort::Value::CreateTensor<int64_t>(
        meminfo, mm_data.data(), mm_data.size(), mm_shape.data(), 2);

    const char* step_in[] = {"tok", "pos", "sk", "sv", "ck", "cv", "mem_mask"};
    const char* step_out[] = {"logits", "sk_out", "sv_out"};  // 图输出名（非 sk/sv）
    std::vector<Ort::Value> step_out_v;
    {
      Ort::RunOptions ro;
      std::vector<Ort::Value> ins;
      ins.push_back(std::move(tok_av));
      ins.push_back(std::move(pos_av));
      ins.push_back(std::move(sk_v));
      ins.push_back(std::move(sv_v));
      // cross-KV 每步零拷贝包装同一 buffer（Value 不可拷贝，只能重建包装）
      Ort::Value ck_v = Ort::Value::CreateTensor<float>(
          meminfo, ck.data.data(), ck.data.size(),
          const_cast<int64_t*>(ck.shape.data()), ck.shape.size());
      Ort::Value cv_v = Ort::Value::CreateTensor<float>(
          meminfo, cv.data.data(), cv.data.size(),
          const_cast<int64_t*>(cv.shape.data()), cv.shape.size());
      ins.push_back(std::move(ck_v));
      ins.push_back(std::move(cv_v));
      ins.push_back(std::move(mm_v));
      step_out_v = g_dec.dec_step->Run(ro, step_in, ins.data(), 7, step_out, 3);
    }

    const float* lg = step_out_v[0].GetTensorData<float>();
    int64_t lg_n = step_out_v[0].GetTensorTypeAndShapeInfo().GetElementCount();
    int64_t row_n = lg_n / an;
    Kv sk_a = read_kv(step_out_v[1]);
    Kv sv_a = read_kv(step_out_v[2]);

    // 候选扩展
    struct Cand { std::vector<int> toks; double score; int parent; };
    std::vector<Cand> cands;
    for (int64_t j = 0; j < an; ++j) {
      const Beam& b = beams[active[j]];
      std::vector<float> row(lg + j * row_n, lg + (j + 1) * row_n);
      rep_penalize(row.data(), b.toks, rep, est <= 1);
      std::vector<double> lp(row_n);
      log_softmax(row.data(), (int)row_n, lp.data());
      std::vector<int> top;
      top_k(lp.data(), (int)row_n, beam, top);
      for (int k : top) {
        auto t = b.toks;
        t.push_back(k);
        cands.push_back({std::move(t), b.score + lp[k], (int)j});
      }
    }
    for (auto& f : finished) cands.push_back({f.first, f.second, -1});
    // 长度惩罚排序（降序）
    auto norm = [&](const Cand& c) {
      return c.score / std::pow((double)c.toks.size(), length_penalty);
    };
    std::stable_sort(cands.begin(), cands.end(),
                     [&](const Cand& a, const Cand& b) { return norm(a) > norm(b); });
    if ((int)cands.size() > beam) cands.resize(beam);

    std::vector<Cand> new_beams;
    std::vector<std::pair<std::vector<int>, double>> new_finished;
    for (auto& c : cands) {
      if (c.toks.back() == v.eos)
        new_finished.push_back({c.toks, c.score});
      else
        new_beams.push_back(std::move(c));
    }
    // 置信度早停（M6.5，margin=3.0）
    if (!new_finished.empty() && !new_beams.empty()) {
      double top_f = -1e18, top_a = -1e18;
      for (auto& f : new_finished) top_f = std::max(top_f, f.second);
      for (auto& b : new_beams) top_a = std::max(top_a, b.score);
      int64_t ln = std::max<int64_t>(1, (int64_t)new_finished[0].first.size() - 1);
      if ((top_f - top_a) / (double)ln > margin) {
        beams.clear();
        finished = std::move(new_finished);
        break;
      }
    }
    if (!new_beams.empty()) {
      std::vector<int> pn;
      for (auto& b : new_beams) pn.push_back(b.parent);
      sk = sk_a.gather(pn);
      sv = sv_a.gather(pn);
      beams.clear();
      for (int i = 0; i < (int)new_beams.size(); ++i)
        beams.push_back({std::move(new_beams[i].toks), new_beams[i].score, i});
    } else {
      beams.clear();
    }
    finished = std::move(new_finished);
    ++pos;
  }

  // 汇总输出（按长度归一降序）
  std::vector<std::pair<std::vector<int>, double>> all;
  for (auto& b : beams) all.push_back({b.toks, b.score});
  for (auto& f : finished) all.push_back(f);
  std::stable_sort(all.begin(), all.end(), [&](const auto& a, const auto& b) {
    return a.second / std::pow((double)a.first.size(), length_penalty) >
           b.second / std::pow((double)b.first.size(), length_penalty);
  });

  resp->clear();
  int rank = 0;
  for (auto& p : all) {
    // dec_chars：跳过 bos（及 eos）
    std::string text;
    for (size_t i = 1; i < p.first.size(); ++i) {
      int id = p.first[i];
      if (id == v.eos || id == v.bos) break;
      auto it = v.id2char.find(id);
      if (it != v.id2char.end()) text += it->second;
    }
    if (text.empty()) continue;
    *resp += text + "\t" + std::to_string(-rank) + "\t0\n";
    if (++rank >= 8) break;
  }
  return true;
}

bool android_decode(const std::string& req, std::string* resp) {
  try {
    return android_decode_impl(req, resp);
  } catch (const Ort::Exception& e) {
    // 推理失败回落原生候选，绝不能炸掉 IME 进程（SIGABRT 会让键盘整个闪退）
    LOG(ERROR) << "[typability] android decode Ort::Exception: " << e.what();
    return false;
  } catch (const std::exception& e) {
    LOG(ERROR) << "[typability] android decode: " << e.what();
    return false;
  }
}

// ---------------------------------------------------------------------------
// 异步推理层
//
// 手机端实测：filter 在 rime 主线程同步推理 → 每按一键 CPU 飙到 86%、按键发涩。
// 改成「先给原生候选，模型结果后台算好、下一次菜单构建时生效」（Gboard 同款策略）：
//   - android_decode_cached(req, out)：同步查结果缓存，命中即用（微秒级）
//   - android_decode_submit(req)：把请求丢给后台 worker；同 key 已在算/已算完则忽略
//   - worker：算完写缓存；librime 的候选菜单是惰性重建的，下一次 Apply 自然带上新结果
// ---------------------------------------------------------------------------
namespace {

struct AsyncState {
  std::mutex mu;
  std::condition_variable cv;
  std::deque<std::string> queue;                 // 待算请求
  std::unordered_set<std::string> pending;       // 正在算 / 已排队
  std::unordered_map<std::string, std::string> done;  // 已完成结果
  std::thread worker;
  bool stop = false;
};

AsyncState& async_state() {
  static AsyncState* s = new AsyncState();  // 常驻，避免静态析构顺序问题
  return *s;
}

void async_worker(AsyncState* st) {
  for (;;) {
    std::string req;
    {
      std::unique_lock<std::mutex> lk(st->mu);
      st->cv.wait(lk, [&] { return st->stop || !st->queue.empty(); });
      if (st->stop && st->queue.empty()) return;
      req = st->queue.front();
      st->queue.pop_front();
    }
    std::string out;
    bool ok = false;
    auto t0 = std::chrono::steady_clock::now();
    try {
      ok = android_decode(req, &out);
    } catch (...) {
      ok = false;
    }
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now() - t0).count();
    LOG(INFO) << "[typability] android async decode " << ms << "ms ok=" << ok;
    std::lock_guard<std::mutex> lk(st->mu);
    st->pending.erase(req);
    if (ok && !out.empty()) {
      // 缓存有上限，避免长会话无限增长（输入串短，条目天然不多）
      if (st->done.size() > 64) st->done.clear();
      st->done[req] = out;
    }
  }
}

}  // namespace

// C++ 入口（filter 与 JNI 共用）
bool android_decode_cached(const std::string& req, std::string* resp) {
  AsyncState& st = async_state();
  std::lock_guard<std::mutex> lk(st.mu);
  auto it = st.done.find(req);
  if (it == st.done.end()) return false;
  *resp = it->second;
  return true;
}

void android_decode_submit(const std::string& req) {
  AsyncState& st = async_state();
  std::unique_lock<std::mutex> lk(st.mu);
  if (st.done.count(req) || st.pending.count(req)) return;
  // 2026-12-18：打字是连续击键（nihao 五键）。旧逻辑把这 5 个中间态全部排队，
  // 单 worker 串行跑 max320 模型 → 最后一键的结果要等前 4 次跑完，延迟数秒。
  // 中间态没有价值：新请求到来时丢掉所有排队中的旧请求，只算最新的。
  // 注意：正在执行的那个没法中断（ORT session 非线程安全），但最多只多等一次。
  st.queue.clear();
  st.pending.clear();
  st.pending.insert(req);
  st.queue.push_back(req);
  if (!st.worker.joinable()) {
    st.worker = std::thread(async_worker, &st);
  }
  lk.unlock();
  st.cv.notify_one();
}

}  // namespace typability

#endif  // __ANDROID__
