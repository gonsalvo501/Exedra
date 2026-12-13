param(
    [string]$DistDir = (Join-Path $PSScriptRoot "..\dist")
)

$ErrorActionPreference = "Stop"
$exedra = Join-Path $DistDir "Exedra.exe"
if (-not (Test-Path $exedra)) {
    throw "No se encontró $exedra. Compila primero con PyInstaller."
}

$umbral = Join-Path $DistDir "Umbral.exe"
Copy-Item -Force $exedra $umbral

foreach ($name in @("Exedra.exe", "Umbral.exe")) {
    $file = Join-Path $DistDir $name
    $hash = (Get-FileHash -Path $file -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $name" | Set-Content -Path "$file.sha256" -Encoding Ascii -NoNewline
}

Write-Output "Assets listos en ${DistDir}: Exedra.exe, Exedra.exe.sha256, Umbral.exe, Umbral.exe.sha256"
