# Paket gizlilik kontrolü: kişisel dosya ya da API anahtarı pakete girmiş mi? Varsa hata verir (dağıtma!).
# Gemini anahtarı -Anahtar ile verilip aranır; Groq anahtarı (gsk_ ile başlar) hangisi olursa olsun biçiminden aranır.
# derle.ps1 tarafından çağrılır; tek başına da çalıştırılabilir (testler böyle kullanır):
#   powershell -File paket\gizlilik_kontrolu.ps1 -Klasor dist\Lotus -Anahtar <anahtar>
param(
    [Parameter(Mandatory = $true)][string]$Klasor,
    [string]$Anahtar = ""
)
$ErrorActionPreference = "Stop"

$kokTam = (Resolve-Path $Klasor).Path.TrimEnd("\")
$yasak = Get-ChildItem $Klasor -Recurse -Force | Where-Object {
    $goreli = $_.FullName.Substring($kokTam.Length).TrimStart("\")
    $_.Name -eq ".env" -or $_.FullName -match "\\veri(\\|$)" -or $_.FullName -match "\\ses_ornekleri(\\|$)" -or
    $_.FullName -match "\\(kur_arsivi|konusmalar|usom)(\\|$)" -or $goreli -match "^tests(\\|$)" -or
    $_.Name -eq "liste.bin" -or $_.Name -match "^lotus\.log(\.\d+)?$" -or $_.Name -match "\.yedek(-.*)?$" -or $_.Name -like "Lotus_sorun_raporu_*" -or
    $_.Name -in @("hafiza.json", "ozetler.json", "kisilik.json", "kelimeler.json", "gpu_denemesi.json",
                  "modeller.json", "hud.json", "hatirlaticilar.json", "notlar.json")
}
if ($yasak) { $yasak | ForEach-Object { Write-Host "YASAK DOSYA: $($_.FullName)" }; throw "Pakette kişisel dosya var, dağıtma!" }
if ($Anahtar) {
    $bulunan = Get-ChildItem $Klasor -Recurse -File | Where-Object { $_.Length -lt 50MB } |
        Select-String -SimpleMatch -Pattern $Anahtar -List -ErrorAction SilentlyContinue
    if ($bulunan) { throw "API anahtarın pakette bulundu: $($bulunan[0].Path). Dağıtma!" }
}
# Groq anahtarı: "gsk_" + en az 20 harf/rakam (kodun içindeki "gsk_" örnek metni buna uymaz)
$groq = Get-ChildItem $Klasor -Recurse -File | Where-Object { $_.Length -lt 50MB } |
    Select-String -CaseSensitive -Pattern 'gsk_[A-Za-z0-9]{20,}' -List -ErrorAction SilentlyContinue
if ($groq) { throw "Groq API anahtarı pakette bulundu: $($groq[0].Path). Dağıtma!" }
Write-Host "Gizlilik kontrolü temiz: .env, veri, USOM önbelleği ve API anahtarları (Gemini, Groq) pakette yok."
