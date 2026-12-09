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

### 1. greedy（单候选）

| 用例 | 冷 | 热 | enc+init | 输出 |
|---|---|---|---|---|
| 1 音节 `ni` | 2ms | **1~2ms** | 0ms | 尼 ✓ |
| 2 音节 `beijing` | 3ms | **2ms** | 0ms | 北京 ✓ |
| 4 音节 `juesiding` | 3ms | **3ms** | 0ms | 绝四定（与桌面同模型 greedy 逐位一致 ✓） |
| 6 音节 + 64 字上文 | 7ms | **6ms** | enc 2 / first 1 | — |
| 8 音节 `jisuanjixitongjiagou` | 7ms | **6~7ms** | enc 1 / first 1 | 计算机系统架构 ✓ |

模型加载 ~420ms（一次性），vocab 8001 字。

### 2. 执行提供方（EP）对比 —— 结论：CPU 单线程最优

| EP | 1音节 | 2音节 | 4音节 | 6音节+上文 | 8音节 |
|---|---|---|---|---|---|
| **CPU 1线程** | 2ms | 2ms | 3ms | **6ms** | **7ms** |
| CPU 4线程 | 1ms | 2ms | 3ms | 12ms ⚠️ | 7ms |
| NNAPI（系统 NPU） | 11ms | 17ms | 24ms | 32ms | 44ms ⚠️ |

- **NNAPI 慢 3~7 倍**：小模型 + KV 增量解码吃不到 NPU 红利，初始化开销还更大 → 不用
- 4 线程在长上下文反而更慢（线程调度 > 收益）→ 保持单线程
- 关 XNNPACK 无差别（40~55ms vs 30~59ms，噪声内）

### 3. beam=2（线上口径）—— 曾报"超红线"，实为移植 bug

首轮测得手机 beam2 17~51ms（桌面同模型同算法 1.4~9.1ms，4~6x），
一度判定"手机端必须等 3.0-D 蒸馏"。**该结论错误**，根因是 Kotlin 移植引入了
Python 侧没有的性能 bug（见下方"踩坑"第 8 条），修复后需重测。

### 4. Flash 档（11.5M 参数，max320 是 22.4M）

- 量化无损：Flash int8 top-1 **50.3%** vs Flash fp32 **49.7%**（差异在噪声内）
- 体积：Flash int8 **23.5MB** vs max320 int8 43MB
- 质量落后 max320_nightly 6pt（50.3% vs 56.3%），但混了"Flash 未做 nightly 微调"的因素
- **延迟与 max320 几乎相同** → 瓶颈不在模型计算量（这条结论仍然成立）

## 踩坑清单（复用价值最高的部分）

1. **JVM**：全局 `~/.gradle/gradle.properties` 钉死 `org.gradle.java.home=JBR`（Java 25），
   Kotlin 编译器解析不了 25 的版本串 → 必须命令行 `-Dorg.gradle.java.home=D:/code/JDK21`。
   项目级 `gradle.properties` **覆盖不了全局**。
2. **onnxruntime-android API**：类是 `OnnxTensor`（非 OrtTensor）；`t.info.type` 是
   `OnnxJavaType`（FLOAT/INT64）；`Result.use{}` 关闭会释放持有张量，跨步复用的 sk/sv 必须拷贝。
3. **vocab2.json**：拼音字母走 `letter2id`（1..26），**不是** char2id；解析器别用 Android 正则
   （ICU 对 `\\s` 转义报 Syntax error），手写状态机最稳。
4. **16KB 对齐**：ORT ≥1.22 才做 16KB 页对齐（1.20 的 LOAD 是 4KB）。用 `readelf -l` 验
   `0x4000`。设备页大小 4KB 时旧版只是弹窗，16KB 页设备会崩——**发布必须 ≥1.22**。
5. **探针手机 = PLK110 `3B16630148200000`**（不是手表 `1f1157ef`）。
6. **logcat 会被别的 app 刷掉**：用 `adb logcat -d -s TyProbe:I` 按 tag 过滤，别用全量 grep。
7. **ORT profiling 在这台设备上会卡住**，别在交互式探针里用。
8. **⚠️ top-k 必须用 O(V log k) 选择算法**：`indices.sortedByDescending { lp[it] }` 是
   O(V log V) **且装箱 8001 个 Integer**，每步每 beam 各一次 → 手机上多出 30ms/次调用。
   Python 侧对应 `np.argpartition`（O(V) 选择，不排序）。**这是"手机 beam2 超红线"
   误判的真正根因**——不是 ORT、不是量化、不是 XNNPACK、不是模型大小。
   修法：`PriorityQueue` 小顶堆（见 `topK()`）。


## 隐私

探针只跑固定测试用例，不采任何用户数据。
