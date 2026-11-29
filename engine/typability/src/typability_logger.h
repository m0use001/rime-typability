// Typability Logger：纯观察者 Filter。透传候选流（Apply 原样返回），
// 挂 select/commit/delete 三个 notifier，把真实使用事件追加写到本地 jsonl。
// 路径：%APPDATA%\Rime\typability\feedback.jsonl（个人数据，绝不入库——AGENTS 硬规则 1）
// schema 与 training/feedback.py 对齐；聚合侧负责把 select/commit 事件
// 拼成「实选项 vs 首推项」的 rank loss 记录。
#pragma once

#include <rime/common.h>
#include <rime/context.h>
#include <rime/filter.h>
#include <rime/translation.h>

#include <fstream>
#include <string>

namespace typability {

using namespace rime;

class TypabilityLogger : public Filter {
 public:
  explicit TypabilityLogger(const Ticket& ticket);

  an<Translation> Apply(an<Translation> translation,
                        CandidateList* candidates) override {
    return translation;  // 纯观察，不动候选
  }

 private:
  void OnSelect(Context* ctx);
  void OnCommit(Context* ctx);
  void OnDelete(Context* ctx);

  bool EnsureOpen();
  void Write(const std::string& line);

  connection sel_conn_, commit_conn_, del_conn_;
  std::ofstream log_;
};

}  // namespace typability
