# Lotus.exe derleme betiği:  powershell -ExecutionPolicy Bypass -File paket\derle.ps1
# Çıktılar: dist\Lotus\Lotus.exe  ve dağıtım için dist\Lotus-<sürüm>.zip
$ErrorActionPreference = "Stop"
$kok = Split-Path $PSScriptRoot -Parent
Set-Location $kok
$py = Join-Path $kok ".venv\Scripts\python.exe"
$surum = (& $py -c "import sys; sys.path.insert(0, '.'); from lotus import surum; print(surum.SURUM)").Trim()

Write-Host "Lotus $surum derleniyor..."
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build paket\lotus.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller başarısız oldu." }

# Gizlilik kontrolü: kişisel dosya pakete girmiş mi?
$yasak = Get-ChildItem dist\Lotus -Recurse -Force | Where-Object {
    $_.Name -eq ".env" -or $_.FullName -match "\\veri(\\|$)" -or $_.FullName -match "\\ses_ornekleri(\\|$)" -or
    $_.Name -in @("hafiza.json", "ozetler.json", "kisilik.json", "kelimeler.json", "lotus.log")
}
if ($yasak) { $yasak | ForEach-Object { Write-Host "YASAK DOSYA: $($_.FullName)" }; throw "Pakette kişisel dosya var, dağıtma!" }
$anahtar = (& $py -c "from dotenv import dotenv_values; print(dotenv_values('.env').get('GEMINI_API_KEY') or '')").Trim()
if ($anahtar) {
    $bulunan = Get-ChildItem dist\Lotus -Recurse -File | Where-Object { $_.Length -lt 50MB } |
        Select-String -SimpleMatch -Pattern $anahtar -List -ErrorAction SilentlyContinue
    if ($bulunan) { throw "API anahtarın pakette bulundu: $($bulunan[0].Path). Dağıtma!" }
}
Write-Host "Gizlilik kontrolü temiz: .env, veri ve API anahtarı pakette yok."

Copy-Item paket\BENI_OKU.txt "dist\Lotus\BENİ OKU.txt"
Copy-Item LICENSE dist\Lotus\LICENSE.txt
$zip = "dist\Lotus-$surum.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path dist\Lotus -DestinationPath $zip -CompressionLevel Optimal
$mb = [math]::Round((Get-Item $zip).Length / 1MB)
Write-Host "Hazır: dist\Lotus\Lotus.exe  |  Dağıtım dosyası: $zip ($mb MB)"
