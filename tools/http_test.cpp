// Typability HTTP 客户端回归测试：直接调用生产代码（http_client.h）。
// 用途：①验证连接/超时逻辑 ②filter 报"引擎不可达"时第一时间定位。
// 编译运行：cmd //c tools\build_test.cmd
#include "../engine/typability/src/http_client.h"

#include <cstdio>
#include <string>

int main() {
  std::string out;
  std::string req = "\tbeijingdaxue\n";

  int t0 = GetTickCount();
  bool ok = typability::http_decode("127.0.0.1", 8137, req, 120, &out);
  int dt = (int)(GetTickCount() - t0);
  printf("ok=%d  %dms  len=%zu\n", (int)ok, dt, out.size());
  if (ok) {
    printf("BODY=[%s]\n", out.substr(0, 200).c_str());
  }

  // 引擎不在时必须快速失败（不能拖打字）
  printf("--- unreachable case (port 8199) ---\n");
  t0 = GetTickCount();
  ok = typability::http_decode("127.0.0.1", 8199, req, 120, &out);
  dt = (int)(GetTickCount() - t0);
  printf("ok=%d  %dms (期望 ok=0 且 <50ms)\n", (int)ok, dt);
  return 0;
}
