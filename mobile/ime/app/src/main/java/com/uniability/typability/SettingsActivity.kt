package com.uniability.typability

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.view.inputmethod.InputMethodManager
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity

/**
 * 只有一个屏幕：两步启用引导 + 维护动作。没有方案列表、没有键盘样式、
 * 没有候选窗口——那些是 Trime 壳的历史包袱，自研宿主不需要。
 */
class SettingsActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val d = resources.displayMetrics.density
        fun dp(v: Int) = (v * d).toInt()

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(24), dp(24), dp(24))
            gravity = Gravity.CENTER_HORIZONTAL
        }

        root.addView(TextView(this).apply {
            text = "Typability"
            textSize = 28f
            setTextColor(0xFF1F2328.toInt())
            gravity = Gravity.CENTER
            setPadding(0, dp(24), 0, dp(4))
        })
        root.addView(TextView(this).apply {
            text = "读上下文的神经拼音输入法"
            textSize = 14f
            setTextColor(0xFF57606A.toInt())
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, dp(28))
        })

        root.addView(Button(this).apply {
            text = "① 启用输入法"
            isAllCaps = false
            setOnClickListener {
                startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
            }
        })
        root.addView(Button(this).apply {
            text = "② 选择为默认输入法"
            isAllCaps = false
            setOnClickListener {
                runCatching {
                    (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager)
                        .showInputMethodPicker()
                }
            }
        })
        // 打字测试框：聚焦它必然绑定默认 IME，方便不依赖第三方 App 的自测
        root.addView(android.widget.EditText(this).apply {
            hint = "点这里打字测试（beijing → 北京）"
            textSize = 16f
            setPadding(dp(12), dp(12), dp(12), dp(12))
            setBackgroundColor(0xFFFFFFFF.toInt())
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(24) }
        })

        root.addView(Button(this).apply {
            text = "同步用户数据"
            isAllCaps = false
            setOnClickListener {
                Thread { Rime.sync() }.start()
            }
        })
        root.addView(Button(this).apply {
            text = "重新部署"
            isAllCaps = false
            setOnClickListener {
                getSharedPreferences("ty", MODE_PRIVATE).edit()
                    .putBoolean("deployed", false).apply()
                Rime.deploy()
            }
        })

        setContentView(root)
    }
}
