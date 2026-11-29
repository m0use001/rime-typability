// Typability Translator：把音节交给本地引擎侧车，把返回的候选包成 Rime 候选。
// 超时/出错 → 返回 nullptr，Rime 原生翻译器继续填候选（永不卡死打字）。
#pragma once

#include <rime/common.h>  // an / signal 等 rime 别名，必须最先
#include <rime/translator.h>
#include <rime/translation.h>
#include <string>
#include <unordered_map>

namespace typability {

using namespace rime;

class TypabilityTranslator : public Translator {
 public:
  explicit TypabilityTranslator(const Ticket& ticket)
      : Translator(ticket) {}

  an<Translation> Query(const std::string& input,
                        const Segment& segment) override;

 private:
  // 简单 LRU 缓存：同一 (ctx|input) 不重复请求引擎
  std::unordered_map<std::string, std::string> cache_;
};

}  // namespace typability
