// Typability Translator 实现。
//
// 流程：拼上下文 + 原始拼音 → HTTP POST 引擎侧车 → 解析行协议 → FifoTranslation。
// 行协议：每行 "text\tscore"，空行结尾。

#include "typability_translator.h"
#include "http_client.h"

#include <rime/candidate.h>
#include <rime/engine.h>
#include <rime/context.h>
#include <rime/commit_history.h>
#include <rime/translation.h>

namespace typability {

static std::string build_ctx(rime::Engine* engine) {
  if (!engine) return "";
  auto ctx = engine->context();
  if (!ctx) return "";
  const auto& hist = ctx->commit_history();
  // 从最近一条往回拼，最多 128 字
  std::string out;
  for (auto it = hist.rbegin(); it != hist.rend() && out.size() < 128; ++it) {
    out = it->text + out;
  }
  if (out.size() > 128) out = out.substr(out.size() - 128);
  return out;
}

an<rime::Translation> TypabilityTranslator::Query(const std::string& input,
                                                  const rime::Segment& segment) {
  if (input.empty()) return nullptr;

  // engine_（protected 成员）双端可用；上游新版 librime 删了 engine() 访问器
  std::string ctx = build_ctx(engine_);
  std::string key = ctx + "|" + input;

  auto it = cache_.find(key);
  std::string body;
  if (it != cache_.end()) {
    body = it->second;
  } else {
    // body = "ctx\t原始拼音\n"
    std::string req = ctx + "\t" + input + "\n";
    bool ok = http_decode("127.0.0.1", 8137, req, 120, &body);
    if (!ok) return nullptr;  // 引擎没响应 → 落回原生候选
    if (cache_.size() > 64) cache_.clear();  // 简单清理
    cache_[key] = body;
  }

  auto fifo = rime::New<rime::FifoTranslation>();
  int rank = 0;
  // 解析每行 "text\tscore"
  size_t pos = 0;
  while (pos < body.size()) {
    size_t nl = body.find('\n', pos);
    if (nl == std::string::npos) nl = body.size();
    std::string line = body.substr(pos, nl - pos);
    pos = nl + 1;
    if (line.empty()) continue;
    size_t tab = line.find('\t');
    // 没有 tab 的行不是协议数据（例如错误文本），跳过
    if (tab == std::string::npos) continue;
    std::string text = line.substr(0, tab);
    if (text.empty()) continue;
    auto cand = rime::New<rime::SimpleCandidate>(
        "typability", segment.start, segment.end, text, "[T]");
    // 质量分高于原生候选 → 同跨度里排前面（compare: start→end→quality）
    cand->set_quality(100.0 - rank);
    fifo->Append(cand);
    rank++;
  }

  if (fifo->size() == 0) return nullptr;
  return fifo;
}

}  // namespace typability
