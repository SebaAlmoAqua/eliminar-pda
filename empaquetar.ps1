# Arma dist\Eliminar-PDA\ y dist\Eliminar-PDA.zip con lo que se lleva a otro equipo.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$dist = Join-Path $root "dist"
$stage = Join-Path $dist "Eliminar-PDA"
$app = Join-Path $stage "Automatizar-sap\eliminacion-sap"

if (Test-Path $dist) {
    Remove-Item $dist -Recurse -Force
}
New-Item -ItemType Directory -Force $app | Out-Null

foreach ($file in @("instalar.ps1", "requirements.txt", "LEEME.md")) {
    Copy-Item (Join-Path $root $file) $stage
}
foreach ($file in @("sap_annul_batch.py", "sap_annul_gui.py", "Eliminar-PDA.bat")) {
    Copy-Item (Join-Path $root "Automatizar-sap\eliminacion-sap\$file") $app
}

Compress-Archive -Path $stage -DestinationPath (Join-Path $dist "Eliminar-PDA.zip") -Force
Write-Host "Listo:"
Get-ChildItem $stage -Recurse -File | ForEach-Object { Write-Host "  " $_.FullName.Substring($stage.Length + 1) }
Write-Host "Zip: $(Join-Path $dist 'Eliminar-PDA.zip')"
