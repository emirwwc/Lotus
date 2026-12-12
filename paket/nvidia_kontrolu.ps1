# NVIDIA ekran kartı kütüphaneleri (cuDNN, cuBLAS...) pakete girmiş mi? Girdiyse hata verir.
# Exe her zaman işlemciyle çalışır; bu kütüphaneler sadece geliştirme ortamı içindir (requirements-gpu.txt) ve
# paketi gereksiz yere yüzlerce MB büyütür. derle.ps1 çağırır; tek başına da çalıştırılabilir (testler böyle kullanır):
#   powershell -File paket\nvidia_kontrolu.ps1 -Klasor dist\Lotus
param([Parameter(Mandatory = $true)][string]$Klasor)
$ErrorActionPreference = "Stop"

$onekler = "cudnn|cublas|cudart|nvrtc|cufft|curand|cusparse|cusolver|nvjitlink"
$bulunan = Get-ChildItem $Klasor -Recurse -Force -File | Where-Object {
    $_.Name -match "^($onekler).*\.dll$" -or $_.FullName -match "\\nvidia\\(cublas|cudnn|cuda_)"
}
if ($bulunan) {
    $bulunan | ForEach-Object { Write-Host "NVIDIA DLL: $($_.FullName)" }
    throw "Pakette NVIDIA ekran kartı kütüphanesi var (paket\lotus.spec'e bak), dağıtma!"
}
Write-Host "NVIDIA kontrolü temiz."
