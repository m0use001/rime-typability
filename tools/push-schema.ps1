$ErrorActionPreference = 'Stop'
# APK 里的 assets/shared/*.yaml 在 git 中是 mode 120000 符号链接（指向
# ../../../../data/rime/...），Windows 无 symlink 权限时签出成「内容=链接路径的
# 文本文件」，会被 gradle 原样打进 APK，设备上 rime 拿到垃圾 → 编不出 build →
# 键盘只剩 .default。APK 已修正；本脚本把同一份真文件同步到设备的 shared 镜像，
# 避免等 DataManager.sync() 重跑。
$local = 'D:\Uniability\Typability\trime\app\src\main\assets\shared'
$remote = '/sdcard/Android/data/com.osfans.trime.debug/files/shared'
$adb = 'D:\code\ANDROID_SDK\platform-tools\adb.exe'
$dev = '3B16630148200000'

# 注意：此处与 assets/shared 同源；勿改回 app/data/rime（真文件在那里但 APK 用 assets）
$map = @{
  'default.yaml'            = "$local\default.yaml"
  'key_bindings.yaml'       = "$local\key_bindings.yaml"
  'punctuation.yaml'        = "$local\punctuation.yaml"
  'symbols.yaml'            = "$local\symbols.yaml"
  'pinyin_simp.custom.yaml' = "$local\pinyin_simp.custom.yaml"
  'pinyin_simp.dict.yaml'   = "$local\pinyin_simp.dict.yaml"
  'pinyin_simp.schema.yaml' = "$local\pinyin_simp.schema.yaml"
}

foreach ($name in $map.Keys) {
  $src = $map[$name]
  if (-not (Test-Path $src)) { Write-Output "$name : local missing ($src)"; continue }
  & $adb -s $dev shell "rm -f $remote/$name" 2>$null
  $b64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($src))
  $b64 | & $adb -s $dev shell "base64 -d > $remote/$name"
  $size = (& $adb -s $dev shell "stat -c%s $remote/$name" 2>$null) -join ''
  Write-Output "$name : src=$((Get-Item $src).Length) -> dev=$size"
}
