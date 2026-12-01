# Instalacion en Windows (PowerShell). Ejecutar UNA SOLA VEZ.
#
# Uso:
#   1. Abre PowerShell en la carpeta del repositorio.
#   2. Ejecuta:
#        powershell -ExecutionPolicy Bypass -File scripts\instalar_windows.ps1
#
#   (El "-ExecutionPolicy Bypass" hace falta porque Windows bloquea por defecto
#    los scripts descargados. No cambia nada permanente en tu sistema: solo
#    aplica a esta ejecucion.)
#
# Que hace: comprueba Python y Node, crea el entorno virtual, instala las
# dependencias, guarda tu email de contacto y comprueba que las fuentes de datos
# te responden de verdad.
#
# Esta herramienta es de SOLO LECTURA: no envia ordenes a ningun broker.

$ErrorActionPreference = 'Stop'

$RepoDir = Split-Path -Parent $PSScriptRoot
Set-Location $RepoDir

function Titulo($texto) {
    Write-Host ""
    Write-Host ("=" * 70) -ForegroundColor DarkGray
    Write-Host $texto -ForegroundColor Cyan
    Write-Host ("=" * 70) -ForegroundColor DarkGray
}

function Bien($texto)  { Write-Host "  OK    $texto" -ForegroundColor Green }
function Aviso($texto) { Write-Host "  AVISO $texto" -ForegroundColor Yellow }
function Mal($texto)   { Write-Host "  FALLO $texto" -ForegroundColor Red }


# --- 1. Python -------------------------------------------------------------
Titulo "Paso 1 de 5 - Comprobando Python"

$PythonCmd = $null
foreach ($candidato in @('py', 'python', 'python3')) {
    $encontrado = Get-Command $candidato -ErrorAction SilentlyContinue
    if ($encontrado) {
        try {
            $version = & $candidato --version 2>&1
            if ($version -match '(\d+)\.(\d+)') {
                $mayor = [int]$Matches[1]
                $menor = [int]$Matches[2]
                if ($mayor -ge 3 -and $menor -ge 9) {
                    $PythonCmd = $candidato
                    Bien "$candidato -> $version"
                    break
                }
                Aviso "$candidato es $version (hace falta 3.9 o superior)"
            }
        } catch {
            # Ese candidato no responde; se prueba el siguiente.
        }
    }
}

if (-not $PythonCmd) {
    Mal "No se encontro Python 3.9 o superior."
    Write-Host ""
    Write-Host "  Instalalo desde https://www.python.org/downloads/"
    Write-Host "  IMPORTANTE: marca la casilla 'Add Python to PATH' durante la instalacion."
    Write-Host "  Luego CIERRA y vuelve a abrir PowerShell, y repite este script."
    exit 1
}


# --- 2. Node ---------------------------------------------------------------
Titulo "Paso 2 de 5 - Comprobando Node.js"

$NodeOk = $false
if (Get-Command node -ErrorAction SilentlyContinue) {
    $nodeVersion = node --version
    if ($nodeVersion -match 'v(\d+)') {
        if ([int]$Matches[1] -ge 18) {
            Bien "node -> $nodeVersion"
            $NodeOk = $true
        } else {
            Aviso "node es $nodeVersion (hace falta v18 o superior)"
        }
    }
}

if (-not $NodeOk) {
    Aviso "No se encontro Node.js 18 o superior."
    Write-Host "  Node solo hace falta para la INTERFAZ WEB. Todo lo demas funciona"
    Write-Host "  igual desde la consola, con el Python que ya tienes:"
    Write-Host "      .\scripts\inv.ps1 --help" -ForegroundColor Cyan
    Write-Host "  Si quieres la interfaz: https://nodejs.org/ (version LTS)."
}


# --- 3. Entorno virtual y dependencias -------------------------------------
Titulo "Paso 3 de 5 - Instalando el backend"

$VenvPython = Join-Path $RepoDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "  Creando el entorno virtual en .venv ..."
    & $PythonCmd -m venv .venv
    if (-not (Test-Path $VenvPython)) {
        Mal "No se pudo crear el entorno virtual."
        exit 1
    }
    Bien "Entorno virtual creado."
} else {
    Bien "El entorno virtual ya existia."
}

Write-Host "  Instalando dependencias (esto tarda un minuto) ..."
& $VenvPython -m pip install --quiet --upgrade pip

# --only-binary=:all: obliga a usar paquetes YA COMPILADOS y prohibe construir
# desde el codigo fuente.
#
# Sin esto, una version de Python para la que todavia no hay compilado hace que
# pip intente construir pydantic-core, que esta escrito en Rust. Entonces se
# descarga un instalador de Rust, y en una red corporativa que inspecciona el
# trafico eso falla por el certificado. El resultado son noventa lineas de
# error sobre SSL y maturin que no mencionan la causa real ni una sola vez, y
# que mandan a depurar el problema equivocado. Paso de verdad.
#
# Con esta opcion, el mismo caso falla en una linea que dice justo lo que pasa.
& $VenvPython -m pip install --quiet --only-binary=:all: -r (Join-Path $RepoDir "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Mal "Fallo la instalacion de dependencias."
    Write-Host ""
    Write-Host "  La causa mas probable es que tu version de Python sea demasiado" -ForegroundColor Yellow
    Write-Host "  reciente y algun paquete todavia no publique un compilado para ella." -ForegroundColor Yellow
    Write-Host ""
    & $VenvPython --version
    Write-Host ""
    Write-Host "  Que hacer, por orden:" -ForegroundColor Cyan
    Write-Host "    1. git pull    (quiza ya este corregido en una version mas nueva)"
    Write-Host "    2. Si persiste, instala Python 3.13, que lleva mas tiempo publicado"
    Write-Host "       y tiene compilados para todo."
    Write-Host ""
    Write-Host "  No intentes instalar Rust: se puede, pero es resolver el problema" -ForegroundColor DarkGray
    Write-Host "  por el lado dificil." -ForegroundColor DarkGray
    exit 1
}
Bien "Dependencias instaladas."


# --- 4. Tu email de contacto -----------------------------------------------
Titulo "Paso 4 de 5 - Tu email de contacto"

$EnvFile = Join-Path $RepoDir ".env"

if (Test-Path $EnvFile) {
    Bien "Ya tenias configuracion guardada en .env"
} else {
    Write-Host "  La SEC exige identificarse con un email para consultar sus datos."
    Write-Host "  Si no lo pones, puede bloquearte. No se envia a ningun otro sitio:"
    Write-Host "  solo viaja en la cabecera User-Agent de las consultas a la SEC."
    Write-Host ""
    $email = Read-Host "  Tu email"
    if ([string]::IsNullOrWhiteSpace($email)) {
        Aviso "Sin email. Podras seguir, pero la SEC quiza te rechace."
        $email = "usuario-personal@example.com"
    }

    Write-Host ""
    Write-Host "  Clave de Finnhub (OPCIONAL). Anade PER, beta y cotizacion mas fresca."
    Write-Host "  Se saca gratis en https://finnhub.io/. Deja en blanco para omitirla."
    $finnhub = Read-Host "  Clave de Finnhub"

    $lineas = @(
        "# Configuracion de la herramienta. NO se sube al repositorio.",
        "# La lee la aplicacion siempre, la lances como la lances.",
        "INVEST_CONTACT=$email"
    )
    if (-not [string]::IsNullOrWhiteSpace($finnhub)) {
        $lineas += "FINNHUB_API_KEY=$finnhub"
    }
    # OJO: "Set-Content -Encoding UTF8" en Windows PowerShell 5.1 escribe un BOM,
    # y ese BOM se pega a la primera clave del archivo, que entonces se ignora en
    # silencio. Se escribe con .NET indicando explicitamente UTF-8 SIN BOM.
    $sinBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllLines($EnvFile, $lineas, $sinBom)
    Bien "Guardado en .env"
}



# --- 5. Diagnostico de fuentes ---------------------------------------------
Titulo "Paso 5 de 5 - Comprobando que las fuentes te responden"

Write-Host "  Esto consulta Stooq, la SEC y los feeds de noticias de verdad."
Write-Host "  Tarda unos segundos: el cliente es lento a proposito para no abusar"
Write-Host "  de servicios gratuitos."
Write-Host ""

& $VenvPython (Join-Path $RepoDir "backend\diagnose.py")
$DiagOk = ($LASTEXITCODE -eq 0)


# --- Resumen ---------------------------------------------------------------
Titulo "RESUMEN"

if ($DiagOk -and $NodeOk) {
    Bien "Todo listo."
    Write-Host ""
    Write-Host "  Siguiente paso: arranca la herramienta con" -ForegroundColor White
    Write-Host ""
    Write-Host "      powershell -ExecutionPolicy Bypass -File scripts\arrancar_windows.ps1" -ForegroundColor Cyan
    Write-Host ""
} elseif ($DiagOk -and -not $NodeOk) {
    Aviso "Las fuentes de datos funcionan. No hay Node, asi que no hay interfaz web."
    Write-Host ""
    Write-Host "  PERO YA PUEDES USARLA, entera, desde la consola:" -ForegroundColor Green
    Write-Host ""
    Write-Host "      .\scripts\inv.ps1 perfil --crear" -ForegroundColor Cyan
    Write-Host "      .\scripts\inv.ps1 briefing" -ForegroundColor Cyan
    Write-Host "      .\scripts\inv.ps1 --help        (todos los comandos)" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Las mismas reglas y los mismos datos. Lo unico que te pierdes es el" -ForegroundColor DarkGray
    Write-Host "  grafico de precio y ver la evidencia a favor y en contra lado a lado." -ForegroundColor DarkGray
    Write-Host ""
    Write-Host "  Si algun dia quieres la interfaz web, instala Node LTS desde" -ForegroundColor DarkGray
    Write-Host "  https://nodejs.org/, cierra y reabre PowerShell, y arranca con" -ForegroundColor DarkGray
    Write-Host "  scripts\arrancar_windows.ps1. No hace falta para nada mas." -ForegroundColor DarkGray
    Write-Host ""
} else {
    Mal "Alguna fuente obligatoria no respondio."
    Write-Host ""
    Write-Host "  Sin precios la herramienta no puede analizar nada, asi que conviene"
    Write-Host "  resolverlo antes de seguir. Causas habituales:"
    Write-Host "    - Un antivirus o cortafuegos corporativo bloqueando la salida."
    Write-Host "    - Una VPN activa."
    Write-Host "    - Falta de conexion en ese momento."
    Write-Host ""
    Write-Host "  Para comprobar a mano si tu red llega a la fuente de precios:"
    Write-Host "      curl.exe -I https://stooq.com" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Puedes repetir el diagnostico cuando quieras con:"
    Write-Host "      .venv\Scripts\python.exe backend\diagnose.py" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "  Recuerda: esta herramienta es de SOLO LECTURA. Sugiere y explica, pero"
Write-Host "  nunca envia ordenes ni se conecta a tu broker. Y no es asesoria"
Write-Host "  financiera ni tributaria."
Write-Host ""
