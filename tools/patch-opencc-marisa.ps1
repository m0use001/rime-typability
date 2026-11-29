# Patch opencc's stale marisa wiring.
#
# librime's build.bat intends to replace opencc's
#   find_library(LIBMARISA NAMES marisa)
# with
#   find_package(marisa)
#   set(LIBMARISA marisa)
# but its check is pinned to a hard-coded line number (212) that no longer
# matches this OpenCC version (now line ~357), so the patch silently no-ops
# and opencc builds without marisa include dirs -> fatal error C1083.
#
# This script applies the same intended fix, line-number independent and
# idempotent. Run before building librime deps.

$ErrorActionPreference = "Stop"

$f = Join-Path $PSScriptRoot "..\thirdparty\librime\deps\opencc\CMakeLists.txt"
if (-not (Test-Path $f)) { throw "not found: $f" }

$lines = Get-Content $f
$hit = $lines | Select-String -Pattern "find_library\(LIBMARISA NAMES marisa\)" | Select-Object -First 1

if (-not $hit) {
    Write-Host "opencc marisa wiring: already patched or upstream changed; nothing to do"
    exit 0
}

$i = $hit.LineNumber - 1
$head = $lines[0..($i - 1)]
$tail = $lines[($i + 1)..($lines.Count - 1)]
$new = $head + @("  find_package(marisa)", "  set(LIBMARISA marisa)") + $tail

Set-Content -Path $f -Value $new -Encoding ASCII
Write-Host ("opencc marisa wiring patched at line " + $hit.LineNumber)
