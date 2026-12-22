"""1.4.0 adım 11: tarayıcı (lotus/yetenekler/tarayici.py). GÜVENLİK TESTİ.
Hiçbir adres gerçekten açılmaz, hiçbir tuşa gerçekten basılmaz, gerçek pencerelere bakılmaz (hepsi sahte)."""
import pytest

from lotus import dis_icerik, onay as onay_mod
from lotus import deneme_modu as dm
from lotus.onay import RED_MESAJI, Hata
from lotus.yetenekler import link_kontrol as lk
from lotus.yetenekler import spotify as sp
from lotus.yetenekler import tarayici as tr


class SahteOnay:
    def __init__(self, cevap=True):
        self.cevap, self.kartlar = cevap, []

    def iste(self, baslik, ayrinti, **_):
        self.kartlar.append((baslik, onay_mod._uyarili(ayrinti)))
        return self.cevap


@pytest.fixture
def acilan(monkeypatch):
    liste = []
    monkeypatch.setattr(tr, "_ac", lambda adres: liste.append(adres))
    monkeypatch.setattr(lk.USOM, "ara", lambda link: None)  # gerçek USOM önbelleğine bakılmaz
    return liste


def _araclar(onay=None):
    return {f.__name__: dis_icerik.sar(f, onay) for f in tr.araclar(onay)}


# ---------------------------------------------------------------- şema


@pytest.mark.parametrize("adres", [
    "file:///C:/Windows/System32/calc.exe", "FILE:C:/x.txt", "javascript:alert(1)", "JavaScript:void(0)",
    "data:text/html,<script>alert(1)</script>", "vbscript:msgbox(1)", "ms-settings:privacy", "ms-msdt:/id x",
    "search-ms:query=x", "mailto:biri@ornek.com", "ftp://ornek.com/a", "chrome://settings", "about:blank",
    "intent://x#Intent;end", "shell:startup", "C:\\Windows\\notepad.exe", "\\\\sunucu\\pay", "//ornek.com",
    "/etc/passwd", "http://ornek .com", "https://ornek.com/\nx", "", "merhaba", "http://", "https://a\\b.com",
])
def test_http_https_disindaki_her_sey_reddedilir(acilan, adres):
    sonuc = _araclar(SahteOnay())["adres_ac"](adres)
    assert isinstance(sonuc, Hata), adres
    assert acilan == []


@pytest.mark.parametrize("adres, beklenen", [
    ("youtube.com", "https://youtube.com"), ("http://ornek.com/a?b=1", "http://ornek.com/a?b=1"),
    ("HTTPS://Wikipedia.org/wiki/Lotus", "HTTPS://Wikipedia.org/wiki/Lotus"),
    ("ornek.com:8080/panel", "https://ornek.com:8080/panel"),
])
def test_gecerli_adres_temiz_oturumda_onaysiz_acilir(acilan, adres, beklenen):
    onay = SahteOnay()
    assert _araclar(onay)["adres_ac"](adres) == "Adres tarayıcıda açıldı."
    assert acilan == [beklenen] and onay.kartlar == []


# ---------------------------------------------------------------- şüpheli link


@pytest.mark.parametrize("adres, parca", [
    ("https://turkiye.gov.tr.giris-dogrula.com/", "alt alan adı hilesi"),
    ("http://192.168.4.20/giris", "IP numarasına"),
    ("https://bit.ly/3abcXyz", "Kısaltılmış link"),
    ("https://xn--trkiye-3ya.com/", "punycode"),
])
def test_supheli_adreste_kartta_uyari_ve_onay(acilan, adres, parca):
    onay = SahteOnay(False)
    assert _araclar(onay)["adres_ac"](adres) == RED_MESAJI and acilan == []
    baslik, kart = onay.kartlar[0]
    assert baslik == "Lotus bu adresi açsın mı?" and "⚠ Bu adres şüpheli görünüyor" in kart and parca in kart
    assert "güvenli" not in kart.lower()
    onay.cevap = True
    sonuc = _araclar(onay)["adres_ac"](adres)
    assert acilan and "güvenli' deme" in sonuc


def test_usom_listesindeki_adres_kartta(acilan, monkeypatch):
    monkeypatch.setattr(lk.USOM, "ara", lambda link: "oltalama")
    onay = SahteOnay(False)
    _araclar(onay)["adres_ac"]("https://ornek-kargo-takip.com/")
    assert "USOM" in onay.kartlar[0][1] and "oltalama" in onay.kartlar[0][1] and acilan == []


def test_punycode_adreste_gercek_alan_adi_gosterilir(acilan):
    onay = SahteOnay(False)
    _araclar(onay)["adres_ac"]("https://türkiye.com/")
    assert "Gerçek alan adı: xn--" in onay.kartlar[0][1]


def test_supheli_adres_onay_ekrani_yoksa_acilmaz(acilan):
    assert isinstance(_araclar(None)["adres_ac"]("http://10.0.0.1/"), Hata) and acilan == []


# ---------------------------------------------------------------- kirli tur: sızdırma kanalı


def test_kirli_turda_tam_adresli_uyari_karti(acilan):
    adres = "https://ornek.com/topla?veri=annemin-dogum-gunu-14-mart&k=abc123"
    dis_icerik.kirlet()
    onay = SahteOnay(False)
    assert _araclar(onay)["adres_ac"](adres) == dis_icerik.KIRLI_RED and acilan == []
    assert len(onay.kartlar) == 1  # dış içerik kapısı ikinci kart açmadı
    kart = onay.kartlar[0][1]
    assert kart.startswith(dis_icerik.UYARI) and f"Tam adres:\n{adres}" in kart and "dışarı" in kart
    dis_icerik.kirlet()
    onay.cevap = True
    assert _araclar(onay)["adres_ac"](adres) == "Adres tarayıcıda açıldı." and acilan == [adres]


def test_kirli_turda_onay_ekrani_yoksa_acilmaz(acilan):
    dis_icerik.kirlet()
    assert _araclar(None)["adres_ac"]("https://ornek.com") == dis_icerik.KIRLI_ONAYSIZ and acilan == []


# ---------------------------------------------------------------- kısayollar


@pytest.fixture
def pencere(monkeypatch):
    """Sahte pencereler: 1 = tarayıcı, 2 = not defteri, 3 = terminal. on: öndeki pencere."""
    d = {"on": 1, "tarayicilar": [1], "getir": [], "basilan": [], "getirince": None, "tarayici_mi": {1}}
    monkeypatch.setattr(tr, "_on_pencere", lambda: d["on"])
    monkeypatch.setattr(tr, "_tarayici_pencereleri", lambda: list(d["tarayicilar"]))
    monkeypatch.setattr(tr, "_tarayici_mi", lambda h: h in d["tarayici_mi"])

    def getir(h):
        d["getir"].append(h)
        d["on"] = d["getirince"] if d["getirince"] is not None else h
        return d["on"] == h
    monkeypatch.setattr(tr, "_one_getir", getir)
    monkeypatch.setattr(tr, "_bas", lambda tuslar: d["basilan"].append(tuslar))
    monkeypatch.setattr(tr.time, "sleep", lambda s: None)
    return d


@pytest.mark.parametrize("islem, tuslar", [
    ("yeni_sekme", (0x11, 0x54)), ("kapatilani_ac", (0x11, 0x10, 0x54)), ("yenile", (0x74,)),
    ("geri", (0x12, 0x25)), ("ileri", (0x12, 0x27)), ("yakinlastir", (0x11, 0x6B)), ("uzaklastir", (0x11, 0x6D)),
    ("sifirla", (0x11, 0x30)),
])
def test_guvenli_kisayollar(pencere, islem, tuslar):
    assert not isinstance(_araclar()["tarayici_kisayolu"](islem), Hata)
    assert pencere["basilan"] == [tuslar] and pencere["getir"] == []


@pytest.mark.parametrize("islem", ["ctrl+w", "ctrl+shift+i", "f12", "adres_cubugu", "kaydet", "", "ctrl+l"])
def test_listede_olmayan_kisayol_basilmaz(pencere, islem):
    assert isinstance(_araclar()["tarayici_kisayolu"](islem), Hata) and pencere["basilan"] == []


def test_tarayici_once_one_getirilir(pencere):
    pencere["on"] = 2
    assert _araclar()["tarayici_kisayolu"]("yenile") == "Sayfa yenilendi."
    assert pencere["getir"] == [1] and pencere["basilan"] == [(0x74,)]


def test_one_getirince_baska_pencere_ondeyse_basilmaz(pencere):
    pencere["on"], pencere["getirince"] = 2, 3  # öne getirirken terminal öne geçti
    sonuc = _araclar()["tarayici_kisayolu"]("yeni_sekme")
    assert isinstance(sonuc, Hata) and "basmadım" in sonuc and pencere["basilan"] == []


def test_tustan_hemen_once_pencere_tarayici_degilse_basilmaz(pencere, monkeypatch):
    """Öndeki pencere aynı tutamak ama artık tarayıcı sayılmıyor (ör. yasak pencere oldu): basılmaz."""
    cagri = {"n": 0}

    def tarayici_mi(h):
        cagri["n"] += 1
        return cagri["n"] == 1  # ilk denetimde tarayıcı, tuştan hemen önceki ikinci denetimde değil
    monkeypatch.setattr(tr, "_tarayici_mi", tarayici_mi)
    assert isinstance(_araclar()["tarayici_kisayolu"]("geri"), Hata) and pencere["basilan"] == []


def test_tarayici_yoksa_basilmaz(pencere):
    pencere["on"], pencere["tarayicilar"], pencere["tarayici_mi"] = 2, [], set()
    assert "tarayıcı penceresi bulamadım" in _araclar()["tarayici_kisayolu"]("yenile")
    assert pencere["basilan"] == []


def test_gercek_tarayici_denetimi_yasak_pencereyi_tarayici_saymaz(monkeypatch):
    monkeypatch.setattr(tr, "_islem_adi", lambda h: {1: "chrome.exe", 2: "cmd.exe", 3: "firefox.exe"}[h])
    monkeypatch.setattr(tr.kapilar, "_pencere_bilgisi",
                        lambda h: ({1: "Chrome_WidgetWin_1", 2: "ConsoleWindowClass", 3: "MozillaWindowClass"}[h],
                                   tr._islem_adi(h)))
    assert tr._tarayici_mi(1) and tr._tarayici_mi(3) and not tr._tarayici_mi(2) and not tr._tarayici_mi(0)


# ---------------------------------------------------------------- sekmeye geç


class _Sekme:
    def __init__(self, ad):
        self.ad = ad


def test_sekmeye_gec(monkeypatch):
    secilen, getirilen = [], []
    sekmeler = [("Gelen Kutusu - Gmail", _Sekme("g")), ("Lotus - GitHub", _Sekme("l"))]
    monkeypatch.setattr(sp, "tarayici_sekmeleri", lambda: sekmeler)
    monkeypatch.setattr(sp, "_sec", lambda s: secilen.append(s.ad))
    monkeypatch.setattr(sp, "_sekme_penceresi", lambda s: 7)
    monkeypatch.setattr(tr, "_one_getir", lambda h: getirilen.append(h) or True)
    sonuc = dis_icerik.ham(_araclar()["sekmeye_gec"]("github"))
    assert sonuc == "'Lotus - GitHub' sekmesine geçildi." and secilen == ["l"] and getirilen == [7]


def test_sekme_yoksa_ve_firefox_acikken_durust(monkeypatch):
    monkeypatch.setattr(sp, "tarayici_sekmeleri", lambda: [])
    monkeypatch.setattr(tr, "_firefox_acik", lambda: False)
    assert "bulamadım" in _araclar()["sekmeye_gec"]("gmail")
    monkeypatch.setattr(tr, "_firefox_acik", lambda: True)
    sonuc = _araclar()["sekmeye_gec"]("gmail")
    assert isinstance(sonuc, Hata) and "Firefox sekmelerine geçemiyorum" in sonuc


def test_acma_cagrisi_da_http_disini_reddeder(monkeypatch):
    acilan = []
    monkeypatch.setattr(tr.webbrowser, "open", lambda a: acilan.append(a))
    with pytest.raises(ValueError):
        tr._ac("file:///C:/Windows/notepad.exe")
    tr._ac("https://ornek.com")
    assert acilan == ["https://ornek.com"]


def test_uzaktan_hata_ayiklama_portu_yok():
    from pathlib import Path
    kaynak = Path(tr.__file__).read_text(encoding="utf-8")
    assert "remote-debugging" not in kaynak and "9222" not in kaynak and "devtools" not in kaynak.lower()


# ---------------------------------------------------------------- sınıflar ve deneme modu


def test_risk_siniflari():
    assert dis_icerik.RISK["adres_ac"] == ("ic", "sistem")
    assert dis_icerik.RISK["tarayici_kisayolu"] == ("ic", "sistem")
    assert dis_icerik.RISK["sekmeye_gec"] == ("dis", "sistem")  # sekme başlıkları dış metindir
    assert tr.araclar()[0].kendi_onayi is True


def test_kirli_turda_kisayol_onay_ister(pencere):
    dis_icerik.kirlet()
    onay = SahteOnay(False)
    assert _araclar(onay)["tarayici_kisayolu"]("yenile") == dis_icerik.KIRLI_RED and pencere["basilan"] == []
    assert onay.kartlar[0][0] == "Lotus tarayıcıda bu kısayola bassın mı?"


@pytest.mark.parametrize("metin, arac, args", [
    ("youtube.com'u aç", "adres_ac", ("youtube.com",)), ("eksisozluk.com'a git", "adres_ac", ("eksisozluk.com",)),
    ("https://github.com/emirwwc sayfasını aç", "adres_ac", ("https://github.com/emirwwc",)),
    ("yeni sekme aç", "tarayici_kisayolu", ("yeni_sekme",)), ("sayfayı yenile", "tarayici_kisayolu", ("yenile",)),
    ("geri git", "tarayici_kisayolu", ("geri",)), ("ileri git", "tarayici_kisayolu", ("ileri",)),
    ("kapattığım sekmeyi geri aç", "tarayici_kisayolu", ("kapatilani_ac",)),
    ("yakınlaştır", "tarayici_kisayolu", ("yakinlastir",)),
    ("yakınlaştırmayı sıfırla", "tarayici_kisayolu", ("sifirla",)),
])
def test_deneme_modu_niyetleri(metin, arac, args):
    cagri = []
    a = dm.Anlayici({arac: lambda *x: cagri.append(x) or "Tamam."})
    assert a.cevapla(metin) == "Tamam." and cagri == [args]


@pytest.mark.parametrize("metin, niyet", [
    ("spotify aç", "uygulama"), ("not defterini aç", "uygulama"), ("önceki şarkı", "medya"),
    ("sonraki şarkıya geç", "medya"), ("3.5 kere 2", "hesap"),
])
def test_eski_niyetler_bozulmadi(metin, niyet):
    assert dm.Anlayici({}).anla(metin).ad == niyet
