// Typability 模块入口：注册整句 Filter + 反馈 Logger（+ 神经翻译器，备用）。

#include <rime/common.h>
#include <rime_api.h>
#include <rime/registry.h>

#include "typability_filter.h"
#include "typability_logger.h"
#include "typability_translator.h"

using namespace rime;

static void rime_typability_initialize() {
  LOG(INFO) << "typability plugin loaded (translator + filter + logger)";
  Registry& r = Registry::instance();
  r.Register("typability_translator", new Component<typability::TypabilityTranslator>);
  r.Register("typability_filter", new Component<typability::TypabilityFilter>);
  r.Register("typability_logger", new Component<typability::TypabilityLogger>);
}

static void rime_typability_finalize() {}

RIME_REGISTER_MODULE(typability)
