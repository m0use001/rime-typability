$ErrorActionPreference = 'Stop'
$adb = 'D:\code\ANDROID_SDK\platform-tools\adb.exe'
$dev = '3B16630148200000'
$pkg = 'com.uniability.typability.debug'
$src = 'D:\Uniability\Typability\training'
$remote = 'files/rime_user/typability'   # run-as 相对 pkg 的 filesDir

& $adb -s $dev shell "run-as $pkg mkdir -p $remote" 2>$null

$files = @(
  'onnx_enc_max320_nightly_int8.onnx',
  'onnx_dec_init_max320_nightly_int8.onnx',
  'onnx_dec_step_max320_nightly_int8.onnx',
  'vocab2.json'
)
foreach ($f in $files) {
  $local = Join-Path $src $f
  if (-not (Test-Path $local)) { Write-Output "SKIP $f"; continue }
  $b64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($local))
  $b64 | & $adb -s $dev shell "run-as $pkg sh -c 'base64 -d > $remote/$f'"
  $size = (& $adb -s $dev shell "run-as $pkg stat -c%s $remote/$f" 2>$null) -join ''
  Write-Output "$f : src=$((Get-Item $local).Length) -> dev=$size"
}
