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
binaries = collect_dynamic_libs("ctranslate2")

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
        "tkinter", "IPython", "jupyter", "pytest",
    ],
    noarchive=False,
)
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
