"""paket/gizlilik_kontrolu.ps1 (derle.ps1'in kullandığı gizlilik kontrolü): sahte bir paket klasöründe çalıştırılır.
Gerçek derleme (PyInstaller) yapılmaz; gerçek .env ya da gerçek API anahtarı kullanılmaz."""
import shutil
import subprocess
from pathlib import Path

import pytest

BETIK = Path(__file__).resolve().parent.parent / "paket" / "gizlilik_kontrolu.ps1"
SAHTE_ANAHTAR = "AIzaSyTEST-sahte-anahtar-0000000000000"

pytestmark = pytest.mark.skipif(shutil.which("powershell") is None, reason="Windows PowerShell yok")


def _calistir(klasor: Path, anahtar: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", str(BETIK), "-Klasor", str(klasor), "-Anahtar", anahtar],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)


@pytest.fixture
def paket(notr_klasor):
    """Temiz bir sahte paket: Lotus.exe + _internal/ + ui/index.html."""
    kok = notr_klasor / "Lotus"
    (kok / "_internal" / "ui").mkdir(parents=True)
    (kok / "Lotus.exe").write_bytes(b"MZ sahte exe")
    (kok / "_internal" / "ui" / "index.html").write_text("<html></html>", encoding="utf-8")
    (kok / "_internal" / "base_library.zip").write_bytes(b"PK")
    return kok


def test_temiz_paket_gecer(paket):
    sonuc = _calistir(paket, SAHTE_ANAHTAR)
    assert sonuc.returncode == 0, sonuc.stdout + sonuc.stderr


@pytest.mark.parametrize("goreli", [
    r"_internal\.env",                 # ayar dosyası
    r"_internal\veri\hafiza.json",     # veri klasörü
    r"_internal\hafiza.json",
    r"_internal\lotus.log",
    r"_internal\ses_ornekleri\a.wav",
    r"_internal\lotus.log.2",          # döndürülmüş log
    r"_internal\gpu_denemesi.json",
    r"_internal\modeller.json",
    r"_internal\hud.json",
    r"_internal\kur_arsivi\2026-12-12.json",
    r"_internal\konusmalar\2026-12-12.jsonl",
    r"_internal\hafiza.json.yedek",
    r"Lotus_sorun_raporu_2026-12-13_1405.txt",
    r"tests\test_sorun_raporu.py",     # projenin testleri
    r"_internal\usom\liste.bin",       # USOM zararlı bağlantı önbelleği (yalnız kullanıcının bilgisayarında)
    r"_internal\usom\bilgi.json",
    r"_internal\liste.bin",
    r"Lotus\usom\liste.bin",
])
def test_kisisel_dosya_varsa_durur(paket, goreli):
    yol = paket / goreli
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("kişisel", encoding="utf-8")
    sonuc = _calistir(paket)
    assert sonuc.returncode != 0
    assert "YASAK DOSYA" in sonuc.stdout


def test_kutuphane_icindeki_tests_klasoru_yasak_degil(paket):
    """Sadece paketin kökündeki tests\\ (projenin testleri) yasak; bir kütüphanenin kendi tests klasörü değil."""
    yol = paket / "_internal" / "birkutuphane" / "tests" / "veri_yok.py"
    yol.parent.mkdir(parents=True)
    yol.write_text("x = 1", encoding="utf-8")
    assert _calistir(paket).returncode == 0


def test_api_anahtari_herhangi_bir_dosyadaysa_durur(paket):
    (paket / "_internal" / "ayarlar.pyc").write_bytes(b"\x00\x01 key=" + SAHTE_ANAHTAR.encode() + b" \x02")
    sonuc = _calistir(paket, SAHTE_ANAHTAR)
    assert sonuc.returncode != 0
    assert "ayarlar.pyc" in sonuc.stderr + sonuc.stdout


SAHTE_GROQ = "gsk_" + "TESTsahteGroqAnahtari0000000000000000000000"


@pytest.mark.parametrize("dosya, icerik", [
    (r"_internal\ayarlar.pyc", b"\x00\x01 key=" + SAHTE_GROQ.encode() + b" \x02"),
    (r"_internal\ui\index.html", ("<script>const k='" + SAHTE_GROQ + "'</script>").encode()),
])
def test_groq_anahtari_bicimiyle_yakalanir(paket, dosya, icerik):
    """Groq anahtarı -Anahtar ile verilmese de (gsk_ ile başlayan biçiminden) bulunur."""
    (paket / dosya).write_bytes(icerik)
    sonuc = _calistir(paket)  # Gemini anahtarı verilmeden
    assert sonuc.returncode != 0
    assert "Groq" in sonuc.stderr + sonuc.stdout and dosya.split("\\")[-1] in sonuc.stderr + sonuc.stdout


def test_koddaki_gsk_ornek_metni_yanlis_alarm_vermez(paket):
    (paket / "_internal" / "kurulum.pyc").write_bytes(
        b"re.fullmatch(r'gsk_[A-Za-z0-9]{20,}') placeholder='gsk_\xe2\x80\xa6' gsk_kisa")
    sonuc = _calistir(paket, SAHTE_ANAHTAR)
    assert sonuc.returncode == 0, sonuc.stdout + sonuc.stderr
