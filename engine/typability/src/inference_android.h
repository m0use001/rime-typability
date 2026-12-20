// Typability 进程内推理（Android）：与 http_decode 同协议签名，替换 WinSock HTTP。
// 用法：#ifdef __ANDROID__ 时 http_client.h 转调 android_decode。
//
// 协议（与 server.py 完全一致）：
//   req : "ctx\tinput\tca\tapp\ttitle\n"
//   resp: 每行 "text\t{-rank}\t{evidence}\n"（v1 evidence=0，kNN/场景阶段 2 接）
// 失败（模型缺失/ORT 起不来）返回 false → filter 走原生候选兜底。
#pragma once

#include <string>

namespace typability {

// 覆盖模型目录（FlorisBoard 等不初始化 librime 的宿主必须显式设置；
// 传空串恢复「从 librime user_data_dir 读取」的默认行为）。
void android_set_model_dir(const std::string& dir);

// 线程安全（rime 工作线程调用）。首次调用懒加载模型。
bool android_decode(const std::string& req, std::string* resp);

// 异步通道（手机端必需，避免 rime 主线程同步推理把 CPU 拉满）：
//   android_decode_cached(req, out)：查后台已完成的结果，命中即返回 true
//   android_decode_submit(req)：提交后台计算；同 req 已在排队/计算中则忽略
bool android_decode_cached(const std::string& req, std::string* resp);
void android_decode_submit(const std::string& req);

}  // namespace typability
