package com.uniability.typability

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.view.inputmethod.InputMethodManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.uniability.typability.ui.TypabilityKeyboardTheme

/**
 * 设置页：只有一个屏幕。没有方案列表、没有键盘样式、没有候选窗口——
 * 那些是 Trime 壳的历史包袱，自研宿主不需要。
 */
class SettingsActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            TypabilityKeyboardTheme(dark = isNight()) {
                Surface(color = MaterialTheme.colorScheme.background) {
                    SettingsScreen(
                        onEnable = {
                            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
                        },
                        onPick = {
                            runCatching {
                                (getSystemService(Context.INPUT_METHOD_SERVICE)
                                    as InputMethodManager).showInputMethodPicker()
                            }
                        },
                        onSync = { Thread { Rime.sync() }.start() },
                        onRedeploy = {
                            getSharedPreferences("ty", MODE_PRIVATE).edit()
                                .putBoolean("deployed", false).apply()
                            Rime.deploy()
                        },
                    )
                }
            }
        }
    }

    private fun isNight(): Boolean {
        val mode = resources.configuration.uiMode and
            android.content.res.Configuration.UI_MODE_NIGHT_MASK
        return mode == android.content.res.Configuration.UI_MODE_NIGHT_YES
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
private fun SettingsScreen(
    onEnable: () -> Unit,
    onPick: () -> Unit,
    onSync: () -> Unit,
    onRedeploy: () -> Unit,
) {
    var testText by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    Column(
        Modifier
            .fillMaxWidth()
            .systemBarsPadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 24.dp, vertical = 32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Typability", style = MaterialTheme.typography.headlineMedium)
        Text(
            "读上下文的神经拼音输入法",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = testText,
            onValueChange = { testText = it },
            placeholder = { Text("点这里打字测试（beijing → 北京）") },
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(8.dp))
        Button(onClick = onEnable, modifier = Modifier.fillMaxWidth()) { Text("① 启用输入法") }
        Button(onClick = onPick, modifier = Modifier.fillMaxWidth()) { Text("② 选择为默认输入法") }
        Button(onClick = onSync, modifier = Modifier.fillMaxWidth()) { Text("同步用户数据") }
        Button(onClick = onRedeploy, modifier = Modifier.fillMaxWidth()) { Text("重新部署") }
        Spacer(Modifier.height(16.dp))
        Text(
            "Typability · 自研极简宿主",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
    }
}
