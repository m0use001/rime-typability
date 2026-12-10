// 前台 App 名采集（场景信号地基，ROADMAP 2.9 / 3.0-E）。
// logger 用它填 feedback 的 app 字段；filter 用它传给引擎做场景先验。
// 任何失败都返回空串（静默降级，绝不拖慢输入）。
#pragma once

#include <string>

#ifdef __ANDROID__
// Android：前台 App 采集留阶段 2（getRunningAppProcesses 需 JNI 回调）。
// 先 stub 返回空串——filter/logger 静默降级，场景先验暂不生效，不拖慢输入。
namespace typability {
inline std::string ForegroundApp() { return ""; }
inline std::string ForegroundWindowTitle() { return ""; }
}  // namespace typability
#else

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#pragma comment(lib, "user32.lib")

namespace typability {

// 前台窗口宿主进程名（如 "WeChat.exe"）。事件低频且这些是微秒级系统调用，
// 不做缓存。
inline std::string ForegroundApp() {
  std::string result;
  try {
    HWND hwnd = GetForegroundWindow();
    if (!hwnd) return result;
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    if (!pid) return result;
    HANDLE proc = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!proc) return result;
    wchar_t path[MAX_PATH] = {};
    DWORD len = MAX_PATH;
    if (QueryFullProcessImageNameW(proc, 0, path, &len) && len > 0) {
      std::wstring wname(path, len);
      size_t pos = wname.find_last_of(L'\\');
      if (pos != std::wstring::npos) wname = wname.substr(pos + 1);
      result.reserve(wname.size());
      for (wchar_t wc : wname) result += (wc < 128) ? static_cast<char>(wc) : '?';
    }
    CloseHandle(proc);
  } catch (...) {
    result.clear();
  }
  return result;
}

// 前台窗口标题（场景信号升级：app 只能告诉你"在微信"，
// 标题告诉你"微信 - 张三"还是"微信 - 工作群"）。
// 输出 UTF-8、截断到 96 字节（不在 UTF-8 字符中间断）、控制字符后续由 jesc 清洗。
// 任何失败返回空串。隐私：只写本地 feedback，红线覆盖。
inline std::string ForegroundWindowTitle() {
  std::string result;
  try {
    HWND hwnd = GetForegroundWindow();
    if (!hwnd) return result;
    wchar_t buf[512] = {};
    int n = GetWindowTextW(hwnd, buf, 512);
    if (n <= 0) return result;
    int len = WideCharToMultiByte(CP_UTF8, 0, buf, n, nullptr, 0, nullptr, nullptr);
    if (len <= 0) return result;
    result.resize(static_cast<size_t>(len));
    WideCharToMultiByte(CP_UTF8, 0, buf, n, result.data(), len, nullptr, nullptr);
    if (result.size() > 96) {
      result.resize(96);
      // 回退到 UTF-8 字符边界（丢弃尾部的延续字节）
      while (!result.empty() && (result.back() & 0xC0) == 0x80) result.pop_back();
      if (!result.empty() && (result.back() & 0x80)) result.pop_back();
    }
  } catch (...) {
    result.clear();
  }
  return result;
}

}  // namespace typability
#endif  // __ANDROID__
