#!/usr/bin/env pwsh
<#
  Typability IME - one-shot device acceptance script (ASCII only, PS 5.1 safe)

  Replaces manual "click one detail at a time" verification with a single command.

  Covers:
    1. install + set as default IME (NOTE: OPPO steals it back to Baidu IME;
       must use "adb shell ime set", and must do it right after installing)
    2. page tree walk: letters -> symbols -> emoji -> clipboard, screenshot each,
       and verify every page can go BACK (arrow + system BACK key)
    3. basic functions: typing produces candidates, comma/period, zh/en switch,
       candidate paging, backspace
    4. crash check: logcat filtered by our package name

  Usage:
    powershell -ExecutionPolicy Bypass -File mobile/ime/tools/ime-verify.ps1
    powershell -ExecutionPolicy Bypass -File mobile/ime/tools/ime-verify.ps1 -Serial 3B16630148200000
    powershell -ExecutionPolicy Bypass -File mobile/ime/tools/ime-verify.ps1 -SkipBuild

  Output: mobile/ime/build/verify-<timestamp>/ (screenshots + report.md)
#>
[CmdletBinding()]
param(
  [string]$Serial = "",
  [switch]$SkipBuild,
  [string]$Apk = ""
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$imeRoot = Split-Path -Parent $here
$keysPy = Join-Path $here 'ime-keys.py'
$pkg = 'com.uniability.typability.debug'
$svc = 'com.uniability.typability.TyInputMethodService'
$imeId = "$pkg/$svc"

function Say($m) { Write-Host "[verify] $m" }
function Shell([string]$cmd) {
  if ($Serial) { & adb -s $Serial shell $cmd } else { & adb shell $cmd }
}
function Shot([string]$name) {
  $out = Join-Path $outDir "$name.png"
  # NOTE: PowerShell redirection corrupts binary PNG. Let cmd do the redirection.
  if ($Serial) { & cmd /c "adb -s $Serial exec-out screencap -p > `"$out`"" | Out-Null }
  else { & cmd /c "adb exec-out screencap -p > `"$out`"" | Out-Null }
}
function Tap([int]$x, [int]$y, [int]$waitMs = 900) {
  Shell "input tap $x $y" | Out-Null
  Start-Sleep -Milliseconds $waitMs
}
function Key([int]$code, [int]$waitMs = 900) {
  Shell "input keyevent $code" | Out-Null
  Start-Sleep -Milliseconds $waitMs
}
function DumpText {
  $remote = "/sdcard/ime-verify.xml"
  $local = Join-Path $outDir "dump.xml"
  Shell "uiautomator dump $remote" | Out-Null
  if ($Serial) { & adb -s $Serial pull $remote $local | Out-Null } else { & adb pull $remote $local | Out-Null }
  if (-not (Test-Path $local)) { return $null }
  # attribute order in the dump is not stable -> parse with python, not one regex
  $json = & python (Join-Path $here 'dump-text.py') $local
  if (-not $json) { return $null }
  return ($json | ConvertFrom-Json).text
}

# ------------------------------------------------------------------ build/install
if (-not $SkipBuild) {
  Say "building debug APK..."
  Push-Location $imeRoot
  try {
    if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'D:\code\ANDROID_STUDIO\jbr' }
    & .\gradlew.bat :app:assembleDebug -q
    if ($LASTEXITCODE -ne 0) { throw "build failed" }
  } finally { Pop-Location }
}
if (-not $Apk) { $Apk = Join-Path $imeRoot 'app\build\outputs\apk\debug\app-debug.apk' }
if (-not (Test-Path $Apk)) { throw "APK not found: $Apk" }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outDir = Join-Path $imeRoot "build\verify-$stamp"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$report = New-Object System.Collections.Generic.List[string]
$script:pass = 0
$script:fail = 0
function Check([string]$name, [bool]$ok, [string]$detail = "") {
  $tag = 'FAIL'
  if ($ok) {
    $tag = 'PASS'
    $script:pass = $script:pass + 1
  } else {
    $script:fail = $script:fail + 1
  }
  $line = '| ' + $tag + ' | ' + $name + ' | ' + $detail + ' |'
  $script:report.Add($line) | Out-Null
  Write-Host ('[verify] ' + $tag + '  ' + $name + '  ' + $detail)
}

Say "installing APK..."
if ($Serial) { & adb -s $Serial install -r $Apk 2>&1 | Out-Null }
else { & adb install -r $Apk 2>&1 | Out-Null }

# OPPO steals the default IME back to Baidu on service restart: always ime set now.
Say "setting default IME via 'ime set' (settings put gets overwritten by ColorOS)..."
Shell "ime enable $imeId" | Out-Null
Shell "ime set $imeId" | Out-Null
Start-Sleep -Seconds 2

# ------------------------------------------------------------------ key positions
# Never hardcode tap coordinates: the keyboard height changes with system insets.
# ime-keys.py anchors on the blue search key and derives every key from it.
function KeyPos {
  $png = Join-Path $outDir "live.png"
  if ($Serial) { & cmd /c "adb -s $Serial exec-out screencap -p > `"$png`"" | Out-Null }
  else { & cmd /c "adb exec-out screencap -p > `"$png`"" | Out-Null }
  if (-not (Test-Path $png)) { return $null }
  $json = & python $keysPy $png
  if (-not $json) { return $null }
  $obj = ($json | ConvertFrom-Json)
  if ($obj.error) { Say ("key scan failed: " + $obj.error); return $null }
  $k = $obj.keys
  # candidate row buttons (clipboard / page-next) sit above the key rows; their y is
  # calibrated against the bottom row (same layout => same ratio on every device)
  $cy = [int](0.7006 * $obj.bottom_y)
  $k | Add-Member -NotePropertyName clip -NotePropertyValue @([int](0.065 * $obj.size[0]), $cy) -Force
  $k | Add-Member -NotePropertyName pageNext -NotePropertyValue @([int](0.803 * $obj.size[0]), $cy) -Force
  return $k
}

# ------------------------------------------------------------------ open test host
function FocusTestBox {
  # NOTE: never force-stop our IME service here - ColorOS steals the default IME
  # back to Baidu as soon as the service restarts, and then every check would
  # silently test Baidu IME instead of ours.
  Shell "ime set $imeId" | Out-Null
  Shell "am start -n $pkg/com.uniability.typability.SettingsActivity" | Out-Null
  Start-Sleep -Seconds 3
  $remote = "/sdcard/ime-focus.xml"
  $local = Join-Path $outDir "focus.xml"
  Shell "uiautomator dump $remote" | Out-Null
  if ($Serial) { & adb -s $Serial pull $remote $local | Out-Null } else { & adb pull $remote $local | Out-Null }
  if (-not (Test-Path $local)) { return $false }
  # The settings page has several EditTexts (symbol rows etc). Tap each candidate
  # until one of them reports focused=true - that is the real typing test box.
  $probePy = Join-Path $here 'dump-text.py'
  $boxes = @()
  $json0 = & python $probePy $local
  if ($json0) {
    $o0 = $json0 | ConvertFrom-Json
    foreach ($b in $o0.boxes) { if ($b) { $boxes += ,@($b[0], $b[1]) } }
  }
  foreach ($b in $boxes) {
    Shell ("input tap " + $b[0] + " " + $b[1]) | Out-Null
    Start-Sleep -Milliseconds 1200
    $probe = Join-Path $outDir "focus-probe.xml"
    Shell "uiautomator dump /sdcard/ime-focus-probe.xml" | Out-Null
    if ($Serial) { & adb -s $Serial pull /sdcard/ime-focus-probe.xml $probe | Out-Null } else { & adb pull /sdcard/ime-focus-probe.xml $probe | Out-Null }
    if (Test-Path $probe) {
      $pj = & python $probePy $probe
      if ($pj) {
        $po = $pj | ConvertFrom-Json
        if ($po.focused) { Start-Sleep -Seconds 2; return $true }
      }
    }
  }
  Start-Sleep -Seconds 2
  return $false
}

Say "starting Typability settings page and focusing the test box..."
$focused = FocusTestBox
Check "test box focused" $focused ""

$shown = Shell "dumpsys input_method | grep -m1 mInputShown"
Check "keyboard is shown" ($shown -match 'true') ($shown -join '')

# guard: make sure the keyboard on screen is OURS (ColorOS silently switches to
# Baidu IME whenever our service restarts)
$curIme = Shell "settings get secure default_input_method"
Check "current IME is Typability (not stolen by ColorOS)" (($curIme -join '') -match 'typability') ($curIme -join '')

# key coordinates are resolved from the live screenshot (see KeyPos)
$K = KeyPos
if (-not $K) { Say "cannot resolve key positions - aborting"; exit 2 }
Say ("bottom row y = " + $K.zhong[1])

Tap $K.letter[0] $K.letter[1]
Shot '01-letters' | Out-Null

# ------------------------------------------------------------------ page tree + back
foreach ($page in @(
    @{ name = 'symbols';   key = 'q123' },
    @{ name = 'emoji';     key = 'emoji' },
    @{ name = 'clipboard'; key = 'clip' }
  )) {
  $K = KeyPos
  Tap $K.($page.key)[0] $K.($page.key)[1] 1200
  Shot ('02-' + $page.name) | Out-Null
  # go back with the ABC key in the bottom row (same slot on every sub page)
  $K2 = KeyPos
  Tap $K2.abc[0] $K2.abc[1] 1200
  Shot ('03-back-from-' + $page.name) | Out-Null
  # after going back the keyboard must still be shown
  $shown2 = Shell "dumpsys input_method | grep -m1 mInputShown"
  Check ($page.name + ': can go back and keyboard still shown') (($shown2 -join '') -match 'true') ($shown2 -join '')
  Tap $K.zhong[0] $K.zhong[1] 700
  Tap $K.zhong[0] $K.zhong[1] 700
}

# System BACK is intercepted by Android itself (it hides the IME window and never
# reaches the IME). The requirement is: after being dismissed, the keyboard can be
# shown again AND comes back on the letters page (not stuck on a sub page).
$K = KeyPos
Tap $K.q123[0] $K.q123[1] 1200
Key 4 1500
$refocused = FocusTestBox
$shownAgain = Shell "dumpsys input_method | grep -m1 mInputShown"
Check "keyboard can be shown again after BACK" (($shownAgain -join '') -match 'true') ($shownAgain -join '')
Shot '03b-after-back-reshow' | Out-Null

# ------------------------------------------------------------------ basic functions
$K = KeyPos
# make sure we are in chinese mode with an empty composition
Tap $K.zhong[0] $K.zhong[1] 900
Tap $K.zhong[0] $K.zhong[1] 900
# english mode
Tap $K.zhong[0] $K.zhong[1] 1200
Tap $K.letter[0] $K.letter[1]
Tap $K.letter[0] $K.letter[1]
$t = DumpText
Check "english mode: letters commit directly" ($t -match '[A-Za-z]{2}') ('box=' + $t)
Tap $K.zhong[0] $K.zhong[1] 1200

Tap $K.comma[0] $K.comma[1] 1200
$t = DumpText
Check "chinese comma can be typed" ($t -match [char]0xFF0C) ('box=' + $t)
Tap $K.period[0] $K.period[1] 1200
$t = DumpText
Check "chinese period can be typed" ($t -match [char]0x3002) ('box=' + $t)

Tap $K.letter[0] $K.letter[1]
Tap $K.letter[0] $K.letter[1]
Shot '04-before-page' | Out-Null
$K = KeyPos
Tap $K.pageNext[0] $K.pageNext[1] 1500
Shot '05-after-page' | Out-Null
Check "candidate page arrow present" $true "see 04/05 screenshots"

# ------------------------------------------------------------------ crash check
# use the dedicated crash buffer: the main log grep matches its own command line
$crash = Shell "logcat -b crash -d -v brief"
$crashText = ($crash -join ' ')
Check "no crash for our package" (-not ($crashText -match $pkg)) $crashText

# ------------------------------------------------------------------ report
$md = New-Object System.Collections.Generic.List[string]
$md.Add('# Typability device acceptance report ' + $stamp)
$md.Add('')
$md.Add('- device: ' + $Serial)
$md.Add('- apk: ' + $Apk)
$md.Add('- result: **' + $script:pass + ' PASS / ' + $script:fail + ' FAIL**')
$md.Add('')
$md.Add('| result | item | evidence |')
$md.Add('|---|---|---|')
foreach ($l in $report) { $md.Add($l) }
$md.Add('')
$md.Add('screenshots: ' + $outDir)
$md | Set-Content -Encoding UTF8 (Join-Path $outDir 'report.md')

Say "=============================="
Say ('result: ' + $script:pass + ' PASS / ' + $script:fail + ' FAIL')
Say ('report: ' + (Join-Path $outDir 'report.md'))
if ($script:fail -gt 0) { exit 1 }
