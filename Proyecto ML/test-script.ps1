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
Write-Host "ScriptDir = $ScriptDir"
