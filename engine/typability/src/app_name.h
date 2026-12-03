// 前台 App 名采集（场景信号地基，ROADMAP 2.9 / 3.0-E）。
// logger 用它填 feedback 的 app 字段；filter 用它传给引擎做场景先验。
// 任何失败都返回空串（静默降级，绝不拖慢输入）。
#pragma once

#include <string>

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

}  // namespace typability
