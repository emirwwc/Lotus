"""Ortak test ayarları.

GÜVENLİK: lotus.config içe aktarılınca kullanıcı klasörünü ve veri/ klasörünü oluşturur. Testler gerçek veriye
(proje içindeki veri\\ ya da %APPDATA%\\Lotus) ASLA dokunmasın diye, lotus HİÇ içe aktarılmadan önce
LOTUS_PAKET_TEST + LOTUS_KULLANICI_DIZINI ile geçici bir klasöre yönlendirilir. Ayrıca:
- Gemini/Groq/Tavily anahtarları ortamdan silinir, internete bağlanma engellenir.
- Anahtar deposu bellekte sahte depodur (LOTUS_ANAHTAR_DEPOSU=bellek): gerçek Windows Credential Manager'a
  hiçbir test dokunmaz (gerçek depo denemesi elle çalıştırılan paket/anahtar_deposu_dene.py'de).
- Pytest'in geçici klasörü proje içindeki .pytest_tmp olur: varsayılan konum AppData altında olduğu için
  Lotus'un "AppData altı okunmaz" kuralı bütün test dosyalarını engeller ve güvenlik testleri yanlış sebeple geçerdi.
"""
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parent.parent
_GECICI_KULLANICI = Path(tempfile.mkdtemp(prefix="lotus_test_kullanici_"))
os.environ["LOTUS_PAKET_TEST"] = "1"
os.environ["LOTUS_KULLANICI_DIZINI"] = str(_GECICI_KULLANICI)
os.environ["LOTUS_ANAHTAR_DEPOSU"] = "bellek"
for _ad in ("GEMINI_API_KEY", "TAVILY_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(_ad, None)
sys.path.insert(0, str(KOK))

from lotus import anahtarlar, config  # noqa: E402  (yukarıdaki yönlendirmeden SONRA içe aktarılmalı)

GERCEK_VERI_KLASORLERI = [KOK / "veri", Path(os.environ.get("APPDATA", Path.home())) / "Lotus"]


def pytest_configure(config):  # (buradaki config pytest'in ayar nesnesi, lotus.config değil)
    if not config.option.basetemp:
        config.option.basetemp = str(KOK / ".pytest_tmp")


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_GECICI_KULLANICI, ignore_errors=True)


def _icinde_mi(yol: Path, klasor: Path) -> bool:
    try:
        yol.resolve().relative_to(klasor.resolve())
        return True
    except ValueError:
        return False


@pytest.fixture(autouse=True, scope="session")
def _gercek_veri_korumasi():
    """lotus.config gerçek veri klasörlerinden birine bakıyorsa testleri hiç çalıştırma."""
    for gercek in GERCEK_VERI_KLASORLERI:
        assert not _icinde_mi(config.VERI, gercek), f"Testler gerçek veri klasörünü kullanıyor: {config.VERI}"
        assert not _icinde_mi(config.KULLANICI, gercek)
    assert not config.GEMINI_API_KEY, "Testlerde Gemini anahtarı olmamalı"
    assert not config.GROQ_API_KEY, "Testlerde Groq anahtarı olmamalı"
    assert isinstance(anahtarlar.depo(), anahtarlar.BellekDeposu), "Testler gerçek Credential Manager'ı kullanıyor"
    yield


@pytest.fixture(autouse=True)
def _internet_yok(monkeypatch):
    """Testler internete çıkamaz (yanlışlıkla çıkmaya çalışırsa test hata verir)."""
    def engelle(self, adres, *a, **k):
        raise RuntimeError(f"Testte internete bağlanma girişimi: {adres}")
    monkeypatch.setattr(socket.socket, "connect", engelle)
    monkeypatch.setattr(socket.socket, "connect_ex", engelle)


@pytest.fixture(autouse=True)
def _kayit_defterine_yazma_yok(monkeypatch):
    """Testler gerçek kayıt defterine yazamaz/silemez (Windows açılış ayarı gibi). Okuma serbest."""
    import winreg

    def engelle(*a, **k):
        raise RuntimeError("Testte gerçek kayıt defterine yazma girişimi")
    for ad in ("SetValueEx", "SetValue", "CreateKey", "CreateKeyEx", "DeleteValue", "DeleteKey", "DeleteKeyEx"):
        monkeypatch.setattr(winreg, ad, engelle)


@pytest.fixture
def notr_klasor(tmp_path_factory):
    """Adında hassas kelime geçmeyen geçici klasör (pytest test adını klasör adına koyar; 'password' gibi bir
    test adı yolu zaten 'hassas' yapar ve güvenlik testi yanlış sebeple geçerdi)."""
    return tmp_path_factory.mktemp("d")


@pytest.fixture(autouse=True)
def _yol_kurallari_gecici_klasorde(monkeypatch, tmp_path_factory):
    """Ortak yol kuralları (lotus/yollar.py) testlerde gerçek kullanıcı klasörlerini (Masaüstü, Belgeler, OneDrive)
    ve ayarları kullanmasın: izinli kök yalnız pytest'in geçici klasörü. Geçici klasör Lotus'un kaynak klasörünün
    içinde (.pytest_tmp) olduğu için "Lotus klasörü" yasağı burada boş; o kural tests/test_yollar.py'de ayrıca
    denetlenir."""
    from lotus import yollar
    kok = tmp_path_factory.getbasetemp()
    monkeypatch.setattr(yollar, "_bilinen_klasorler", lambda: {})
    monkeypatch.setattr(yollar, "_onedrive_kokleri", lambda: [])
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [kok])
    monkeypatch.setattr(yollar, "_lotus_klasorleri", lambda: [])


class _KapaliKutu:
    """Testlerde gerçek Geri Dönüşüm Kutusu hiç kullanılmaz; sahte kutu kuran testler kendi sahtesini verir."""

    def engel(self, yol, boyut):
        return "Test: gerçek Geri Dönüşüm Kutusu kapalı."

    def at(self, yollar):
        raise AssertionError("testte gerçek Geri Dönüşüm Kutusu'na atılmaya çalışıldı")

    def geri_getir(self, orijinal, zaman):
        return None


@pytest.fixture(autouse=True)
def _dosya_islemleri_gecici(monkeypatch, tmp_path_factory):
    """Dosya işlemleri (lotus/dosya_islemleri.py): geri al günlüğü geçici dosyada; gerçek kutu kapalı."""
    import uuid
    from lotus import dosya_islemleri
    monkeypatch.setattr(dosya_islemleri, "GUNLUK", tmp_path_factory.getbasetemp() / f"geri_al_{uuid.uuid4().hex}.json")
    monkeypatch.setattr(dosya_islemleri, "KUTU", _KapaliKutu())


class _KapaliSmtc:
    """Testlerde gerçek Windows medya denetimine (çalan şarkı, Spotify) hiç bakılmaz; sahte kuran testler kendi verir."""

    def durum(self, *a, **k):
        from lotus.yetenekler import medya
        raise medya.MedyaYok("test: gerçek SMTC kapalı")

    komut = durum


def _gercek_tus(*a, **k):
    raise AssertionError("testte gerçek tuşa basılmaya / gerçek pencereye komut gönderilmeye çalışıldı")


@pytest.fixture(autouse=True)
def _medya_ve_tuslar_sahte(monkeypatch):
    """Spotify/Discord (1.4.0 adım 12-13): gerçek SMTC, gerçek tuş, gerçek pencere komutu ve gerçek URI açma yok."""
    from lotus.yetenekler import discord, medya, odak, spotify
    monkeypatch.setattr(medya, "SAGLAYICI", _KapaliSmtc())
    monkeypatch.setattr(odak, "bas", _gercek_tus)
    monkeypatch.setattr(odak, "one_getir", _gercek_tus)
    monkeypatch.setattr(spotify, "_uygulama_komutu", _gercek_tus)
    monkeypatch.setattr(spotify, "_uri_ac", _gercek_tus)
    monkeypatch.setattr(discord, "_ac", _gercek_tus)
    monkeypatch.setattr(discord, "ekranda_mi", lambda: False)  # gerçek pencerelere bakılmaz


@pytest.fixture(autouse=True)
def _kart_isleri_beklenir():
    """kartlar.arkada() ile başlayan kart iş parçacığı (ör. kur grafiği) test bitmeden biter; sonraki testin kart
    sahtesine geç gelip onu bozmaz (eskiden test_kur'da ara sıra başka bir testin kartı görünüyordu)."""
    yield
    from lotus import kartlar
    assert kartlar.bekle(10), "kart iş parçacığı 10 sn'de bitmedi"


@pytest.fixture(autouse=True)
def _dis_icerik_temiz():
    """Dış içerik koruması (kirli tur) testler arasında taşınmasın."""
    from lotus import dis_icerik
    dis_icerik.sifirla()
    yield
    dis_icerik.sifirla()


@pytest.fixture(autouse=True)
def _arama_dizini_test_basina(tmp_path, monkeypatch):
    """Arama dizini (lotus/arama.py) her testte kendi geçici dosyasını kullanır; testler birbirini etkilemez."""
    from lotus import arama
    monkeypatch.setattr(arama, "DOSYA", tmp_path / "arama_dizini" / "arama.db")
    monkeypatch.setattr(arama, "_fts_yok", False)


@pytest.fixture(autouse=True)
def _bekleyen_hafiza_islemi_tasinmaz():
    """⚙ › Hafıza 'Geri al' zamanlayıcıları test bitince UYGULANMADAN iptal edilir (sonraki testin ya da gerçek
    yolların dosyalarına yazmasınlar)."""
    yield
    from lotus import hafiza_paneli
    with hafiza_paneli._bekleyen_kilit:
        for i in hafiza_paneli._bekleyen.values():
            i["zamanlayici"].cancel()
        hafiza_paneli._bekleyen.clear()
