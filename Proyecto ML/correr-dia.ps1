<#
.SYNOPSIS
    Ejecuta el flujo PDA Void para un día específico con WA/WE personalizados.
.DESCRIPTION
    Crea la carpeta flujos/YYYY-MM-DD/, copia los excels WA y WE,
    y ejecuta el bot en dry-run mode con esos archivos.
.PARAMETER WAFile
    Ruta al archivo WA.xlsx fuente (obligatorio).
.PARAMETER WEFile
    Ruta al archivo WE.xlsx fuente (obligatorio).
.PARAMETER Fecha
    Fecha en formato yyyy-MM-dd. Default: hoy.
.PARAMETER Live
    Si se especifica, ejecuta sin --dry-run (SAP live).
.EXAMPLE
    .\correr-dia.ps1 -WAFile .\WA.xlsx -WEFile .\WE.xlsx
    .\correr-dia.ps1 -WAFile .\WA.xlsx -WEFile .\WE.xlsx -Fecha 2026-07-23
#>

param(
    [Parameter(Mandatory = $true)]
    [string]$WAFile,
    [Parameter(Mandatory = $true)]
    [string]$WEFile,
    [string]$Fecha = (Get-Date -Format "yyyy-MM-dd"),
    [switch]$Live
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $PSCommandPath
$ProjectRoot = Split-Path -Parent $ScriptDir

# PS 5.1: Join-Path acepta solo 2 segmentos — usamos Join-Path anidados
$FlujoDir = Join-Path (Join-Path $ScriptDir "flujos") $Fecha
New-Item -ItemType Directory -Path (Join-Path $FlujoDir "captures") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $FlujoDir "logs") -Force | Out-Null

$FlujoWA = Join-Path $FlujoDir "WA.xlsx"
$FlujoWE = Join-Path $FlujoDir "WE.xlsx"
Copy-Item -LiteralPath $WAFile -Destination $FlujoWA -Force
Copy-Item -LiteralPath $WEFile -Destination $FlujoWE -Force

Write-Host "=== Flujo $Fecha ===" -ForegroundColor Cyan
Write-Host "WA: $FlujoWA"
Write-Host "WE: $FlujoWE"

# Compute relative path manually (GetRelativePath needs .NET Core+)
$relWA = $FlujoWA.Substring($ProjectRoot.Length).TrimStart("\/")
$relWE = $FlujoWE.Substring($ProjectRoot.Length).TrimStart("\/")

$botArgs = @(
    "--wa", $relWA,
    "--we", $relWE
)
if (-not $Live) {
    $botArgs += "--dry-run"
    Write-Host "Modo: DRY RUN (sin SAP)" -ForegroundColor Yellow
} else {
    Write-Host "Modo: LIVE (SAP)" -ForegroundColor Red
}

$botPath = Join-Path $ScriptDir "bot\run_void.py"
$exitCode = 0

try {
    $result = & python $botPath @botArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Host "python exit code: $LASTEXITCODE" -ForegroundColor Red
    }
    $result | ForEach-Object { Write-Host $_ }
    $exitCode = $LASTEXITCODE
} catch {
    Write-Host "ERROR: $_" -ForegroundColor Red
    $exitCode = 1
}

Write-Host ""
if ($exitCode -eq 0) {
    Write-Host "Completado exitosamente" -ForegroundColor Green
} else {
    Write-Host "Fallo (exit code: $exitCode)" -ForegroundColor Red
}

# T14 — refresh del reporte demanda-vs-throughput (reporte-stats) tras una
# corrida exitosa del bot (o warning: exit <= 1). No afecta el exit code final.
if ($exitCode -le 1) {
    $reporteScript = Join-Path $ScriptDir "reporte-stats\reporte_stats.py"
    if (Test-Path $reporteScript) {
        Write-Host "--- actualizando reporte-stats ---" -ForegroundColor Cyan
        & python $reporteScript
    }
}

exit $exitCode
