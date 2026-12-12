"""lotus/kulak.py: "Lotus" uyandırma kelimesi, halüsinasyon süzgeci ve canlı altyazının işlemci tasarrufu kararları.
Mikrofon açılmaz, Whisper modeli yüklenmez: Kulak nesnesi __init__ çalıştırılmadan kurulur."""
import queue
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from lotus import durum
from lotus import kulak as km
from lotus.kulak import Kulak, halusinasyon_mu, uyandirma_ayikla

# ---------------------------------------------------------------- uyandirma_ayikla


@pytest.mark.parametrize("metin, beklenen", [
    ("Lotus, saat kaç?", "saat kaç"),
    ("Lotus saat kaç", "saat kaç"),
    ("lotus, not defterini aç.", "not defterini aç"),
    ("LOTUS MÜZİĞİ DURDUR", "MÜZİĞİ DURDUR"),
    ("Şey, Lotus, müziği aç", "müziği aç"),               # cümle ortasında
    ("Hey Lotus yarın hava nasıl olacak", "yarın hava nasıl olacak"),
    ("Lotus'a sor bakalım saat kaç", "sor bakalım saat kaç"),
    ("Lotüs ışığı kapat", "ışığı kapat"),                 # ü ile duyulma
    ("Lotos hava nasıl", "hava nasıl"),
    ("Lotus", ""),                                          # sadece ad: "" (bip çalıp dinler)
    ("Lotus.", ""),
    ("Lotus!", ""),
])
def test_uyandirma_komutu_ayiklar(metin, beklenen):
    assert uyandirma_ayikla(metin) == beklenen


def test_lotus_cumle_sonundaysa_onceki_kisim_gonderilmez():
    """Tasarım gereği (README: Gemini'ye sadece "Lotus" ile başlayan cümlenin metni gider): adın ÖNCESİ
    komut sayılmaz. "Bugün hava nasıl Lotus" -> "" (Lotus bip çalıp dinlemeye başlar, öncesi gönderilmez)."""
    assert uyandirma_ayikla("Bugün hava nasıl Lotus") == ""
    assert uyandirma_ayikla("Bugün hava nasıl Lotus?") == ""


@pytest.mark.parametrize("kelime", ["lotuz", "lodus", "lotis", "lotas", "lots", "Lodus'a"])
def test_yanlis_duyulmalar_varsayilan_toleransla_uyandirir(kelime):
    assert uyandirma_ayikla(f"{kelime} saat kaç") == "saat kaç"


@pytest.mark.parametrize("kelime", ["lodas", "loduz", "loto"])
def test_tolerans_siniri_iki_harf_farki(kelime):
    """İki harf farkı: kesin kontrolde (tolerans=1) uyandırmaz, toleranslı ön kontrolde (tolerans=2) uyandırır."""
    assert uyandirma_ayikla(f"{kelime} saat kaç", tolerans=1) is None
    assert uyandirma_ayikla(f"{kelime} saat kaç", tolerans=2) == "saat kaç"


def test_kesin_kontrolde_l_ile_baslamayan_kelime_uyandirmaz():
    """'kötüsü' (kotusu) 'lotus'a 1 harf uzak ama gerçek bir kelime: kesin kontrolde uyandırmamalı."""
    assert uyandirma_ayikla("bunun kötüsü ne biliyor musun") is None
    assert uyandirma_ayikla("kötüsü bu", tolerans=2) == "bu"  # ön kontrol bilerek toleranslı (asıl model eler)


@pytest.mark.parametrize("metin", [
    "Bugün hava çok güzel",
    "Lütfen kapıyı kapat",
    "Lokum aldım, lamba yanıyor, liste hazır",
    "lokanta kapalıydı",
    "pilot uçağı indirdi",
    "Saat kaç oldu",
])
def test_lotus_gecmeyen_cumleler_uyandirmaz(metin):
    assert uyandirma_ayikla(metin) is None


@pytest.mark.parametrize("metin", ["", "   ", ".", "!?"])
def test_bos_metin(metin):
    assert uyandirma_ayikla(metin) is None


# ---------------------------------------------------------------- halusinasyon_mu


@pytest.mark.parametrize("metin", [
    "", " ", "a",
    "Altyazı M.K.",
    "Abone olmayı unutmayın",
    "Videoyu izlediğiniz için teşekkürler",
    "teşekkürler.",
])
def test_bilinen_halusinasyonlar(metin):
    assert halusinasyon_mu(metin)


@pytest.mark.parametrize("metin", ["Lotus saat kaç", "yarın hava nasıl", "teşekkürler Lotus", "tamam"])
def test_normal_cumleler_halusinasyon_degil(metin):
    assert not halusinasyon_mu(metin)


@pytest.mark.parametrize("metin", ["İzlediğiniz için teşekkür ederim", "İZLEDİĞİNİZ İÇİN TEŞEKKÜRLER",
                                   "ALTYAZI M.K.", "ABONE OLMAYI UNUTMAYIN", "izlediginiz icin tesekkurler"])
def test_buyuk_harfli_halusinasyonlar(metin):  # eski HATA-3
    assert halusinasyon_mu(metin)


# ---------------------------------------------------------------- canlı altyazı: işlemci tasarrufu kararları


class _HemenCalisanThread:
    """threading.Thread yerine: hedefi start() anında aynı iş parçacığında çalıştırır (deterministik test)."""

    def __init__(self, target, daemon=None, **_):
        self.target = target

    def start(self):
        self.target()


@pytest.fixture
def kulak(monkeypatch):
    """Model yüklemeden, mikrofon açmadan kurulmuş Kulak. hizli_metin kaç saniyelik sese bakıldığını kaydeder."""
    k = object.__new__(Kulak)
    k.agiz = SimpleNamespace(konusuyor=threading.Event(), son_bitis=0.0)
    k.arayuz = SimpleNamespace(seviye=lambda *_: None)
    k.susturuldu = False
    k.diger_konusuyor = lambda: False
    k.kuyruk = queue.Queue()
    k.gurultu = 0.0025
    k.ara_metin = None
    k._ara_tur = 1
    k._ara_calisiyor = False
    k._genis_tur = -1
    k.altyazi_genis = lambda: False
    k.pencereler = []
    k.cevaplar = []  # sırayla döndürülecek ara metinler

    def sahte_hizli_metin(ses):
        k.pencereler.append(round(len(ses) / km.ORNEK_HIZI, 2))
        return k.cevaplar.pop(0) if k.cevaplar else "bir şeyler konuşuluyor"
    k.hizli_metin = sahte_hizli_metin
    monkeypatch.setattr(km, "threading", SimpleNamespace(Thread=_HemenCalisanThread))
    monkeypatch.setattr(durum, "oyun_modu", False)
    return k


def _ses(sn):
    return np.zeros(int(sn * km.ORNEK_HIZI), dtype=np.float32)


def test_dinlemiyorken_kisa_pencere(kulak):
    gelen = []
    kulak.ara_metin = gelen.append
    kulak.cevaplar = ["bugün hava güzel"]
    kulak._ara_baslat(_ses(10), tur=1)
    assert kulak.pencereler == [km.ARA_DAR_SN]
    assert gelen == ["bugün hava güzel"]
    assert kulak._genis_tur == -1
    assert kulak._ara_calisiyor is False  # sonraki ara metin çalışabilsin


def test_lotus_duyulunca_ayni_ses_genis_pencereyle_yeniden_cikarilir(kulak):
    gelen = []
    kulak.ara_metin = gelen.append
    kulak.cevaplar = ["Lotus yarın", "bugün de güzeldi Lotus yarın hava nasıl"]
    kulak._ara_baslat(_ses(10), tur=1)
    assert kulak.pencereler == [km.ARA_DAR_SN, km.ARA_GENIS_SN]
    assert gelen == ["bugün de güzeldi Lotus yarın hava nasıl"]  # ekrana giden: geniş pencerenin metni
    assert kulak._genis_tur == 1
    # aynı konuşma parçasının sonraki ara metinleri doğrudan geniş pencereyle
    kulak._ara_baslat(_ses(12), tur=1)
    assert kulak.pencereler[-1] == km.ARA_GENIS_SN and len(kulak.pencereler) == 3


def test_yeni_konusma_parcasi_yine_kisa_pencereyle_baslar(kulak):
    kulak.ara_metin = lambda m: None
    kulak.cevaplar = ["Lotus saat", "Lotus saat kaç"]
    kulak._ara_baslat(_ses(10), tur=1)
    kulak._ara_tur = 2
    kulak._ara_baslat(_ses(10), tur=2)
    assert kulak.pencereler[-1] == km.ARA_DAR_SN


def test_kisa_seste_yeniden_cikarma_yapilmaz(kulak):
    """Ses zaten dar pencereden kısaysa 'Lotus' duyulunca ikinci kez yazıya dökmeye gerek yok."""
    gelen = []
    kulak.ara_metin = gelen.append
    kulak.cevaplar = ["Lotus saat kaç"]
    kulak._ara_baslat(_ses(2), tur=1)
    assert kulak.pencereler == [2.0]
    assert gelen == ["Lotus saat kaç"] and kulak._genis_tur == 1


def test_takipteyken_genis_pencere(kulak):
    kulak.ara_metin = lambda m: None
    kulak.altyazi_genis = lambda: True  # Lotus dinliyor (takip süresi)
    kulak._ara_baslat(_ses(10), tur=1)
    assert kulak.pencereler == [km.ARA_GENIS_SN]


def test_eski_parcanin_gec_gelen_sonucu_gosterilmez(kulak):
    gelen = []
    kulak.ara_metin = gelen.append
    kulak._ara_tur = 5  # bu arada yeni konuşma başladı
    kulak._ara_baslat(_ses(5), tur=4)
    assert gelen == []


def test_halusinasyon_ara_metni_gosterilmez(kulak):
    gelen = []
    kulak.ara_metin = gelen.append
    kulak.cevaplar = ["Abone olmayı unutmayın"]
    kulak._ara_baslat(_ses(5), tur=1)
    assert gelen == []


def _konusma_bekle_ara_sayisi(kulak, monkeypatch) -> int:
    """3 sn konuşma + 1,2 sn sessizlik verip konusma_bekle'yi çalıştırır; kaç ara metin denendiğini döndürür."""
    monkeypatch.setattr(km, "ARA_ARALIK", 0.0)
    sayac = []
    kulak._ara_baslat = lambda ses, tur: sayac.append(tur)
    kulak.ara_metin = lambda m: None
    t = np.arange(km.BLOK) / km.ORNEK_HIZI
    yuksek = (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    for _ in range(int(3 / km.BLOK_SN)):
        kulak.kuyruk.put(yuksek)
    for _ in range(int(1.2 / km.BLOK_SN)):
        kulak.kuyruk.put(np.zeros(km.BLOK, dtype=np.float32))
    tur, ses = kulak.konusma_bekle(lambda: None)
    assert tur == "ses" and len(ses) > 2 * km.ORNEK_HIZI  # konuşma yine yakalanıyor (uyanma çalışır)
    return len(sayac)


def test_oyun_modunda_canli_altyazi_calismaz(kulak, monkeypatch):
    monkeypatch.setattr(durum, "oyun_modu", True)
    assert _konusma_bekle_ara_sayisi(kulak, monkeypatch) == 0


def test_oyun_modu_kapaliyken_canli_altyazi_calisir(kulak, monkeypatch):
    assert _konusma_bekle_ara_sayisi(kulak, monkeypatch) > 0
