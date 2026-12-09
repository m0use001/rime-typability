# TyProbe — Typability 手机端延迟探针

回答一个问题：**现役 int8 三件套（max320/nightly）在手机 CPU 上多快？**
这是 3.0-D 蒸馏档位设计和"手机端是否可行"的判定数据（ROADMAP 3.0-D / LONGTERM-PLAN 阶段 2）。

## 是什么

- `TyDecoder.kt`：`training/infer_cpu.py` DecoderV2 的 Kotlin 复刻（enc → dec_init → dec_step
  KV 缓存增量解码，prefix-LM 掩码），**不含 beam**——探针只测 greedy（与线上 P50 口径一致）。
- `MainActivity.kt`：5 个用例（1/2/3/6 音节 + 长上下文 64 字），每个先冷跑一次再热跑 3 次取均值。
- 单线程推理（与桌面 infer_cpu 一致），先拿基线；XNNPACK/多线程/NPU 留给后续对比。

## 用法

```bash
# 构建（需要 D:/code/ANDROID_SDK + JBR，见 local.properties / build.cmd）
cd mobile-probe && ./gradlew.bat assembleDebug

# 安装到 PLK110（3B16630148200000；别装到手表 1f1157ef）
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n com.uniability.typrobe/.MainActivity
# 屏幕直接显示结果；也可拉文件：
adb pull /sdcard/Android/data/com.uniability.typrobe/files/typrobe_result.txt
```

## 判定标准（预注册，防事后找补）

| 热态 P50（贪心，4 音节级） | 判定 |
|---|---|
| ≤ 15ms | 直接可行，现役模型可上手机 |
| 15~40ms | 可用但需优化（XNNPACK/多线程），或 3.0-D 蒸馏 Flash 档 |
| > 40ms | 手机端必须等 3.0-D 小档位；蒸馏目标 ≤8ms |

红线不变：**打字路径 P50 ≤15ms**。手机 CPU 慢于桌面，该红线在手机端同样神圣。

## 结果

**PLK110（OPPO Find X，Android 17 / arm64-v8a）实测，2026-12-09，单线程 int8：**

| 用例 | 冷 | 热 | enc+init | 输出 |
|---|---|---|---|---|
| 1 音节 `ni` | 2ms | **1ms** | 0ms | 尼 ✓ |
| 2 音节 `beijing` | 3ms | **2ms** | 0ms | 北京 ✓ |
| 4 音节 `juesiding` | 3ms | **3ms** | 0ms | 绝四定（与桌面同模型 greedy 逐位一致 ✓） |
| 6 音节 + 64 字上文 | 6ms | **6ms** | enc 2 / first 1 | — |
| 8 音节 `jisuanjixitongjiagou` | 7ms | **6ms** | enc 1 / first 1 | 计算机系统架构 ✓ |

- 模型加载 421ms（一次性），vocab 8001 字
- **判定：≤15ms，直接可行** —— 现役 int8 三件套在手机 CPU 上热态 1~6ms，最坏（8 音节 + 长上文）6ms，
  远低于延迟红线。**手机端不需等 3.0-D 蒸馏就能跑现役模型**；3.0-D 的价值变成省内存（43MB → 更小）而非救延迟。
- 注意：探针是 greedy（与线上 P50 口径一致）；线上 beam=2，同机预计 2~3x（仍 <20ms）。
- 待验证：XNNPACK/多线程可再降；int4/GGUF 体积收益需 3.0-D 后测。

### 复现要点（给后来者）

- **JVM**：全局 `~/.gradle/gradle.properties` 钉死 `org.gradle.java.home=JBR`（Java 25），
  Kotlin 编译器解析不了 25 的版本串 → 必须命令行 `-Dorg.gradle.java.home=D:/code/JDK21`。
- **onnxruntime-android API**：类是 `OnnxTensor`（非 OrtTensor）；`t.info.type` 是
  `OnnxJavaType`（FLOAT/INT64）；`Result.use{}` 关闭会释放持有张量，跨步复用的 sk/sv 必须拷贝。
- **vocab2.json**：拼音字母走 `letter2id`（1..26），**不是** char2id；解析器别用 Android 正则
  （ICU 对 `\\s` 转义报 Syntax error），手写状态机最稳。
- **16KB 对齐（已解决 2026-12-09）**：onnxruntime-android **1.20.0** 的 .so 未做 16KB 页对齐，
  Android 15+ 会弹兼容性警告。升到 **1.32.0** 后 LOAD 段对齐为 `0x4000`（16384=16KB），
  弹窗消失、实测数据一致（1~6ms 不变）。**发布必须用 ≥1.22 的 ORT**。
  > 注意：设备页大小是 4KB（`getconf PAGE_SIZE`=4096）时 1.20 也能跑，弹窗只是警告；
  > 但 16KB 页设备（Pixel 8+、部分新机）上 1.20 会直接崩，所以对齐是硬要求。

## 隐私

探针只跑固定测试用例，不采任何用户数据。
