# Atajo para la consola, desde cualquier carpeta.
#
#   .\scripts\inv.ps1 briefing
#   .\scripts\inv.ps1 comprado VTI --participaciones 30 --coste 240
#   .\scripts\inv.ps1 --help
#
# Existe para no teclear «.venv\Scripts\python.exe backend\cli.py» cada vez, y
# sobre todo para que funcione estés donde estés: resuelve las rutas desde la
# ubicación del propio script, no desde el directorio actual. Teclear el
# comando desde backend\ en lugar de desde la raíz fue justo lo que ya hizo
# perder un rato una vez.
#
# SOLO LECTURA: nunca envía órdenes a ningún bróker.

$ErrorActionPreference = 'Stop'

$RepoDir    = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoDir ".venv\Scripts\python.exe"
$Cli        = Join-Path $RepoDir "backend\cli.py"

if (-not (Test-Path $VenvPython)) {
    Write-Host ""
    Write-Host "  No encuentro el entorno virtual." -ForegroundColor Red
    Write-Host "  Ejecuta primero:" -ForegroundColor Yellow
    Write-Host "      powershell -ExecutionPolicy Bypass -File scripts\instalar_windows.ps1" -ForegroundColor Cyan
    Write-Host ""
    exit 1
}

# Sin argumentos no se adivina nada: se muestra la ayuda.
if ($args.Count -eq 0) { $args = @("--help") }

& $VenvPython $Cli @args
exit $LASTEXITCODE
