// Typability HTTP 客户端：裸 socket POST 到本地引擎侧车，无外部依赖。
// 超时/失败即返回 false（适配层回落到 Rime 原生候选）。
//
// 关键（2026-11-15 修）：connect() 必须自己设超时——SO_SNDTIMEO 对 connect 无效，
// 端口无人监听时系统会重试 SYN，Windows 上能挂到秒级，直接表现为"打字延迟巨高"。
// 这里用非阻塞 connect + select 限死连接耗时。
#pragma once

#include <string>

#ifdef __ANDROID__
// Android：无 sidecar，进程内 ORT 直推（inference_android.cc）。
// 签名与 HTTP 版一致：失败返回 false → filter 走原生候选兜底。
//
// 异步通道（手机端必需）：真机实测 filter 在 rime 主线程同步推理 → 每按一键
// CPU 飙到 86%、按键发涩。改成：
//   http_decode_cached(req, out)：查后台已完成的结果，命中即用（微秒级）
//   http_decode_submit(req)：提交后台计算（可重入，同 key 去重）
// librime 的候选菜单惰性重建，后台算完后下一次 Apply 自然带上神经结果。
#include "inference_android.h"
namespace typability {
inline bool http_decode(const std::string& host, int port,
                        const std::string& body, int timeout_ms,
                        std::string* out) {
  (void)host; (void)port; (void)timeout_ms;
  return android_decode(body, out);
}
inline bool http_decode_cached(const std::string& req, std::string* out) {
  return android_decode_cached(req, out);
}
inline void http_decode_submit(const std::string& req) {
  android_decode_submit(req);
}
}  // namespace typability
#else
#include <winsock2.h>
#include <ws2tcpip.h>

#pragma comment(lib, "ws2_32.lib")

namespace typability {

inline bool http_decode(const std::string& host, int port,
                        const std::string& body, int timeout_ms,
                        std::string* out) {
  static bool wsa_init = false;
  if (!wsa_init) {
    WSADATA d;
    if (WSAStartup(MAKEWORD(2, 2), &d) != 0) return false;
    wsa_init = true;
  }
  out->clear();

  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET) return false;

  DWORD to = (DWORD)timeout_ms;
  setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char*)&to, sizeof(to));
  setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, (const char*)&to, sizeof(to));

  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons((u_short)port);
  inet_pton(AF_INET, host.c_str(), &addr.sin_addr);

  // 连接：非阻塞 connect + getpeername 轮询（有界）。
  // 不用 select 判就绪——实测本机 Windows 上 select 对"非阻塞 connect"不报可写
  // （select 一直超时，但连接其实早通了），会把 [T] 全部误判成"引擎不可达"。
  // getpeername 在已连接时返回 0、未连接时返回 SOCKET_ERROR/WSAENOTCONN，靠它判断。
  u_long nonblock = 1;
  ioctlsocket(s, FIONBIO, &nonblock);
  int rc = connect(s, (sockaddr*)&addr, sizeof(addr));
  if (rc == SOCKET_ERROR) {
    int err = WSAGetLastError();
    if (err != WSAEWOULDBLOCK && err != WSAEINPROGRESS) {
      closesocket(s);
      return false;  // 立即被拒（如引擎没起）→ 毫秒级返回，不拖打字
    }
    int waited = 0;
    bool connected = false;
    while (waited < timeout_ms) {
      sockaddr_in peer{};
      int plen = sizeof(peer);
      if (getpeername(s, (sockaddr*)&peer, &plen) == 0) {
        connected = true;
        break;
      }
      if (WSAGetLastError() != WSAENOTCONN && WSAGetLastError() != WSAEINVAL) {
        break;  // 真实错误
      }
      Sleep(1);
      ++waited;
    }
    if (!connected) {
      closesocket(s);
      return false;
    }
  }
  nonblock = 0;
  ioctlsocket(s, FIONBIO, &nonblock);

  std::string req =
      "POST /decode HTTP/1.1\r\n"
      "Host: " + host + "\r\n"
      "Content-Length: " + std::to_string(body.size()) + "\r\n"
      "Connection: close\r\n\r\n" + body;

  if (send(s, req.data(), (int)req.size(), 0) == SOCKET_ERROR) {
    closesocket(s);
    return false;
  }

  std::string resp;
  char buf[4096];
  int n;
  while ((n = recv(s, buf, sizeof(buf), 0)) > 0) {
    resp.append(buf, n);
    if (resp.size() > 1 << 16) break;  // 防失控
  }
  closesocket(s);

  auto p = resp.find("\r\n\r\n");
  if (p == std::string::npos) return false;
  // 只接受 HTTP 200；错误响应体（如 "empty syllables"）绝不当作候选
  if (resp.compare(0, 8, "HTTP/1.1") != 0 ||
      resp.find(" 200 ") == std::string::npos ||
      resp.find(" 200 ") > p) {
    return false;
  }
  *out = resp.substr(p + 4);
  return true;
}

}  // namespace typability
#endif  // __ANDROID__
