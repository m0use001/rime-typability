# 把 Typability 模型四件套推到自研宿主的 user_data_dir：
#   /data/data/com.uniability.typability.debug/files/rime_user/typability/
# 模型不入库（AGENTS 硬规则 1），此脚本只推不提交。
# 用法：powershell -ExecutionPolicy Bypass -File tools\push-model.ps1
$ErrorActionPreference = 'Stop'
$adb = 'D:\code\ANDROID_SDK\platform-tools\adb.exe'
$dev = '3B16630148200000'
$src = 'D:\Uniability\Typability\training'
$remote = '/sdcard/Android/data/com.uniability.typability.debug/files/rime_user/typability'

$files = @(
  'onnx_enc_max320_nightly_int8.onnx',
  'onnx_dec_init_max320_nightly_int8.onnx',
  'onnx_dec_step_max320_nightly_int8.onnx',
  'vocab2.json'
)

& $adb -s $dev shell "mkdir -p $remote" 2>$null
foreach ($f in $files) {
  $local = Join-Path $src $f
  if (-not (Test-Path $local)) { Write-Output "SKIP (missing) $f"; continue }
  # adb push 在本机 OPPO 上会假成功，沿用已验证的 base64 管线
  $b64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($local))
  $b64 | & $adb -s $dev shell "base64 -d > $remote/$f"
  $size = (& $adb -s $dev shell "stat -c%s $remote/$f" 2>$null) -join ''
  Write-Output "$f : src=$((Get-Item $local).Length) -> dev=$size"
}
