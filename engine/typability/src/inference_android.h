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

// 线程安全（rime 工作线程调用）。首次调用懒加载模型。
bool android_decode(const std::string& req, std::string* resp);

}  // namespace typability
