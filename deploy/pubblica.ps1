# =====================================================================
#  Portale strumenti - copia del programma su mexal-srv
# =====================================================================
#  Da lanciare dal PC di sviluppo. Copia i file del programma in
#  \\mexal-srv\e$\Apps\PortaleStrumenti senza toccare quello che sta solo
#  sul server: data\ (registro d'uso, sessioni, file in lavorazione),
#  log\, .venv\. shared\secrets.yaml si copia solo se sul server manca.
#  Dopo la copia, sul server: deploy\installa_servizio.bat (prima volta)
#  oppure riavviare il servizio PortaleStrumenti (aggiornamenti).
# =====================================================================
param([string]$Destinazione = "\\mexal-srv\e$\Apps\PortaleStrumenti")
$ErrorActionPreference = "Stop"
$Sorgente = Split-Path -Parent $PSScriptRoot
robocopy $Sorgente $Destinazione /E /NP /NFL /NDL `
    /XD .venv data log __pycache__ .pytest_cache .git `
    /XF secrets.yaml *.pyc | Out-Host
if ($LASTEXITCODE -ge 8) { throw "Copia non riuscita (robocopy $LASTEXITCODE)" }
$segreti = Join-Path $Destinazione "shared\secrets.yaml"
if (-not (Test-Path $segreti)) {
    Copy-Item (Join-Path $Sorgente "shared\secrets.yaml") $segreti
    Write-Host "Copiato shared\secrets.yaml (mancava sul server)" -ForegroundColor Yellow
}
Write-Host "Programma copiato in $Destinazione" -ForegroundColor Green
