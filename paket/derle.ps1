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

# Gizlilik kontrolü: kişisel dosya ya da API anahtarı pakete girmiş mi? (ayrı betik: testlerle de denenir)
# Anahtar artık Windows Credential Manager'da (ya da henüz taşınmadıysa .env'de): Lotus'la aynı sırayla okunur.
# lotus.config içe aktarılmaz (taşıma başlatmasın); sadece lotus.anahtarlar.
$anahtar = (& $py -c "import sys; sys.path.insert(0, '.'); from pathlib import Path; from lotus import anahtarlar; anahtarlar.AYAR_DOSYASI = Path('.env'); print(anahtarlar.oku('GEMINI_API_KEY'))").Trim()
& (Join-Path $PSScriptRoot "gizlilik_kontrolu.ps1") -Klasor dist\Lotus -Anahtar $anahtar
# NVIDIA ekran kartı kütüphaneleri (cuDNN/cuBLAS) pakete girmiş mi? Girdiyse derleme durur (exe işlemciyle çalışır).
& (Join-Path $PSScriptRoot "nvidia_kontrolu.ps1") -Klasor dist\Lotus
# Arama dizini: paketteki SQLite'ta FTS5 var mı? (yoksa Lotus düz aramaya düşer; derleme yine de durur)
& $py (Join-Path $PSScriptRoot "fts5_kontrolu.py") dist\Lotus\_internal
if ($LASTEXITCODE -ne 0) { throw "Paketteki SQLite'ta FTS5 yok." }
# Windows medya denetimi (Spotify): paketlenmiş exe'de winrt yükleniyor mu? (pencere açılmaz, lotus.config yüklenmez,
# hiçbir medya oturumuna bakılmaz). Yüklenmezse Lotus pencere başlığına düşer; derleme yine de durur.
$medya = Start-Process -FilePath dist\Lotus\Lotus.exe -ArgumentList "--medya-dene" -Wait -PassThru
if ($medya.ExitCode -ne 0) { throw "Paketlenmiş exe'de Windows medya denetimi (winrt) yüklenemedi (kod $($medya.ExitCode))." }
Write-Host "Windows medya denetimi (winrt) pakette çalışıyor."

# BENI_OKU.txt'nin sonundaki geliştirici bölümü (Sandbox denemesi) pakete girmez
$beniOku = (Get-Content paket\BENI_OKU.txt -Raw -Encoding UTF8) -split '(?m)^##### GELISTIRICI'
Set-Content "dist\Lotus\BENİ OKU.txt" $beniOku[0].TrimEnd() -Encoding UTF8
Copy-Item LICENSE dist\Lotus\LICENSE.txt
$zip = "dist\Lotus-$surum.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path dist\Lotus -DestinationPath $zip -CompressionLevel Optimal
$mb = [math]::Round((Get-Item $zip).Length / 1MB)
Write-Host "Hazır: dist\Lotus\Lotus.exe  |  Dağıtım dosyası: $zip ($mb MB)"
