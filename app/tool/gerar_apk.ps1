# Gera o APK do Boitatá e copia para D:\Projects.
#
# Uso (PowerShell, dentro de D:\Projects\Boitata\app):
#   .\tool\gerar_apk.ps1 -ApiUrl http://192.168.0.10:8000
#
# -ApiUrl  endereço do servidor que o celular vai acessar (o IP do seu PC na rede).
# -Release gera o APK de produção. Sem ele sai o de teste (debug), que aceita http://.
#          O de produção só fala com servidor https://.
# -Destino pasta para onde o APK vai (padrão D:\Projects).

param(
    [Parameter(Mandatory = $true)][string]$ApiUrl,
    [switch]$Release,
    [string]$Destino = "D:\Projects"
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Passo($texto) { Write-Host "`n== $texto" -ForegroundColor Cyan }
function Rodar {
    & $args[0] $args[1..($args.Length - 1)]
    if ($LASTEXITCODE -ne 0) { throw "Falhou: $($args -join ' ')" }
}

if (-not (Get-Command flutter -ErrorAction SilentlyContinue)) {
    throw "Flutter não encontrado no PATH. Instale em https://docs.flutter.dev/get-started/install/windows"
}

if ($Release -and $ApiUrl -notlike "https://*") {
    throw "O APK de produção só acessa servidor https://. Use um endereço https:// ou tire o -Release."
}

if (-not (Test-Path "android")) {
    Passo "Criando as pastas android/ e ios/ (só na primeira vez)"
    Rodar flutter create --org br.com.raodevlab --project-name boitata --platforms "android,ios" .
}

Passo "Ajustando manifesto, ícones e permissões"
Rodar flutter pub get
Rodar dart run tool/configurar_plataformas.dart

Passo "Conferindo o código"
Rodar flutter analyze --no-fatal-infos
Rodar flutter test

$modo = if ($Release) { "release" } else { "debug" }
$args_build = @("build", "apk", "--$modo", "--dart-define=API_URL=$ApiUrl")
if (Test-Path "config/firebase.json") { $args_build += "--dart-define-from-file=config/firebase.json" }

Passo "Gerando o APK ($modo)"
Rodar flutter @args_build

$apk = "build\app\outputs\flutter-apk\app-$modo.apk"
$versao = (Select-String -Path pubspec.yaml -Pattern '^version:\s*(\S+)').Matches[0].Groups[1].Value -replace '\+', '-'
$final = Join-Path $Destino "boitata-$versao-$modo.apk"
New-Item -ItemType Directory -Force -Path $Destino | Out-Null
Copy-Item $apk $final -Force

Passo "Pronto"
Write-Host "APK: $final ($([math]::Round((Get-Item $final).Length / 1MB, 1)) MB)"
Write-Host "Servidor configurado no app: $ApiUrl"
