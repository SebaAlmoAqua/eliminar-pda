# Instala las dependencias de Eliminar PDA en este equipo.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

function Stop-Install([string] $message) {
    Write-Host ""
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

Write-Host "=== Eliminar PDA: instalacion ===" -ForegroundColor Cyan

# 1. Python 3.10+
$pythonExe = "python"
$pythonArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonExe = "py"
    $pythonArgs = @("-3")
}
$version = & $pythonExe @pythonArgs -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $version) {
    Stop-Install "Falta Python 3.10 o superior. Instalalo desde https://www.python.org/downloads/windows/ marcando 'Add python.exe to PATH'."
}
$version = $version.Trim()
if ([version]$version -lt [version]"3.10") {
    Stop-Install "Python $version es demasiado viejo; se necesita 3.10 o superior."
}
Write-Host "Python $version OK"

# 2. Entorno virtual y dependencias
$venv = Join-Path $root ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creando .venv..."
    & $pythonExe @pythonArgs -m venv $venv
    if ($LASTEXITCODE -ne 0) {
        Stop-Install "No se pudo crear el entorno virtual en $venv"
    }
}
Write-Host "Instalando dependencias de Python..."
& $venvPython -m pip install --quiet --disable-pip-version-check --upgrade pip
& $venvPython -m pip install --quiet --disable-pip-version-check -r (Join-Path $root "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Stop-Install "Fallo pip install. Revisa la conexion y volve a correr el instalador."
}
& $venvPython -c "import tkinter, openpyxl, playwright"
if ($LASTEXITCODE -ne 0) {
    Stop-Install "Falta tkinter. Reinstala Python marcando 'tcl/tk and IDLE'."
}

$appDir = Join-Path $root "Automatizar-sap\eliminacion-sap"
if (-not (Test-Path (Join-Path $appDir "sap_annul_batch.py"))) {
    Stop-Install "El paquete esta incompleto: falta Automatizar-sap\eliminacion-sap\sap_annul_batch.py"
}
& $venvPython -c "import sys; sys.path.insert(0, r'$appDir'); import sap_annul_gui"
if ($LASTEXITCODE -ne 0) {
    Stop-Install "No se pudo importar la GUI; revisa los archivos del paquete."
}
Write-Host "Python y dependencias OK"

# 3. agent-browser y su Chromium
if (-not (Get-Command agent-browser -ErrorAction SilentlyContinue)) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Stop-Install "Falta Node.js (npm). Instalalo desde https://nodejs.org/ (version LTS)."
    }
    Write-Host "Instalando agent-browser 0.41.1..."
    & npm install -g agent-browser@0.41.1
    if ($LASTEXITCODE -ne 0) {
        Stop-Install "Fallo npm install -g agent-browser@0.41.1. Si es por permisos, abri PowerShell como administrador."
    }
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
}
if (-not (Get-Command agent-browser -ErrorAction SilentlyContinue)) {
    Stop-Install "agent-browser no quedo en el PATH. Cerra y abri PowerShell de nuevo, y volve a correr el instalador."
}
Write-Host "agent-browser $(& agent-browser --version 2>$null)"
Write-Host "Descargando/verificando Chromium (puede tardar)..."
& agent-browser install
if ($LASTEXITCODE -ne 0) {
    Stop-Install "agent-browser install fallo. Revisa la conexion o los bloqueos de WDAC/FortiEDR."
}

# 4. Acceso directo en el Escritorio
try {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $shortcutPath = Join-Path $desktop "Eliminar PDA.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = Join-Path $appDir "Eliminar-PDA.bat"
    $shortcut.WorkingDirectory = $root
    $shortcut.Save()
    Write-Host "Acceso directo creado: $shortcutPath"
} catch {
    Write-Host "No se pudo crear el acceso directo (no es bloqueante)." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Listo." -ForegroundColor Green
Write-Host "1. Doble clic en 'Eliminar PDA' (Escritorio) o en Automatizar-sap\eliminacion-sap\Eliminar-PDA.bat"
Write-Host "2. Elegi el workbook WA o WE. 'Solo verificar' viene marcado; desmarcalo para anular."
Write-Host "3. Si SAP pide login, inicia sesion en la ventana que se abre; el flujo sigue solo."
