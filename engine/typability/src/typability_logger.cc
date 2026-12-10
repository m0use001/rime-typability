// Typability Logger 实现。见 typability_logger.h。
//
// 事件设计（只有三种原始事件，聚合在 Python 侧做）：
//   select  —— 用户选中候选：记录整页候选列表 + 选中下标（rank loss 的原料）
//   commit  —— 上屏：记录实上屏文本（可能不来自候选列表 → 列表外信号）
//   delete  —— 删词：负反馈
// 任何失败（文件打不开等）都静默降级，绝不能拖死输入法。

#include "typability_logger.h"

#include <rime/context.h>
#include <rime/engine.h>
#include <rime/menu.h>

#include "app_name.h"

#ifdef _WIN32
#include <direct.h>   // _mkdir
#else
#include <sys/stat.h> // mkdir(mode)
#include <rime_api.h> // get_user_data_dir_s（Android 路径）
#endif
#include <ctime>

namespace typability {

// 最小 JSON 字符串转义（控制字符按空格丢弃，够用且不会写出非法 JSON）
static std::string jesc(const std::string& s) {
  std::string out;
  out.reserve(s.size());
  for (char c : s) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += ' '; break;
      case '\r': out += ' '; break;
      case '\t': out += ' '; break;
      default: out += c;
    }
  }
  return out;
}

TypabilityLogger::TypabilityLogger(const Ticket& ticket) : Filter(ticket) {
  if (!engine_) return;
  auto ctx = engine_->context();
  if (!ctx) return;
  sel_conn_ = ctx->select_notifier().connect(
      std::bind(&TypabilityLogger::OnSelect, this, std::placeholders::_1),
      boost::signals2::at_front);  // 必须插队：引擎的 OnSelect 会 Commit+Clear，
                                   // 排它后面读到的 composition 永远是空的
  commit_conn_ = ctx->commit_notifier().connect(
      std::bind(&TypabilityLogger::OnCommit, this, std::placeholders::_1));
  del_conn_ = ctx->delete_notifier().connect(
      std::bind(&TypabilityLogger::OnDelete, this, std::placeholders::_1));
  LOG(INFO) << "[typability] logger attached";
}

bool TypabilityLogger::EnsureOpen() {
  if (log_.is_open()) return true;
#ifdef __ANDROID__
  // Android：日志写 rime 用户目录（与模型同级），POSIX mkdir
  const RimeApi* rime = rime_get_api();
  const char* udd = (rime && rime->get_user_data_dir) ? rime->get_user_data_dir() : nullptr;
  if (!udd) return false;
  std::string dir = std::string(udd) + "/typability";
  mkdir(dir.c_str(), 0777);  // 已存在则失败，忽略
  std::string path = dir + "/feedback.jsonl";
#else
  const char* appdata = std::getenv("APPDATA");
  if (!appdata) return false;
  std::string dir = std::string(appdata) + "\\Rime\\typability";
  _mkdir(dir.c_str());  // 已存在则忽略
  std::string path = dir + "\\feedback.jsonl";
#endif
  log_.open(path, std::ios::app);
  if (!log_.is_open()) {
    LOG(WARNING) << "[typability] logger cannot open " << path;
    return false;
  }
  return true;
}

void TypabilityLogger::Write(const std::string& line) {
  if (!EnsureOpen()) return;
  // 单次 write 写完整行（两个 logger 并发 append 时不易插进半行）
  log_.write(line.data(), (std::streamsize)line.size());
  log_.put('\n');
  log_.flush();  // 事件低频，逐条落盘换取崩溃安全
}

static std::string ctx_text_of(Engine* engine) {
  if (!engine) return "";
  auto ctx = engine->context();
  if (!ctx) return "";
  const auto& hist = ctx->commit_history();
  std::string out;
  for (auto it = hist.rbegin(); it != hist.rend() && out.size() < 96; ++it) {
    out = it->text + out;
  }
  if (out.size() > 96) out = out.substr(out.size() - 96);
  return out;
}

void TypabilityLogger::OnSelect(Context* ctx) {
  LOG(INFO) << "[typability] OnSelect comp=" << ctx->composition().size();
  try {
    if (ctx->composition().empty()) {
      LOG(INFO) << "[typability] OnSelect early-return: empty composition";
      return;
    }
    const Segment& seg = ctx->composition().back();
    if (!seg.menu) {
      LOG(INFO) << "[typability] OnSelect early-return: menu null";
      return;
    }
    auto selected = seg.GetSelectedCandidate();
    std::string cands;
    size_t n = seg.menu->candidate_count();
    if (n > 50) n = 50;
    for (size_t i = 0; i < n; ++i) {
      auto c = seg.menu->GetCandidateAt(i);
      if (!c) continue;
      if (!cands.empty()) cands += ",";
      // q = quality（2.6 融合排序的训练特征；神经/原生同尺度可比）
      cands += "{\"t\":\"" + jesc(c->text()) + "\",\"src\":\"" +
               jesc(c->type()) + "\",\"q\":" + std::to_string(c->quality()) +
               "}";
    }
    long ts = static_cast<long>(std::time(nullptr));
    std::string line = "{\"ts\":" + std::to_string(ts) +
                       ",\"platform\":\"win\",\"app\":\"" + jesc(ForegroundApp()) + "\""
                       ",\"title\":\"" + jesc(ForegroundWindowTitle()) + "\""
                       ",\"ctx\":\"" + jesc(ctx_text_of(engine_)) +
                       "\",\"input\":\"" + jesc(ctx->input()) +
                       "\",\"cands\":[" + cands +
                       "],\"sel\":" + std::to_string(seg.selected_index) +
                       ",\"sel_text\":\"" +
                       jesc(selected ? selected->text() : "") +
                       "\",\"action\":\"select\"}";
    Write(line);
    LOG(INFO) << "[typability] select written n=" << n;
  } catch (...) {
    LOG(ERROR) << "[typability] OnSelect exception swallowed";
  }
}

void TypabilityLogger::OnCommit(Context* ctx) {
  try {
    long ts = static_cast<long>(std::time(nullptr));
    std::string line = "{\"ts\":" + std::to_string(ts) +
                       ",\"platform\":\"win\",\"app\":\"" + jesc(ForegroundApp()) + "\""
                       ",\"title\":\"" + jesc(ForegroundWindowTitle()) + "\""
                       ",\"ctx\":\"" + jesc(ctx_text_of(engine_)) +
                       "\",\"text\":\"" + jesc(ctx->GetCommitText()) +
                       "\",\"action\":\"commit\"}";
    Write(line);
  } catch (...) {
  }
}

void TypabilityLogger::OnDelete(Context* ctx) {
  try {
    long ts = static_cast<long>(std::time(nullptr));
    auto selected = ctx->GetSelectedCandidate();
    std::string line = "{\"ts\":" + std::to_string(ts) +
                       ",\"platform\":\"win\",\"app\":\"" + jesc(ForegroundApp()) + "\""
                       ",\"title\":\"" + jesc(ForegroundWindowTitle()) + "\""
                       ",\"input\":\"" + jesc(ctx->input()) +
                       "\",\"sel_text\":\"" +
                       jesc(selected ? selected->text() : "") +
                       "\",\"action\":\"delete\"}";
    Write(line);
  } catch (...) {
  }
}

}  // namespace typability
