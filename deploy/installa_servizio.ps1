# =====================================================================
#  Portale strumenti - installazione su mexal-srv
# =====================================================================
#  Da lanciare SUL SERVER, come amministratore, dalla cartella del
#  programma (E:\Apps\PortaleStrumenti): tasto destro su
#  deploy\installa_servizio.bat -> "Esegui come amministratore".
#
#  Cosa fa:
#    1. crea l'ambiente Python (.venv) con C:\Python314 e i pacchetti di
#       deploy\wheels (nessun download da internet);
#    2. installa il servizio PortaleStrumenti con l'utente di sistema
#       (LocalSystem): serve per l'accesso con l'utente Windows (Kerberos
#       cifra il ticket con la chiave del computer) e per leggere le foto;
#    3. apre la porta 8123 nel firewall, solo per la rete di dominio;
#    4. avvia il servizio e controlla /salute.
#
#  Solo i controlli, senza installare nulla:
#      powershell -ExecutionPolicy Bypass -File .\deploy\installa_servizio.ps1 -SoloVerifica
# =====================================================================
[CmdletBinding()]
param(
    [string]$Python = "C:\Python314\python.exe",
    [string]$Servizio = "PortaleStrumenti",
    [int]$Porta = 8123,
    [switch]$SoloVerifica
)
$ErrorActionPreference = "Stop"
$Deploy = $PSScriptRoot
if (-not $Deploy) { $Deploy = Split-Path -Parent $MyInvocation.MyCommand.Path }
$Cartella = Split-Path -Parent $Deploy
$Nssm = Join-Path $Deploy "nssm.exe"
$venvPy = Join-Path $Cartella ".venv\Scripts\python.exe"

Write-Host "Programma:  $Cartella"
if (-not (Test-Path $Python)) { throw "Manca Python: $Python" }
if (-not (Test-Path $Nssm)) { throw "Manca NSSM: $Nssm" }
if (-not (Test-Path (Join-Path $Cartella "shared\secrets.yaml"))) {
    throw "Manca shared\secrets.yaml (credenziali di sola lettura del gestionale): copiarlo prima di installare."
}
$occupata = Get-NetTCPConnection -LocalPort $Porta -State Listen -ErrorAction SilentlyContinue
$nostro = Get-Service -Name $Servizio -ErrorAction SilentlyContinue
if ($occupata -and -not $nostro) { throw "La porta $Porta e' gia' in uso da un altro programma." }
if ($SoloVerifica) {
    Write-Host "Verifica: tutto a posto. Rilanciare senza -SoloVerifica per installare." -ForegroundColor Green
    exit 0
}
$identita = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identita.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Servono i diritti di amministratore: 'Esegui come amministratore'."
}

# --- 1. ambiente Python ------------------------------------------------
if (-not (Test-Path $venvPy)) {
    & $Python -m venv (Join-Path $Cartella ".venv")
    if ($LASTEXITCODE) { throw "Creazione dell'ambiente Python non riuscita" }
}
& $venvPy -m pip install --no-index --find-links (Join-Path $Deploy "wheels") -r (Join-Path $Cartella "requirements.txt")
if ($LASTEXITCODE) { throw "Installazione dei pacchetti non riuscita" }
Write-Host "1. Ambiente Python pronto" -ForegroundColor Green

# --- 2. servizio ---------------------------------------------------------
$log = Join-Path $Cartella "log"
if (-not (Test-Path $log)) { New-Item -ItemType Directory -Path $log | Out-Null }
if ($nostro) {
    Stop-Service $Servizio -Force -ErrorAction SilentlyContinue
    & $Nssm remove $Servizio confirm | Out-Null
    Start-Sleep -Seconds 2
}
& $Nssm install $Servizio $venvPy "main.py" | Out-Null
& $Nssm set $Servizio AppDirectory $Cartella | Out-Null
& $Nssm set $Servizio DisplayName "Portale strumenti (porta $Porta)" | Out-Null
& $Nssm set $Servizio Description "Strumenti web al posto delle macro Excel, per reparto" | Out-Null
& $Nssm set $Servizio Start SERVICE_AUTO_START | Out-Null
& $Nssm set $Servizio ObjectName LocalSystem | Out-Null
& $Nssm set $Servizio AppStdout (Join-Path $log "servizio.log") | Out-Null
& $Nssm set $Servizio AppStderr (Join-Path $log "servizio.log") | Out-Null
& $Nssm set $Servizio AppRotateFiles 1 | Out-Null
& $Nssm set $Servizio AppStopMethodConsole 15000 | Out-Null
sc.exe failure $Servizio reset= 86400 actions= restart/60000/restart/60000/restart/60000 | Out-Null
Write-Host "2. Servizio $Servizio installato (utente di sistema)" -ForegroundColor Green

# --- 3. firewall --------------------------------------------------------
$regola = "Portale strumenti ($Porta)"
if (-not (Get-NetFirewallRule -DisplayName $regola -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $regola -Direction Inbound -Protocol TCP -LocalPort $Porta `
        -Action Allow -Profile Domain | Out-Null
}
Write-Host "3. Porta $Porta aperta nel firewall (solo rete di dominio)" -ForegroundColor Green

# --- 4. avvio e controllo -----------------------------------------------
Start-Service $Servizio
$ok = $false
for ($i = 0; $i -lt 15 -and -not $ok; $i++) {
    Start-Sleep -Seconds 2
    try { $r = Invoke-RestMethod -Uri "http://localhost:$Porta/salute" -TimeoutSec 5; $ok = $r.ok } catch {}
}
if ($ok) {
    Write-Host "4. Portale in ascolto: http://mexal-srv:$Porta (versione $($r.versione))" -ForegroundColor Green
} else {
    Write-Host "4. Il portale non risponde: guardare $log\servizio.log" -ForegroundColor Yellow
}
