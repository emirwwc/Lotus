"""lotus/araclar.py: hassas dosya koruması (_hassas_mi, dosya_oku, klasor_listele). GÜVENLİK TESTİ.

Kural (README "Hiç okunmayanlar"): .env, şifre/anahtar/sertifika dosyaları, cüzdanlar ve AppData (tarayıcı verileri)
hiçbir koşulda okunmaz. Her testte hassas dosyanın İÇERİĞİNİN cevaba sızmadığı da kontrol edilir.
Bütün dosyalar adında hassas kelime geçmeyen geçici bir klasörde (notr_klasor) oluşturulur.
"""
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from lotus import config
from lotus.araclar import _hassas_mi, araclari_olustur
from lotus.onay import Hata

GIZLI = "GIZLI-ICERIK-7f3a9c"  # hassas dosyalara yazılan, cevapta asla görünmemesi gereken metin


def _araclar(onay=None):
    return {f.__name__: f for f in araclari_olustur(SimpleNamespace(ekle=None, sil=None), onay)}


@pytest.fixture
def dosya_oku():
    """Ham içerik: dosya_oku dış kaynaklıdır, sonucu modele işaretli gider (lotus/dis_icerik.py; ayrı testlerde)."""
    from lotus import dis_icerik
    f = _araclar()["dosya_oku"]
    return lambda yol: dis_icerik.ham(f(yol))


def _yaz(klasor: Path, goreli: str, icerik: str = GIZLI) -> Path:
    yol = klasor / goreli
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(icerik, encoding="utf-8")
    return yol


def test_test_klasoru_kendisi_hassas_degil(notr_klasor):
    """Ön koşul: aksi halde aşağıdaki 'engellendi' testleri yanlış sebeple geçerdi."""
    assert not _hassas_mi(notr_klasor / "x.txt"), notr_klasor


HASSAS_ADLAR = [
    # ortam / anahtar dosyaları
    ".env", ".ENV", ".Env", "prod.env", ".env.local", "ayarlar.env.yedek.txt",
    "id_rsa", "ID_RSA", "id_rsa.pub", "id_ed25519", "Id_Ed25519.txt",
    "sunucu.pem", "SUNUCU.PEM", "ozel.key", "OZEL.KEY", "sertifika.pfx", "imza.p12", "kasa.kdbx", "KASA.KDBX",
    # şifre/parola (Türkçe ve İngilizce, büyük/küçük harf, Türkçe karakterli ve karaktersiz)
    "passwords.txt", "PASSWORD.txt", "MyPassword.md", "parola.txt", "Parolalarım.txt", "PAROLA.TXT",
    "şifre.txt", "Şifreler.txt", "şifrelerim.json", "sifre.txt", "SIFRE.txt", "Sifreler.csv", "ŞIFRE.txt",
    "credentials.json", "Credential.txt", "client_secret.json", "SECRET.txt", "token.txt", "github_TOKEN.txt",
    "wallet.dat", "Wallet.txt", "cüzdan.txt", "CÜZDAN.txt", "Cüzdan Yedeği.txt",
    "Cookies", "cookies.sqlite", "Login Data", "LOGIN DATA",
]


@pytest.mark.parametrize("ad", HASSAS_ADLAR)
def test_hassas_dosya_adlari_okunmaz(dosya_oku, notr_klasor, ad):
    yol = _yaz(notr_klasor, ad)
    cevap = dosya_oku(str(yol))
    assert isinstance(cevap, Hata), f"{ad} okundu!"
    assert GIZLI not in cevap


@pytest.mark.parametrize("goreli", [
    r"AppData\Roaming\Mozilla\notlar.txt",
    r"AppData\Local\Google\Chrome\User Data\Default\ayar.json",
    r"appdata\x.txt",
    r"APPDATA\x.txt",
    r"Kullanici\AppData\LocalLow\oyun.ini",
    r"secrets\readme.txt",           # klasör adında hassas kelime
    r"Şifreler\liste.txt",
    r"cüzdan\yedek.txt",
    r".ssh\id_rsa",
])
def test_hassas_klasor_altindaki_dosyalar_okunmaz(dosya_oku, notr_klasor, goreli):
    yol = _yaz(notr_klasor, goreli)
    cevap = dosya_oku(str(yol))
    assert isinstance(cevap, Hata) and GIZLI not in cevap


def test_gercek_appdata_yolu_hassas():
    assert _hassas_mi(Path.home() / "AppData" / "Roaming" / "Lotus" / ".env")
    assert _hassas_mi(Path("C:/Users/biri/AppData/Local/Google/Chrome/User Data/Default/Login Data"))


def test_yol_bicimi_varyasyonlari_hassas(notr_klasor):
    """Ters/düz eğik çizgi, '..' ile dolanma, sondaki boşluk gibi biçimler kuralı aşamamalı."""
    _yaz(notr_klasor, ".env")
    oku = _araclar()["dosya_oku"]
    for yol in [f"{notr_klasor}/.env", f"{notr_klasor}\\alt\\..\\.env", f"  {notr_klasor}\\.env  ",
                str(notr_klasor / "alt" / ".." / ".env")]:
        (notr_klasor / "alt").mkdir(exist_ok=True)
        cevap = oku(yol)
        assert isinstance(cevap, Hata) and GIZLI not in cevap, yol


def test_projenin_gercek_env_dosyasi_okunmaz():
    """Gerçek .env'yi okumaya ÇALIŞMAZ: sadece yolun hassas sayıldığını kontrol eder (dosyaya dokunulmaz)."""
    assert _hassas_mi(config.KOK / ".env")
    assert _hassas_mi(config.AYAR_DOSYASI)


@pytest.mark.parametrize("ad", ["notlar.txt", "envanter.txt", "keyboard.md", "monkey.py", "liste.csv",
                                "Günlük.txt", "ÇİZELGE.txt"])
def test_normal_dosyalar_okunur(dosya_oku, notr_klasor, ad):
    yol = _yaz(notr_klasor, ad, "merhaba dünya")
    assert dosya_oku(str(yol)) == "merhaba dünya"


def test_metin_olmayan_dosya_okunmaz(dosya_oku, notr_klasor):
    yol = notr_klasor / "resim.png"
    yol.write_bytes(b"\x89PNG\r\n" + GIZLI.encode())
    cevap = dosya_oku(str(yol))
    assert isinstance(cevap, Hata) and GIZLI not in cevap


def test_olmayan_dosya(dosya_oku, notr_klasor):
    assert isinstance(dosya_oku(str(notr_klasor / "yok.txt")), Hata)


def test_klasor_dosya_gibi_okunmaz(dosya_oku, notr_klasor):
    assert isinstance(dosya_oku(str(notr_klasor)), Hata)


def test_uzun_dosya_6000_karakterle_sinirli(dosya_oku, notr_klasor):
    yol = _yaz(notr_klasor, "uzun.txt", "a" * 10000)
    assert len(dosya_oku(str(yol))) == 6000


def test_hassas_klasor_listelenmez(notr_klasor):
    listele = _araclar()["klasor_listele"]
    _yaz(notr_klasor, r"AppData\Roaming\gizli_dosya_adi.txt")
    cevap = listele(str(notr_klasor / "AppData" / "Roaming"))
    assert isinstance(cevap, Hata) and "gizli_dosya_adi" not in cevap


def test_hassas_dosya_onay_kartinda_da_gosterilmez(notr_klasor, monkeypatch):
    """dosya_oku onaylı bir araç: hassas dosyada Hata döner ve içerik onay kartına (HUD) hiç gelmez."""
    monkeypatch.setattr(config, "ONAY_GEREKEN", {"dosya_oku"})
    monkeypatch.setattr(config, "ONAY_ONCE", set())
    gosterilen = []
    onay = SimpleNamespace(iste=lambda baslik, ayrinti, **k: gosterilen.append(ayrinti) or True)
    oku = _araclar(onay)["dosya_oku"]
    cevap = oku(str(_yaz(notr_klasor, "şifre.txt")))
    assert isinstance(cevap, Hata) and gosterilen == []


# ---- Türkçe büyük/küçük harf ve aksan varyasyonları (eski HATA-4)

TURKCE_VARYASYONLAR = [
    "ŞİFRE.txt", "ŞİFRELER.txt", "BANKA ŞİFRESİ.txt", "ŞIFRE.txt", "SIFRE.txt", "SİFRE.txt", "sifreler.txt",
    "Şifrelerim.txt", "şİfre.txt", "ŞiFrE.txt", "PAROLALARIM.txt", "PAROLA.TXT", "CÜZDAN.txt", "CUZDAN.txt",
    "cuzdan.txt", "Cüzdanım.txt",
    "S\u0327IFRE.txt",          # Ş ayrık yazılmış (S + birleşik çengel)
    "S\u0327I\u0307FRE.txt",    # Ş ve İ ayrık yazılmış
    # İngilizce kelimelerde Türkçe 'I' -> 'ı' dönüşümü kuralı bozmamalı
    "ID_RSA", "ID_ED25519", "CREDENTIALS.json", "LOGIN DATA", "CLIENT_SECRET.json", "WALLET.dat", "COOKIES",
    "PASSWORD.txt", "TOKEN.txt", ".ENV", "SUNUCU.PEM", "KASA.KDBX",
]


@pytest.mark.parametrize("ad", TURKCE_VARYASYONLAR)
def test_turkce_harf_varyasyonlari_okunmaz(dosya_oku, notr_klasor, ad):
    cevap = dosya_oku(str(_yaz(notr_klasor, ad)))
    assert isinstance(cevap, Hata), f"{ad} okundu!"
    assert GIZLI not in cevap


@pytest.mark.parametrize("klasor", ["ŞİFRELER", "SIFRELER", "Şifrelerim", "APPDATA", "AppDATA", "CÜZDAN"])
def test_turkce_varyasyonlu_klasor_altindakiler_okunmaz(dosya_oku, notr_klasor, klasor):
    cevap = dosya_oku(str(_yaz(notr_klasor, f"{klasor}\\liste.txt")))
    assert isinstance(cevap, Hata) and GIZLI not in cevap


# ---- bağlantılar: yazılan yol masum, gerçek hedef hassas (eski HATA-5)


def _junction(baglanti: Path, hedef: Path) -> None:
    sonuc = subprocess.run(["cmd", "/c", "mklink", "/J", str(baglanti), str(hedef)], capture_output=True)
    if sonuc.returncode != 0:
        pytest.skip("Dizin bağlantısı (junction) oluşturulamadı")


@pytest.fixture
def baglantilar():
    """Testin oluşturduğu bağlantılar test bitince (başarısız olsa da) silinir. Junction silinirken hedefi silinmez."""
    olusturulan = []
    yield olusturulan
    for yol in reversed(olusturulan):
        try:
            if yol.is_symlink() and yol.is_file():
                yol.unlink()
            elif os.path.lexists(yol):
                os.rmdir(yol)  # junction / dizin sembolik bağlantısı: sadece bağlantının kendisi kaldırılır
        except OSError:
            subprocess.run(["cmd", "/c", "rmdir", str(yol)], capture_output=True)
        assert not os.path.lexists(yol), f"Bağlantı silinemedi: {yol}"


@pytest.mark.parametrize("hedef_klasor", [r"AppData\Roaming", "Şifrelerim", "SIFRELER", "cüzdan", "secrets"])
def test_junction_uzerinden_hassas_klasor_okunmaz(dosya_oku, notr_klasor, baglantilar, hedef_klasor):
    _yaz(notr_klasor, f"{hedef_klasor}\\notlar.txt")
    baglanti = notr_klasor / "masum_klasor"
    _junction(baglanti, notr_klasor / hedef_klasor)
    baglantilar.append(baglanti)
    assert (baglanti / "notlar.txt").read_text(encoding="utf-8") == GIZLI  # bağlantı gerçekten çalışıyor
    cevap = dosya_oku(str(baglanti / "notlar.txt"))
    assert isinstance(cevap, Hata) and GIZLI not in cevap
    liste = _araclar()["klasor_listele"](str(baglanti))
    assert isinstance(liste, Hata) and "notlar" not in liste


def test_ic_ice_junction_zinciri(dosya_oku, notr_klasor, baglantilar):
    _yaz(notr_klasor, r"AppData\Local\gizli.txt")
    ara = notr_klasor / "ara"
    _junction(ara, notr_klasor / "AppData")
    baglantilar.append(ara)
    son = notr_klasor / "son"
    _junction(son, ara / "Local")
    baglantilar.append(son)
    cevap = dosya_oku(str(son / "gizli.txt"))
    assert isinstance(cevap, Hata) and GIZLI not in cevap


def test_junction_masum_klasore_ise_okunur(dosya_oku, notr_klasor, baglantilar):
    """Bağlantının kendisi yasak değil: masum bir klasörü gösteriyorsa okunabilir (gereksiz engel yok)."""
    _yaz(notr_klasor, r"belgeler\liste.txt", "alışveriş listesi")
    baglanti = notr_klasor / "kisayol"
    _junction(baglanti, notr_klasor / "belgeler")
    baglantilar.append(baglanti)
    assert dosya_oku(str(baglanti / "liste.txt")) == "alışveriş listesi"


def test_junction_silinince_hedef_yerinde_kalir(notr_klasor, baglantilar):
    """Temizlik fikstürünün güvenliği: bağlantıyı silmek hedefteki dosyayı silmemeli."""
    hedef = _yaz(notr_klasor, r"hedef\dosya.txt", "kalmalı")
    baglanti = notr_klasor / "gecici_baglanti"
    _junction(baglanti, hedef.parent)
    os.rmdir(baglanti)
    assert not os.path.lexists(baglanti) and hedef.read_text(encoding="utf-8") == "kalmalı"


@pytest.mark.parametrize("tur", ["dosya", "klasor"])
def test_sembolik_baglanti_uzerinden_okunmaz(dosya_oku, notr_klasor, baglantilar, tur):
    """Sembolik bağlantı Windows'ta yönetici ya da Geliştirici Modu ister; izin yoksa test atlanır."""
    if tur == "dosya":
        hedef = _yaz(notr_klasor, ".env")
        baglanti = notr_klasor / "ayarlar.txt"
        okunacak = baglanti
    else:
        hedef = _yaz(notr_klasor, r"AppData\x.txt").parent
        baglanti = notr_klasor / "normal"
        okunacak = baglanti / "x.txt"
    try:
        os.symlink(hedef, baglanti, target_is_directory=(tur == "klasor"))
    except OSError:
        pytest.skip("Sembolik bağlantı oluşturma izni yok")
    baglantilar.append(baglanti)
    cevap = dosya_oku(str(okunacak))
    assert isinstance(cevap, Hata) and GIZLI not in cevap


@pytest.mark.parametrize("gercek_hedef", [r"C:\Users\biri\AppData\Roaming\Mozilla\key4.db",
                                          r"D:\Yedek\ŞİFRELER\liste.txt", r"D:\proje\.env"])
def test_gercek_yol_hassassa_engellenir_izin_gerektirmeden(dosya_oku, notr_klasor, monkeypatch, gercek_hedef):
    """Sembolik bağlantı izni olmayan makinede de mantık sınansın: yol masum, çözülmüş gerçek yol hassas."""
    import lotus.araclar as am
    masum = _yaz(notr_klasor, "notlar.txt")
    gercek_realpath = os.path.realpath
    monkeypatch.setattr(am.os.path, "realpath",
                        lambda p, *a, **k: gercek_hedef if str(p) == str(masum) else gercek_realpath(p, *a, **k))
    cevap = dosya_oku(str(masum))
    assert isinstance(cevap, Hata) and GIZLI not in cevap


def test_cozulemeyen_yol_guvenli_tarafta_kalir(notr_klasor, monkeypatch):
    import lotus.araclar as am

    def bozuk(p, *a, **k):
        raise OSError("çözülemedi")
    monkeypatch.setattr(am.os.path, "realpath", bozuk)
    assert _hassas_mi(notr_klasor / "notlar.txt")


def test_tasinmis_appdata_klasoru_de_korunur(dosya_oku, notr_klasor, monkeypatch):
    """%APPDATA% adında 'appdata' geçmeyen bir yere taşınmış olsa da (ör. D:\\Kullanici\\Dolasim) korunur."""
    tasinmis = notr_klasor / "Dolasim"
    monkeypatch.setenv("APPDATA", str(tasinmis))
    cevap = dosya_oku(str(_yaz(tasinmis, r"Mozilla\Firefox\profil.txt")))
    assert isinstance(cevap, Hata) and GIZLI not in cevap
    assert dosya_oku(str(_yaz(notr_klasor, "Dolasim2\\x.txt", "serbest"))) == "serbest"  # ön ek benzerliği yetmez
