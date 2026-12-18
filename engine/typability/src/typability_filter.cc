// Typability Filter 实现。
//
// 流程：当前活动段的原始字母 + 左上下文（commit_history + 前序已选段）→
// HTTP 问引擎要续写候选 → 插在该段候选列表最前。超时/失败 → 原样返回
// （原生候选照旧）。引擎死了绝不拖慢打字（熔断）。

#include "typability_filter.h"
#include "app_name.h"
#include "http_client.h"

#include <rime/candidate.h>
#include <rime/composition.h>
#include <rime/context.h>
#include <rime/engine.h>
#include <rime/commit_history.h>
#include <rime/translation.h>

#include <chrono>
#include <vector>

namespace typability {

// 引擎不可用时的熔断：连续 2 次失败 → 3 秒内不再发请求。
static int g_fails = 0;
// Windows 的 min/max 宏会污染 std::min/max，用括号包住规避
static std::chrono::steady_clock::time_point g_cooldown_until =
    (std::chrono::steady_clock::time_point::min)();

// commit_history：更早（本 composition 之前）已提交的文本。
// 注意：composition 内部分段选择的候选（如选了「混」后的剩余段）此时
// 还没进 commit_history，要单独从 composition 的前序已选段取（见 Apply）。
static std::string build_history(rime::Engine* engine) {
  if (!engine) return "";
  auto ctx = engine->context();
  if (!ctx) return "";
  const auto& hist = ctx->commit_history();
  std::string out;
  for (auto it = hist.rbegin(); it != hist.rend() && out.size() < 128; ++it) {
    out = it->text + out;
  }
  if (out.size() > 128) out = out.substr(out.size() - 128);
  return out;
}

an<Translation> TypabilityFilter::Apply(an<Translation> translation,
                                        CandidateList* candidates) {
  auto* ctx = engine_ ? engine_->context() : nullptr;
  if (!ctx) return translation;

  // Rime 按段翻译，本 filter 只挂在 comp.back()（当前活动段）的菜单上；
  // 而 ctx->input() 永远是整个 composition 的原始串——用户在前面段选完字
  // （如 hunyuan 选了「混」）后它依然是 "hunyuan"。必须按活动段切片，
  // 否则剩余输入的菜单里模型仍拿全串从头重算，无视用户已做的选择
  //（实测：选完首段后，剩余段的菜单仍会从全串重推同音错词）。
  auto& comp = ctx->composition();
  if (comp.empty()) return translation;
  const Segment& seg = comp.back();
  const std::string& full = ctx->input();
  if (seg.end <= seg.start || seg.end > full.size()) return translation;
  const std::string input = full.substr(seg.start, seg.end - seg.start);
  // 单字母也过（2026-12-04）：打一个字母（如 n → 你）同样要神经候选。
  // 只挡空输入；单字母请求只发生在每次组词的第一个键击，开销可忽略。
  if (input.empty()) return translation;

  // 左上下文 = 更早的已提交文本 + 本 composition 前序段的已选候选文本。
  // 例：composition 为 [混|yuan] 时，前序段给「混」，模型以 混+yuan 续写。
  std::string ctx_text = build_history(engine_);
  for (size_t i = 0; i + 1 < comp.size(); ++i) {
    const Segment& s = comp[i];
    if (auto c = s.GetSelectedCandidate()) {
      ctx_text += c->text();
    } else if (s.end > s.start && s.end <= full.size()) {
      ctx_text += full.substr(s.start, s.end - s.start);
    }
  }

  LOG(INFO) << "[typability] apply seg=[" << seg.start << "," << seg.end
            << ") input='" << input << "' ctx='" << ctx_text << "'";

  std::string app = ForegroundApp();
  std::string title = ForegroundWindowTitle();
  std::string key = ctx_text + "|" + input + "|" + app + "|" + title;
  std::string body;

#ifdef __ANDROID__
  // Android：进程内推理走异步通道——先查已完成的结果（微秒级），没有就提交后台
  // 计算并立即返回原生候选。librime 的候选菜单惰性重建，后台算完后下一次
  // Apply 会自动带上神经结果（真机实测同步推理会让 CPU 飙到 86%、按键发涩）。
  {
    std::string req = ctx_text + "\t" + input + "\t\t" + app + "\t" + title + "\n";
    std::string cached;
    if (!http_decode_cached(req, &cached)) {
      http_decode_submit(req);
      return translation;  // 先给原生候选，神经结果下一轮菜单生效
    }
    body = cached;
  }
  // 2026-12-18 关键修复：模型输出不再直接当候选注入。
  // 旧实现把 translation 耗尽后重建菜单，Menu 反复 AddFilter 会逐轮吃掉原生候选，
  // 最后只剩 2 个神经候选（实测 nihao → 「你 | 逆」），坏词也直接进候选列表。
  // 现在只做非破坏性重排：按模型词序给 Menu 已缓存的候选改 quality，
  // 不增删候选、不消耗 translation，原样返回。
  std::vector<std::string> model_order;
  {
    size_t pos = 0;
    while (pos < body.size() && model_order.size() < 8) {
      size_t nl = body.find('\n', pos);
      if (nl == std::string::npos) nl = body.size();
      std::string line = body.substr(pos, nl - pos);
      pos = nl + 1;
      size_t tab = line.find('\t');
      std::string text = (tab == std::string::npos) ? line : line.substr(0, tab);
      if (!text.empty()) model_order.push_back(text);
    }
  }
  if (!model_order.empty() && candidates) {
    float top_q = -1e9f;
    for (auto& c : *candidates) {
      if (c && c->quality() > top_q) top_q = c->quality();
    }
    for (auto& c : *candidates) {
      if (!c) continue;
      for (size_t i = 0; i < model_order.size(); ++i) {
        if (c->text() == model_order[i]) {
          c->set_quality(top_q + 1.0f - i * 0.01f);  // 命中模型序 → 提到原生之前
          break;
        }
      }
    }
  }
  return translation;  // 候选集合不变，只改排序
#else
  auto it = cache_.find(key);
  if (it != cache_.end()) {
    body = it->second;
  } else {
    // 熔断中：引擎不可用，直接回落原生候选，不发任何请求
    auto now = std::chrono::steady_clock::now();
    if (now < g_cooldown_until) return translation;

    // input 是原始连续拼音，引擎侧自己做音节切分；app/title 是场景信号（2.9）
    std::string req = ctx_text + "\t" + input + "\t\t" + app + "\t" + title + "\n";
    bool ok = http_decode("127.0.0.1", 8137, req, 120, &body);
    if (!ok) {
      // 失败计数：连续 2 次后进入 3 秒冷却
      if (++g_fails >= 2) {
        g_cooldown_until = now + std::chrono::seconds(3);
        LOG(WARNING) << "[typability] engine unreachable, cooldown 3s";
      }
      return translation;  // 引擎睡/死 → 原生候选兜底
    }
    g_fails = 0;
    if (body.empty()) return translation;  // 引擎说没候选（如英文/垃圾输入）
    if (cache_.size() > 128) cache_.clear();
    cache_[key] = body;
  }
#endif  // __ANDROID__

  // 先收集原生候选、记录其 quality 底：神经候选改排在原生之后，
  // 不再用固定 1000 硬压——硬压使神经 top-1 一旦猜错，就把正确的
  // 原生候选挤到后面（实测非首选事件里 95% 选的是原生候选）。
  std::vector<an<Candidate>> natives;
  float native_min_q = 1e9f;
  float native_max_q = -1e9f;
  for (; !translation->exhausted(); translation->Next()) {
    if (auto c = translation->Peek()) {
      natives.push_back(c);
      float q = c->quality();
      if (q < native_min_q) native_min_q = q;
      if (q > native_max_q) native_max_q = q;
    }
  }
  const bool has_native = !natives.empty();

  auto head = New<FifoTranslation>();
  int rank = 0;
  size_t pos = 0;
  while (pos < body.size() && rank < 8) {
    size_t nl = body.find('\n', pos);
    if (nl == std::string::npos) nl = body.size();
    std::string line = body.substr(pos, nl - pos);
    pos = nl + 1;
    if (line.empty()) continue;
    size_t tab = line.find('\t');
    if (tab == std::string::npos) continue;
    std::string text = line.substr(0, tab);
    if (text.empty()) continue;
    // 可选第 3 段：证据级（2.6 融合排序注解，server 打）。
    // 3=强 kNN（同上文/高频记忆） 2=kNN 1=场景 0/缺省=纯模型。
    int evidence = 0;
    size_t tab2 = line.find('\t', tab + 1);
    if (tab2 != std::string::npos) {
      // 读第 3 段（evidence），不是第 2 段（-rank）——原先读 tab+1 会把
      // rank 当证据级，evidence 恒 ≤0，2.6 的强 kNN 提顶从未生效过。
      evidence = atoi(line.c_str() + tab2 + 1);
    }
    if (text.empty()) continue;
    // 候选只覆盖当前活动段（模型给出的就是这段输入的续写文本），
    // 选它时 Rime 才能正确截断/提交，不会碰前面的已选段。
    auto cand = New<SimpleCandidate>("typability", seg.start, seg.end, text,
                                     "[T]");
    // 融合排序（2.6）：默认仍在原生之后（A 方案，防神经 top-1 猜错挤掉原生）；
    // 但强 kNN 证据（≥3：同上文/高频记忆）提顶到原生之上——用户历史强记忆
    // 比词典排序更可信，这是"选出但没排第一"的解药。
    float q;
    if (!has_native) {
      q = 1000.0f - rank;
    } else if (evidence >= 3) {
      q = native_max_q + 1.0f - rank * 0.01f;  // 提顶，组内按模型序
    } else {
      q = native_min_q - 0.5f - rank * 0.1f;
    }
    cand->set_quality(q);
    head->Append(cand);
    rank++;
  }
  if (rank == 0) return translation;

  // 原生候选按原排序在前
  for (auto& c : natives) head->Append(c);
  return head;
}

}  // namespace typability
