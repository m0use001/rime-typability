# 拉取 onnxruntime-android AAR 并解出 Android 插件所需的头文件与 .so。
# 产出（被 engine/typability/CMakeLists.txt 的 Android 分支引用，均已 gitignore）：
#   engine/typability/src/ort/*.h                      —— AAR headers/ 下的 C/C++ API 头
#   engine/typability/src/ort/lib/<abi>/libonnxruntime.so
#   engine/typability/src/ort/lib/<abi>/libonnxruntime4j_jni.so
# 用法：powershell -ExecutionPolicy Bypass -File tools\fetch-ort-android.ps1 [-Version 1.32.0]
# 1.32.0 起满足 Android 15+ 的 16KB 页对齐（readelf -l 验 LOAD 对齐 0x4000）。
param(
  [string]$Version = '1.32.0',
  [string]$OutRoot = "$PSScriptRoot\..\engine\typability\src"
)
$ErrorActionPreference = 'Stop'

$ortDir = Join-Path $OutRoot 'ort'
if (Test-Path (Join-Path $ortDir 'onnxruntime_cxx_api.h')) {
  Write-Output "ORT Android headers already present at $ortDir -- nothing to do"
  exit 0
}

$tmp = Join-Path $env:TEMP "ort-android-$Version"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$aar = Join-Path $tmp "onnxruntime-android-$Version.aar"
$url = "https://repo1.maven.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/$Version/onnxruntime-android-$Version.aar"

if (-not (Test-Path $aar)) {
  Write-Output "Downloading $url"
  Invoke-WebRequest -Uri $url -OutFile $aar
}

$extract = Join-Path $tmp 'aar'
if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
Expand-Archive -Path $aar -DestinationPath $extract

# 头文件平铺进 src/ort/（源码里 #include "ort/onnxruntime_cxx_api.h"）
New-Item -ItemType Directory -Force -Path $ortDir | Out-Null
Copy-Item (Join-Path $extract 'headers\*') $ortDir

# 4 个 ABI 的 .so，构建 Trime 全 ABI 需要 4 份都齐
foreach ($abi in @('arm64-v8a', 'armeabi-v7a', 'x86', 'x86_64')) {
  $dst = Join-Path $ortDir "lib\$abi"
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  Copy-Item (Join-Path $extract "jni\$abi\*.so") $dst
}

Get-ChildItem (Join-Path $ortDir 'lib') -Recurse -Filter *.so |
  ForEach-Object { Write-Output ("{0}  {1:N0} bytes" -f $_.FullName.Substring($ortDir.Length + 1), $_.Length) }
Write-Output "Done -> $ortDir"
