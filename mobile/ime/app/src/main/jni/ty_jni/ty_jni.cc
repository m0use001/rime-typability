// Typability 自研宿主的 JNI 桥：只暴露 IME 需要的 librime C API 子集。
// 对比 Trime 的 librime_jni（protobuf + 1500 行）刻意保持最小；
// 字符串一律 UTF-8 进出，候选/注释用并行数组返回。
#include <jni.h>
#include <string>
#include <vector>

#include <rime_api.h>

// Typability 插件的异步推理入口（inference_android.cc 提供实现）。
// 手机端实测：filter 在 rime 主线程同步推理 → 每按一键 CPU 飙 86%、按键发涩。
// 改为「先给原生候选，模型结果后台算好、下一次菜单构建时生效」。
#include "inference_android.h"

// librime 插件（静态链入；声明见 RIME_REGISTER_MODULE 宏展开）
extern void rime_require_module_lua();
extern void rime_require_module_octagram();
extern void rime_require_module_predict();
extern void rime_require_module_typability();

namespace {

RimeApi* api() { return rime_get_api(); }

RimeSessionId g_session = 0;

RimeSessionId ensure_session() {
  if (!g_session) g_session = api()->create_session();
  return g_session;
}

std::string jstr_to(JNIEnv* env, jstring s) {
  if (!s) return {};
  const char* c = env->GetStringUTFChars(s, nullptr);
  std::string out = c ? c : "";
  if (c) env->ReleaseStringUTFChars(s, c);
  return out;
}

jstring str_to_j(JNIEnv* env, const std::string& s) {
  return env->NewStringUTF(s.c_str());
}

jobjectArray arr_of(JNIEnv* env, const std::vector<std::string>& items) {
  jclass str = env->FindClass("java/lang/String");
  jobjectArray out = env->NewObjectArray((jsize)items.size(), str, nullptr);
  for (size_t i = 0; i < items.size(); ++i)
    env->SetObjectArrayElement(out, (jsize)i, str_to_j(env, items[i]));
  return out;
}

}  // namespace

extern "C" {

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeStartup(JNIEnv* env, jclass,
                                                  jstring sharedDir,
                                                  jstring userDir,
                                                  jstring version,
                                                  jboolean fullCheck) {
  std::string shared = jstr_to(env, sharedDir);
  std::string user = jstr_to(env, userDir);
  std::string ver = jstr_to(env, version);

  // 插件模块必须在 initialize 之前注册（librime 模块机制）
  rime_require_module_lua();
  rime_require_module_octagram();
  rime_require_module_predict();
  rime_require_module_typability();

  RIME_STRUCT(RimeTraits, traits)
  traits.shared_data_dir = shared.data();
  traits.user_data_dir = user.data();
  traits.app_name = const_cast<char*>("typability");
  traits.distribution_name = const_cast<char*>("Typability");
  traits.distribution_code_name = const_cast<char*>("typability");
  traits.distribution_version = ver.data();
  api()->setup(&traits);
  api()->initialize(&traits);
  api()->start_maintenance(fullCheck);
  return JNI_TRUE;
}

JNIEXPORT void JNICALL
Java_com_uniability_typability_Rime_nativeExit(JNIEnv*, jclass) {
  if (g_session) {
    api()->destroy_session(g_session);
    g_session = 0;
  }
  api()->finalize();
}

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeProcessKey(JNIEnv*, jclass,
                                                     jint keycode, jint mask) {
  RimeSessionId s = ensure_session();
  if (!s) return JNI_FALSE;
  return api()->process_key(s, keycode, mask) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jstring JNICALL
Java_com_uniability_typability_Rime_nativeGetCommit(JNIEnv* env, jclass) {
  RimeSessionId s = ensure_session();
  if (!s) return nullptr;
  RIME_STRUCT(RimeCommit, commit)
  if (api()->get_commit(s, &commit)) {
    jstring out = str_to_j(env, commit.text ? commit.text : "");
    api()->free_commit(&commit);
    return out;
  }
  return nullptr;
}

// 返回 [preedit, 候选1..n, 注释1..n]：preedit 第 0 项，
// 候选数 = (len-1)/2，注释与候选一一对应。
JNIEXPORT jobjectArray JNICALL
Java_com_uniability_typability_Rime_nativeGetMenu(JNIEnv* env, jclass) {
  std::vector<std::string> out;
  RimeSessionId s = ensure_session();
  if (!s) return arr_of(env, out);

  const char* in = api()->get_input(s);
  out.emplace_back(in ? in : "");

  RimeContext ctx;
  memset(&ctx, 0, sizeof(ctx));
  ctx.data_size = sizeof(ctx);
  if (api()->get_context(s, &ctx)) {
    int n = ctx.menu.num_candidates;
    for (int i = 0; i < n; ++i)
      out.emplace_back(ctx.menu.candidates[i].text ? ctx.menu.candidates[i].text : "");
    for (int i = 0; i < n; ++i) {
      const char* c = ctx.menu.candidates[i].comment;
      out.emplace_back(c ? c : "");
    }
    api()->free_context(&ctx);
  }
  return arr_of(env, out);
}

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeSelectCandidate(JNIEnv*, jclass,
                                                          jint index,
                                                          jboolean shift) {
  (void)shift;  // librime 1.18 的当前页选择没有 shift 参数
  RimeSessionId s = ensure_session();
  if (!s) return JNI_FALSE;
  return api()->select_candidate_on_current_page(s, (size_t)index)
             ? JNI_TRUE
             : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeChangePage(JNIEnv*, jclass,
                                                     jboolean backward) {
  RimeSessionId s = ensure_session();
  if (!s) return JNI_FALSE;
  return api()->change_page(s, backward) ? JNI_TRUE : JNI_FALSE;
}

// librime 1.18 没有 delete_back API：发 BackSpace keysym（0xFF08）
JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeDeleteBack(JNIEnv*, jclass) {
  RimeSessionId s = ensure_session();
  if (!s) return JNI_FALSE;
  return api()->process_key(s, 0xFF08, 0) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_com_uniability_typability_Rime_nativeClear(JNIEnv*, jclass) {
  RimeSessionId s = ensure_session();
  if (s) api()->clear_composition(s);
}

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeSetOption(JNIEnv* env, jclass,
                                                    jstring option,
                                                    jboolean value) {
  std::string name = jstr_to(env, option);
  // session 0 = 默认（跨会话）；当前会话同步设置
  api()->set_option(0, name.c_str(), value);
  if (g_session) api()->set_option(g_session, name.c_str(), value);
  return JNI_TRUE;
}

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeGetOption(JNIEnv* env, jclass,
                                                    jstring option) {
  RimeSessionId s = ensure_session();
  return api()->get_option(s, jstr_to(env, option).c_str()) ? JNI_TRUE
                                                            : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeSync(JNIEnv*, jclass) {
  return api()->sync_user_data() ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_com_uniability_typability_Rime_nativeDeploy(JNIEnv*, jclass) {
  api()->deploy();
}

// 候选长按删词（从用户词典移除）
JNIEXPORT jboolean JNICALL
Java_com_uniability_typability_Rime_nativeDeleteCandidate(JNIEnv*, jclass,
                                                          jint index) {
  RimeSessionId s = ensure_session();
  if (!s) return JNI_FALSE;
  return api()->delete_candidate_on_current_page(s, (size_t)index)
             ? JNI_TRUE
             : JNI_FALSE;
}

// 显式设置模型目录（FlorisBoard 等不初始化 librime 的宿主用）
JNIEXPORT void JNICALL
Java_com_uniability_typability_Rime_nativeSetModelDir(JNIEnv* env, jclass,
                                                       jstring dir) {
  typability::android_set_model_dir(jstr_to(env, dir));
}

// 异步推理：查已完成结果（命中即返回字符串），未命中返回 null。
JNIEXPORT jstring JNICALL
Java_com_uniability_typability_Rime_nativeDecodeCached(JNIEnv* env, jclass,
                                                        jstring req) {
  std::string key = jstr_to(env, req);
  std::string body;
  if (!typability::android_decode_cached(key, &body)) return nullptr;
  return env->NewStringUTF(body.c_str());
}

// 异步推理：提交后台计算（同 key 去重）。
JNIEXPORT void JNICALL
Java_com_uniability_typability_Rime_nativeDecodeSubmit(JNIEnv* env, jclass,
                                                        jstring req) {
  typability::android_decode_submit(jstr_to(env, req));
}

}  // extern "C"
