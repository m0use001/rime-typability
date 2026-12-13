package com.uniability.typability

import android.content.Context
import android.content.SharedPreferences
import java.io.File

/**
 * 首次运行把 APK 内的 rime 配置释放到内部存储：
 *   files/rime      = shared_data_dir（方案/词典/语法，随 APK 更新）
 *   files/rime_user = user_data_dir（用户词典、build/、typability 模型与日志）
 * 模型 .onnx 不打包（体积 + 隐私规则），由 tools/push-model.ps1 推到 rime_user/typability/。
 */
class TyApplication : android.app.Application() {

    override fun onCreate() {
        super.onCreate()
        userDir(this)   // 确保 user_data_dir 存在（模型、build/ 都在这里）
        ensureRimeData(this)
    }

    companion object {

    fun sharedDir(ctx: Context) = File(ctx.filesDir, "rime").apply { mkdirs() }
    fun userDir(ctx: Context) = File(ctx.filesDir, "rime_user").apply { mkdirs() }

    private fun prefs(ctx: Context): SharedPreferences =
        ctx.getSharedPreferences("ty", Context.MODE_PRIVATE)

    fun deployedOnce(ctx: Context) = prefs(ctx).getBoolean("deployed", false)
    fun markDeployed(ctx: Context) = prefs(ctx).edit().putBoolean("deployed", true).apply()

    fun ensureRimeData(ctx: Context) {
        val stamp = "2" // 配置版本；bump 后重拷（2=加 default.custom.yaml 声明 pinyin_simp）
        if (prefs(ctx).getString("asset_stamp", "") == stamp) return
        copyAssets(ctx, "rime", sharedDir(ctx))
        prefs(ctx).edit().putString("asset_stamp", stamp).apply()
    }

    private fun copyAssets(ctx: Context, path: String, dest: File) {
        val am = ctx.assets
        for (name in am.list(path) ?: return) {
            val sub = "$path/$name"
            val kids = am.list(sub)
            if (kids != null && kids.isNotEmpty()) {
                copyAssets(ctx, sub, File(dest, name).apply { mkdirs() })
            } else {
                am.open(sub).use { input ->
                    File(dest, name).outputStream().use { input.copyTo(it) }
                }
            }
        }
    }
    }
}
