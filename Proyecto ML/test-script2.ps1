param(
    [Parameter(Mandatory = $true)]
    [string]$WAFile,
    [Parameter(Mandatory = $true)]
    [string]$WEFile,
    [string]$Fecha = (Get-Date -Format "yyyy-MM-dd"),
    [switch]$Live
)

$ScriptDir = Split-Path -Parent $PSCommandPath
$FlujoDir = Join-Path $ScriptDir "flujos" $Fecha
New-Item -ItemType Directory -Path (Join-Path $FlujoDir "captures") -Force -ErrorAction SilentlyContinue | Out-Null
$FlujoWA = Join-Path $FlujoDir "WA.xlsx"
Copy-Item -LiteralPath $WAFile -Destination $FlujoWA -Force
Write-Host "WAFile=$WAFile WEFile=$WEFile Fecha=$Fecha"
Write-Host "Copied to $FlujoWA"
