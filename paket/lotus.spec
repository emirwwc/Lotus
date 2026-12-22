# PyInstaller tarifi. Derleme:  paket\derle.ps1   (ya da: .venv\Scripts\python -m PyInstaller paket\lotus.spec)
# Çıktı: dist\Lotus\Lotus.exe (klasör halinde; tek dosyalı sürüme göre çok daha hızlı açılır).
#
# GİZLİLİK: Pakete SADECE ui\ klasörü kaynak olarak girer. .env (API anahtarı), veri\ (hafıza, konuşmalar),
# ses_ornekleri\, modeller\ bilerek eklenmez. derle.ps1 derlemeden sonra bunu ayrıca kontrol eder.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

KOK = Path(SPECPATH).parent

datas = [
    (str(KOK / "ui" / "index.html"), "ui"),
    (str(KOK / "ui" / "lotus.ico"), "ui"),
]
datas += collect_data_files("faster_whisper")      # Silero VAD modeli (assets)
datas += collect_data_files("edge_tts")
# Windows medya denetimi (Spotify, lotus/yetenekler/medya.py): projeksiyon tablolarını (_table.pywinrt) winrt-runtime'ın
# kendi PyInstaller kancası (pyinstaller40 giriş noktası) toplar; burada ek bir şey gerekmez. Paketlenmiş exe'de
# yüklendiğini derle.ps1 -> "Lotus.exe --medya-dene" denetler.
# NVIDIA ekran kartı kütüphaneleri (cuDNN/cuBLAS/NVRTC, requirements-gpu.txt) pakete GİRMEZ: exe her zaman işlemciyle
# çalışır (lotus/gpu.py). ctranslate2 tekerleğinin içindeki cudnn64_9.dll de işlemci için gerekmiyor (denendi).
# derle.ps1 -> nvidia_kontrolu.ps1 derlemeden sonra bunu ayrıca denetler.
NVIDIA_DLL_ONEKLERI = ("cudnn", "cublas", "cudart", "nvrtc", "cufft", "curand", "cusparse", "cusolver", "nvjitlink")


def nvidia_mi(hedef: str, kaynak: str = "") -> bool:
    ad = Path(hedef).name.lower()
    yol = str(kaynak).replace("\\", "/").lower()
    return ad.startswith(NVIDIA_DLL_ONEKLERI) or "/site-packages/nvidia/" in yol


binaries = [(k, h) for k, h in collect_dynamic_libs("ctranslate2") if not nvidia_mi(k, k)]

hiddenimports = (
    collect_submodules("lotus")
    + collect_submodules("webview.platforms")
    + ["clr", "pynvml", "miniaudio", "keyboard", "pyperclip"]
)

a = Analysis(
    [str(KOK / "main.py")],
    pathex=[str(KOK)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        # kullanılmayan büyük paketler (sanal ortamda kurulu olsalar da pakete girmesin)
        "sherpa_onnx", "torch", "tensorflow", "matplotlib", "pandas", "scipy",
        "tkinter", "IPython", "jupyter", "pytest", "pytest_cov", "coverage",
        "nvidia",  # ekran kartı kütüphaneleri (yukarıya bak)
    ],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if not nvidia_mi(b[0], b[1])]
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Lotus",
    icon=str(KOK / "ui" / "lotus.ico"),
    version=str(KOK / "paket" / "surum_bilgisi.txt"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Lotus", upx=False)
