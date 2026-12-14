package com.uniability.typability

import android.content.ClipboardManager
import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * 剪贴板历史（本地自建）。
 *
 * Android 只暴露「当前剪贴板」，没有历史 API，而 Gboard 有独立的剪贴板面板页。
 * 这里在本机监听复制事件并落盘一份短历史：
 *   - 只存文本，最多 [MAX_ITEMS] 条、单条最多 [MAX_LEN] 字；
 *   - 只落在应用私有 SharedPreferences，**不上传、不入库**（隐私硬规则）。
 */
object ClipboardHistory {

    private const val MAX_ITEMS = 30
    private const val MAX_LEN = 200
    private const val PREFS = "clipboard_history"

    data class Item(val text: String, val time: Long)

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** 读取历史（新→旧）。 */
    fun load(ctx: Context): List<Item> {
        val raw = prefs(ctx).getString("items", "") ?: return emptyList()
        val arr = runCatching { JSONArray(raw) }.getOrNull() ?: return emptyList()
        val out = ArrayList<Item>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val t = o.optString("text")
            if (t.isNotEmpty()) out.add(Item(t, o.optLong("time")))
        }
        return out
    }

    /** 记录一条（去重：新内容插到最前，相同文本只更新时间）。 */
    fun record(ctx: Context, text: String) {
        val clean = text.trim().take(MAX_LEN)
        if (clean.isEmpty()) return
        val items = load(ctx).toMutableList()
        items.removeAll { it.text == clean }
        items.add(0, Item(clean, System.currentTimeMillis()))
        while (items.size > MAX_ITEMS) items.removeAt(items.size - 1)
        save(ctx, items)
    }

    fun clear(ctx: Context) {
        prefs(ctx).edit().remove("items").apply()
    }

    private fun save(ctx: Context, items: List<Item>) {
        val arr = JSONArray()
        items.forEach {
            arr.put(JSONObject().put("text", it.text).put("time", it.time))
        }
        prefs(ctx).edit().putString("items", arr.toString()).apply()
    }

    /**
     * 监听系统复制事件。
     * 返回的 listener 需要在服务销毁时移除。
     */
    fun listen(ctx: Context, onChanged: () -> Unit): ClipboardManager.OnPrimaryClipChangedListener {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val listener = ClipboardManager.OnPrimaryClipChangedListener {
            val text = cm.primaryClip?.takeIf { it.itemCount > 0 }
                ?.getItemAt(0)?.coerceToText(ctx)?.toString()
            if (!text.isNullOrBlank()) record(ctx, text)
            onChanged()
        }
        cm.addPrimaryClipChangedListener(listener)
        return listener
    }
}
