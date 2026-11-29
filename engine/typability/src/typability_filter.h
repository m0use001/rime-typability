// Typability Filter：用整段输入的音节向引擎要整句候选，插到候选列表最前。
// 这是 Translator 做不到的（Rime 按音节分段调用 Translator，拿不到整段）。
// SegmentParse（本 fork 的扩展）提供引擎自己的音节切分与规范音码。
#pragma once

#include <rime/common.h>
#include <rime/filter.h>
#include <rime/translation.h>
#include <string>
#include <unordered_map>

namespace typability {

using namespace rime;

class TypabilityFilter : public Filter {
 public:
  explicit TypabilityFilter(const Ticket& ticket) : Filter(ticket) {}

  an<Translation> Apply(an<Translation> translation,
                        CandidateList* candidates) override;

 private:
  std::unordered_map<std::string, std::string> cache_;
};

}  // namespace typability
