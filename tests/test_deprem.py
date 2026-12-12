"""lotus/yetenekler/deprem.py: AFAD/Kandilli ayrıştırma, eşik ve mesafe, tekrar bildirmeme, iki kaynağı eşleştirme,
ilk açılış, meşgulken davranış, HUD kartının HTML olarak yorumlanmaması. İnternet yok: kaynaklar sahte veriyle."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from lotus import config, durum, kartlar
from lotus.onay import Hata
from lotus.yardimci import sistem_mesaji
from lotus.yetenekler import deprem as dm
from lotus.yetenekler.deprem import Deprem, DepremTakip

KOK = Path(__file__).resolve().parent.parent
ISTANBUL = (41.0082, 28.9784, "İstanbul")
ACILIS = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------- AFAD ayrıştırma

AFAD_ORNEK = [
    {"rms": "0.48", "eventID": "737014", "location": "Alaşehir (Manisa)", "latitude": "38.53983",
     "longitude": "28.4875", "depth": "5.5", "type": "ML", "magnitude": "4.7", "country": "Türkiye",
     "province": "Manisa", "district": "Alaşehir", "neighborhood": "Gökçeören", "date": "2026-12-12T08:24:03",
     "isEventUpdate": False, "lastUpdateDate": None},
    {"location": "Ege Denizi - [01.49 km] Karaburun (İzmir)", "latitude": "38.6", "longitude": "26.5",
     "depth": "8.01", "type": "ML", "magnitude": "2.9", "country": "Türkiye", "date": "2026-12-12T05:51:40"},
    {"location": "Khoy, West Azarbaijan (İran) - [38.38 km] Saray (Van)", "latitude": "38.67767",
     "longitude": "44.70117", "depth": "10", "type": "MW", "magnitude": "4.3", "country": "İran",
     "date": "2026-12-11T10:00:00"},
    {"location": "Akdeniz", "latitude": "35.16", "longitude": "23.71", "depth": "12", "magnitude": "4.3",
     "country": None, "date": "2026-12-11T09:00:00"},
]


def test_afad_ayristirma():
    d = dm.afad_ayristir(AFAD_ORNEK)
    assert len(d) == 4
    a = d[0]
    assert (a.enlem, a.boylam, a.buyukluk, a.derinlik, a.tur, a.kaynak) == (38.53983, 28.4875, 4.7, 5.5, "ML", "AFAD")
    assert a.zaman == datetime(2026, 12, 12, 8, 24, 3, tzinfo=timezone.utc)  # AFAD saati UTC
    assert a.yer == "Alaşehir (Manisa)" and a.turkiye
    assert d[1].yer == "Ege Denizi, Karaburun (İzmir)"  # "[01.49 km]" temizlenir
    assert not d[2].turkiye and not d[3].turkiye      # İran, ülkesiz (uzak deniz)


@pytest.mark.parametrize("bozuk", [
    None, {}, "metin", 42, [None, "x", 3],
    [{"latitude": "38", "longitude": "28", "magnitude": "4.5"}],                              # tarih yok
    [{"latitude": "38", "longitude": "28", "magnitude": "4.5", "date": "dün"}],               # tarih bozuk
    [{"longitude": "28", "magnitude": "4.5", "date": "2026-12-12T08:00:00"}],                 # enlem yok
    [{"latitude": "abc", "longitude": "28", "magnitude": "4.5", "date": "2026-12-12T08:00:00"}],
    [{"latitude": "38", "longitude": "28", "magnitude": "", "date": "2026-12-12T08:00:00"}],
    [{"latitude": "nan", "longitude": "28", "magnitude": "4", "date": "2026-12-12T08:00:00"}],
    [{"latitude": "138", "longitude": "28", "magnitude": "4", "date": "2026-12-12T08:00:00"}],  # geçersiz enlem
])
def test_afad_bozuk_veri_atlanir(bozuk):
    assert dm.afad_ayristir(bozuk) == []


def test_afad_eksik_alanlar_varsayilanla_doldurulur():
    d = dm.afad_ayristir([{"latitude": "38", "longitude": "28", "magnitude": "4,6", "date": "2026-12-12T08:00:00Z"},
                          {"bozuk": True}])
    assert len(d) == 1
    assert d[0].buyukluk == 4.6 and d[0].derinlik is None and d[0].yer == "Bilinmeyen yer" and not d[0].turkiye


# ---------------------------------------------------------------- Kandilli ayrıştırma

KANDILLI_ORNEK = """<HTML><pre>
                       BOGAZICI UNIVERSITESI KANDILLI RASATHANESI
Tarih      Saat      Enlem(N)  Boylam(E) Derinlik(km)  MD   ML   Mw    Yer                                             Çözüm Niteliği
---------- --------  --------  -------   ----------    ------------    --------------                                  --------------
2026.12.12 11:24:05  38.5402   28.4870        5.6      -.-  4.6  4.4   GOKCEOREN-ALASEHIR (MANISA)                       İlksel
2026.12.12 10:44:31  35.6728   25.1412        2.4      -.-  1.9  -.-   GIRIT ADASI (AKDENIZ)                             İlksel
2026.12.12 10:14:32  36.0440   33.3463        3.2      -.-  1.2  -.-   AYDINCIK ACIKLARI-MERSIN (AKDENIZ)                REVIZE01 (2026.12.12 10:20:11)
2026.12.12 09:00:00  38.6700   44.7000       10.0      -.-  4.0  -.-   IRAN-TURKIYE SINIR BOLGESI (IRAN)                 İlksel
2026.12.12 08:00:00  39.0000   30.0000        7.0      -.-  -.-  -.-   BUYUKLUGU YOK (KUTAHYA)                           İlksel
2026.12.12 07:00:00  39.0000   30.0000        7.0      -.-  3.1  -.-   SONU KESIK SATIR (KUTAHYA)
2026.13.45 07:00:00  39.0000   30.0000        7.0      -.-  3.1  -.-   BOZUK TARIH (KUTAHYA)                             İlksel
bozuk satır 1.2 3.4
</pre></HTML>"""


def test_kandilli_ayristirma():
    d = dm.kandilli_ayristir(KANDILLI_ORNEK)
    assert [x.yer for x in d] == ["Gokceoren-Alasehir (Manisa)", "Girit Adasi (Akdeniz)",
                                  "Aydincik Aciklari-Mersin (Akdeniz)", "Iran-Turkiye Sinir Bolgesi (Iran)",
                                  "Sonu Kesik Satir (Kutahya)"]
    a = d[0]
    assert a.zaman == datetime(2026, 12, 12, 8, 24, 5, tzinfo=timezone.utc)  # Kandilli saati UTC+3
    assert (a.enlem, a.boylam, a.derinlik, a.buyukluk, a.tur, a.kaynak) == (38.5402, 28.487, 5.6, 4.6, "ML", "Kandilli")
    assert [x.turkiye for x in d] == [True, False, True, False, True]  # Girit ve İran yabancı


def test_kandilli_buyuklugu_en_buyuk_degerden():
    satir = "2026.12.12 11:24:05  38.5402   28.4870        5.6      3.9  4.2  4.5   X (MANISA)    İlksel"
    assert dm.kandilli_ayristir(satir)[0].buyukluk == 4.5


@pytest.mark.parametrize("bozuk", ["", None, "<html>bakım çalışması</html>", "Tarih Saat Enlem\n----"])
def test_kandilli_bos_ya_da_bozuk_sayfa(bozuk):
    assert dm.kandilli_ayristir(bozuk) == []


def test_ayni_depremi_iki_kaynak_eslesir():
    afad = dm.afad_ayristir(AFAD_ORNEK)[0]
    kandilli = dm.kandilli_ayristir(KANDILLI_ORNEK)[0]
    assert abs((afad.zaman - kandilli.zaman).total_seconds()) < 3
    assert dm.ayni_deprem(afad, kandilli)


# ---------------------------------------------------------------- mesafe ve eşik


def test_uzaklik():
    assert dm.uzaklik_km(41.0082, 28.9784, 39.9334, 32.8597) == pytest.approx(350, abs=5)  # İstanbul-Ankara
    assert dm.uzaklik_km(41.0, 29.0, 41.0, 29.0) == 0


def _d(buyukluk, turkiye=True, enlem=40.0, boylam=29.0, dk=5, kaynak="AFAD"):
    return Deprem(zaman=ACILIS + timedelta(minutes=dk), enlem=enlem, boylam=boylam, buyukluk=buyukluk,
                  derinlik=7.0, yer="Test (Yer)", kaynak=kaynak, turkiye=turkiye, tur="ML")


@pytest.fixture
def esikler(monkeypatch):
    monkeypatch.setattr(config, "DEPREM_ESIK", 4.5)
    monkeypatch.setattr(config, "DEPREM_YAKIN_ESIK", 3.5)
    monkeypatch.setattr(config, "DEPREM_YAKIN_KM", 100.0)
    monkeypatch.setattr(config, "DEPREM_BILDIRIM", True)


@pytest.mark.parametrize("buyukluk, turkiye, uzaklik, beklenen", [
    (4.5, True, 800, True), (4.4, True, 800, False), (6.0, False, 800, False),   # Türkiye geneli
    (3.5, True, 99, True), (3.4, True, 50, False), (3.5, True, 101, False),      # şehre yakın
    (3.9, False, 60, True),                                                       # yakın kural ülkeden bağımsız
    (4.4, True, None, False), (4.5, True, None, True),                            # şehir konumu bilinmiyorsa
])
def test_bildirim_esigi(esikler, buyukluk, turkiye, uzaklik, beklenen):
    assert dm.bildirilmeli(_d(buyukluk, turkiye), uzaklik) is beklenen


def test_esikler_ayarlanabilir(esikler, monkeypatch):
    monkeypatch.setattr(config, "DEPREM_ESIK", 6.0)
    monkeypatch.setattr(config, "DEPREM_YAKIN_KM", 300.0)
    assert not dm.bildirilmeli(_d(5.5), 800)
    assert dm.bildirilmeli(_d(3.6), 250)


@pytest.mark.parametrize("deger, beklenen", [("4,2", 4.2), ("5.5", 5.5), ("", 4.5), ("abc", 4.5), (" 3 ", 3.0)])
def test_ondalik_ayar_okuma(monkeypatch, deger, beklenen):
    monkeypatch.setenv("DEPREM_TEST", deger)
    assert config._ondalik("DEPREM_TEST", 4.5) == beklenen


# ---------------------------------------------------------------- takip: ilk açılış, tekrar, eşleştirme, meşgul


class SahteKaynak:
    def __init__(self, ad):
        self.ad, self.liste, self.hata, self.cagri = ad, [], False, 0

    def __call__(self, saat, min_buyukluk):
        self.cagri += 1
        if self.hata:
            raise ConnectionError(f"{self.ad} kapalı")
        return list(self.liste)


@pytest.fixture
def takip(esikler, monkeypatch):
    """Sahte AFAD + Kandilli, sabit saat, İstanbul konumu; söylenenler ve kartlar kaydedilir."""
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    monkeypatch.setattr(durum, "oyun_modu", False)
    kartlar_ = []
    monkeypatch.setattr(kartlar, "_goster", lambda tur, veri: kartlar_.append((tur, veri)))
    saat = {"simdi": ACILIS}
    afad, kandilli = SahteKaynak("AFAD"), SahteKaynak("Kandilli")
    soylenen, musait, uzakta = [], {"deger": True}, {"deger": False}
    t = DepremTakip(soylenen.append, lambda: musait["deger"], kaynaklar=[("AFAD", afad), ("Kandilli", kandilli)],
                    simdi=lambda: saat["simdi"], konum=ISTANBUL, uzakta=lambda: uzakta["deger"])
    t.test = type("T", (), {"afad": afad, "kandilli": kandilli, "soylenen": soylenen, "kartlar": kartlar_,
                            "saat": saat, "musait": musait, "uzakta": uzakta})
    return t


def _ileri(t, dk):
    t.test.saat["simdi"] = ACILIS + timedelta(minutes=dk)


def test_ilk_acilista_eski_depremler_bildirilmez(takip):
    takip.test.afad.liste = [_d(6.2, dk=-30), _d(4.8, dk=-3)]
    assert takip.kontrol() == []
    assert takip.test.soylenen == [] and takip.test.kartlar == []


def test_acildiktan_sonraki_deprem_bir_kez_bildirilir(takip):
    takip.test.afad.liste = [_d(6.2, dk=-30)]
    takip.kontrol()
    yeni = _d(4.8, dk=4)
    takip.test.afad.liste = [_d(6.2, dk=-30), yeni]
    _ileri(takip, 6)
    assert takip.kontrol() == [yeni]
    assert len(takip.test.soylenen) == 1 and len(takip.test.kartlar) == 1
    for _ in range(3):  # sonraki kontrollerde aynı deprem tekrar gelir
        _ileri(takip, 8)
        assert takip.kontrol() == []
    assert len(takip.test.soylenen) == 1 and len(takip.test.kartlar) == 1


def test_ilk_kontrol_basarisiz_olsa_da_eski_depremler_bildirilmez(takip):
    takip.test.afad.hata = takip.test.kandilli.hata = True
    assert takip.kontrol() == []
    takip.test.afad.hata = takip.test.kandilli.hata = False
    takip.test.afad.liste = [_d(6.0, dk=-10)]
    _ileri(takip, 4)
    assert takip.kontrol() == [] and takip.test.soylenen == []


def test_afad_kapaliysa_kandilli_kullanilir_ve_ayni_deprem_tekrar_bildirilmez(takip):
    takip.test.afad.hata = True
    k = _d(4.9, dk=3, kaynak="Kandilli")
    takip.test.kandilli.liste = [k]
    _ileri(takip, 5)
    assert takip.kontrol() == [k]
    assert takip.test.soylenen[0].startswith("Kandilli'ye göre 4,9 büyüklüğünde deprem")
    # AFAD geri geldi; aynı depremi biraz farklı veriyor (70 sn sonra, ~15 km öte, 5.0)
    takip.test.afad.hata = False
    a = Deprem(zaman=k.zaman + timedelta(seconds=70), enlem=k.enlem + 0.13, boylam=k.boylam, buyukluk=5.0,
               derinlik=9.0, yer="AFAD yeri", kaynak="AFAD", turkiye=True)
    assert dm.uzaklik_km(k.enlem, k.boylam, a.enlem, a.boylam) == pytest.approx(14.5, abs=1)
    takip.test.afad.liste = [a]
    _ileri(takip, 7)
    assert takip.kontrol() == [] and len(takip.test.soylenen) == 1
    assert takip.kayitlar[0]["d"].kaynak == "AFAD"  # kayıt resmî kaynakla güncellendi


@pytest.mark.parametrize("saniye, km, ayni", [(119, 29, True), (-119, 0, True), (121, 0, False), (0, 31, False)])
def test_eslestirme_siniri(saniye, km, ayni):
    a = _d(4.6)
    b = Deprem(zaman=a.zaman + timedelta(seconds=saniye), enlem=a.enlem + km / 111.2, boylam=a.boylam,
               buyukluk=4.7, derinlik=None, yer="", kaynak="Kandilli", turkiye=True)
    assert dm.ayni_deprem(a, b) is ayni


def test_iki_kaynaktan_ayri_depremler_ayri_bildirilir(takip):
    takip.test.afad.liste = [_d(4.8, dk=2), _d(4.9, dk=2, enlem=37.0, boylam=36.0)]  # aynı an, 400+ km uzak
    _ileri(takip, 4)
    assert len(takip.kontrol()) == 2


def test_buyuklugu_sonradan_duzeltilen_deprem_bildirilir(takip):
    takip.test.afad.liste = [_d(4.3, dk=2)]
    _ileri(takip, 3)
    assert takip.kontrol() == []
    takip.test.afad.liste = [_d(4.6, dk=2)]
    _ileri(takip, 5)
    assert len(takip.kontrol()) == 1
    takip.test.afad.liste = [_d(4.7, dk=2)]
    _ileri(takip, 7)
    assert takip.kontrol() == []


def test_cok_gec_gelen_deprem_bildirilmez(takip):
    takip.test.afad.liste = [_d(5.5, dk=1)]
    _ileri(takip, 70)
    assert takip.kontrol() == []


def test_yakin_kucuk_deprem_bildirilir_uzak_kucuk_bildirilmez(takip):
    takip.test.afad.liste = [_d(3.6, enlem=40.9, boylam=29.3, dk=1), _d(3.6, enlem=38.0, boylam=38.0, dk=1)]
    _ileri(takip, 3)
    bildirilen = takip.kontrol()
    assert len(bildirilen) == 1 and bildirilen[0].enlem == 40.9


# ---- meşgulken


@pytest.mark.parametrize("oyun, musait", [(True, True), (False, False), (True, False)])
def test_mesgulken_kucuk_deprem_sadece_kart(takip, monkeypatch, oyun, musait):
    monkeypatch.setattr(durum, "oyun_modu", oyun)
    takip.test.musait["deger"] = musait
    takip.test.afad.liste = [_d(4.9, dk=1)]
    _ileri(takip, 3)
    assert len(takip.kontrol()) == 1
    assert takip.test.soylenen == []
    assert [t for t, _ in takip.test.kartlar] == ["deprem"]


@pytest.mark.parametrize("oyun, musait", [(True, True), (False, False)])
def test_mesgulken_bile_buyuk_deprem_sesli_soylenir(takip, monkeypatch, oyun, musait):
    monkeypatch.setattr(durum, "oyun_modu", oyun)
    takip.test.musait["deger"] = musait
    takip.test.afad.liste = [_d(5.0, dk=1)]
    _ileri(takip, 3)
    takip.kontrol()
    assert len(takip.test.soylenen) == 1 and len(takip.test.kartlar) == 1


def test_bilgisayar_basinda_degilken_kucuk_deprem_sadece_kart(takip):
    takip.test.uzakta["deger"] = True
    takip.test.afad.liste = [_d(4.9, dk=1)]
    _ileri(takip, 3)
    assert len(takip.kontrol()) == 1
    assert takip.test.soylenen == [] and [t for t, _ in takip.test.kartlar] == ["deprem"]


def test_bilgisayar_basinda_degilken_buyuk_deprem_sesli_soylenir(takip):
    takip.test.uzakta["deger"] = True
    takip.test.afad.liste = [_d(5.0, dk=1)]
    _ileri(takip, 3)
    takip.kontrol()
    assert len(takip.test.soylenen) == 1 and len(takip.test.kartlar) == 1


def test_uzakta_varsayilani_takilmanin_bosta_suresini_kullanir(monkeypatch):
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    t = DepremTakip(lambda m: None, kaynaklar=[], konum=ISTANBUL)
    monkeypatch.setattr(dm, "bosta_saniye", lambda: 121)
    assert t.uzakta()
    monkeypatch.setattr(dm, "bosta_saniye", lambda: 30)
    assert not t.uzakta()


def test_bos_iken_kucuk_deprem_de_sesli_soylenir(takip):
    takip.test.afad.liste = [_d(4.6, dk=1)]
    _ileri(takip, 3)
    takip.kontrol()
    assert len(takip.test.soylenen) == 1


def test_bildirim_kapaliysa_arka_plan_baslamaz(takip, monkeypatch):
    monkeypatch.setattr(config, "DEPREM_BILDIRIM", False)

    def baslatilmamali(*a, **k):
        raise AssertionError("DEPREM_BILDIRIM=0 iken iş parçacığı başlatıldı")
    monkeypatch.setattr(dm.threading, "Thread", baslatilmamali)
    takip.basla()


# ---- sesli bildirim metni ve tonu


def test_bildirim_metni_ve_sistem_mesaji(takip):
    takip.test.afad.liste = [_d(4.8, dk=1)]
    _ileri(takip, 3)
    takip.kontrol()
    metin = takip.test.soylenen[0]
    assert metin.startswith("4,8 büyüklüğünde deprem, Test (Yer), saat 15:01, derinlik 7 km, İstanbul şehrine")
    assert "AFAD" not in metin and "Kaynak" not in metin  # AFAD'dan gelende kaynak söylenmez
    mesaj = sistem_mesaji(("deprem", metin))
    assert metin in mesaj and "sakin" in mesaj and "panik" in mesaj
    assert "şaka" in mesaj and "Kişilik modun ne olursa olsun" in mesaj
    assert "esprili" not in mesaj  # takılma mesajının neşeli kalıbı kullanılmıyor


def test_seste_saka_yasagi_kisilik_talimatina_eklenir(takip):
    assert dm.talimat in durum.ek_talimatlar
    assert "şaka" in dm.talimat() and "erken uyarı değildir" in dm.talimat()
    DepremTakip(lambda m: None, kaynaklar=[], konum=ISTANBUL)
    assert durum.ek_talimatlar.count(dm.talimat) == 1  # iki kez eklenmez


def test_kaynak_sadece_kandilliden_geldiyse_belirtilir(takip):
    takip.test.afad.hata = True
    takip.test.kandilli.liste = [_d(4.8, dk=1, kaynak="Kandilli")]
    _ileri(takip, 3)
    takip.kontrol()
    assert takip.test.soylenen[0].startswith("Kandilli'ye göre 4,8 büyüklüğünde deprem")
    assert takip.test.kartlar[0][1]["kaynak"] == "Kandilli"
    # AFAD'dan gelen başka bir deprem: ne seste ne kartta kaynak
    takip.test.afad.hata = False
    takip.test.afad.liste = [_d(4.7, dk=4, enlem=37.0, boylam=36.0)]
    _ileri(takip, 6)
    takip.kontrol()
    assert takip.test.soylenen[1].startswith("4,7 büyüklüğünde deprem") and "Kandilli" not in takip.test.soylenen[1]
    assert takip.test.kartlar[1][1]["kaynak"] == ""


def test_deprem_kartinda_kaynak_sadece_doluysa_yazilir():
    kod = _deprem_cizici()
    assert "v.kaynak ? yap('span', null, String(v.kaynak) + \"'ye göre\") : null" in kod


# ---------------------------------------------------------------- son_depremler aracı


def test_son_depremler_araci(takip):
    arac = takip.araclar()[0]
    assert arac.__name__ == "son_depremler"
    simdi = datetime.now(timezone.utc)
    takip.test.afad.liste = [
        Deprem(simdi - timedelta(minutes=10), 40.9, 29.3, 3.2, 6.0, "Yakın (İstanbul)", "AFAD", True, "ML"),
        Deprem(simdi - timedelta(hours=2), 38.5, 28.4, 4.7, 5.5, "Alaşehir (Manisa)", "AFAD", True, "ML"),
        Deprem(simdi - timedelta(hours=3), 38.5, 28.4, 2.1, 5.5, "Küçük (Manisa)", "AFAD", True, "ML"),
    ]
    cevap = arac(24, 3)
    satirlar = cevap.splitlines()
    assert "kaynak AFAD" in satirlar[0] and len(satirlar) == 3
    assert "Yakın (İstanbul)" in satirlar[1] and "Alaşehir" in satirlar[2]  # en yeni önce
    assert "Küçük" not in cevap  # büyüklük süzgeci
    assert "İstanbul şehrine" in satirlar[1]
    assert takip.test.kartlar[-1][1]["yer"] == "Alaşehir (Manisa)"  # kartta en büyüğü


def test_son_depremler_bos_ve_ulasilamaz(takip):
    arac = takip.araclar()[0]
    assert "deprem kaydı yok" in arac(1, 4.5)
    takip.test.afad.hata = takip.test.kandilli.hata = True
    assert isinstance(arac(1, 4.5), Hata)


def test_son_depremler_sinirlari(takip):
    arac = takip.araclar()[0]
    assert "Son 168 saatte" in arac(10000, 3) and "Son 1 saatte" in arac(0, 3)


# ---------------------------------------------------------------- HUD kartı: dış metin HTML olarak yorumlanmaz

ZARARLI = '<img src=x onerror="alert(1)"><script>alert(2)</script>"); lotus.durum("hata'


def test_kart_verisi_metni_oldugu_gibi_tasir():
    d = Deprem(ACILIS, 40.0, 29.0, 4.8, 7.0, ZARARLI, "AFAD", True, "ML")
    v = dm.kart_verisi(d, 123.4, ZARARLI)
    assert v["yer"] == ZARARLI and v["sehir"] == ZARARLI  # Python tarafı HTML üretmez, kaçış da yapmaz
    assert v == {"buyukluk": 4.8, "tur": "ML", "yer": ZARARLI, "saat": "15:00", "tarih": "10.03.2026",
                 "derinlik": 7.0, "uzaklik": 123, "sehir": ZARARLI, "kaynak": ""}


def test_hud_cagrisi_metni_js_dizesinin_disina_tasirmaz():
    from lotus.arayuz import HudArayuz
    hud = object.__new__(HudArayuz)  # pencere açılmaz
    kodlar = []
    hud._js = kodlar.append
    veri = dm.kart_verisi(Deprem(ACILIS, 40.0, 29.0, 4.8, 7.0, ZARARLI, "AFAD", True, "ML"), 10, "İstanbul")
    hud.kart("deprem", veri)
    m = re.fullmatch(r'lotus\.kart\("deprem", (.*)\)', kodlar[0], re.S)
    assert m and json.loads(m.group(1)) == veri  # tek bir JSON değeri: kod enjekte edilemez


def _deprem_cizici() -> str:
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    m = re.search(r"\n  deprem\(v\) \{\n(.*?)\n  \},\n", html, re.S)
    assert m, "KARTLAR.deprem bulunamadı"
    return m.group(1)


def test_deprem_karti_sadece_duz_metin_dugumu_kullanir():
    kod = _deprem_cizici()
    for yasak in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "Function(",
                  "setAttribute", "srcdoc", "href", ".src"):
        assert yasak not in kod, yasak
    assert "yap(" in kod
    # dış kaynaklı alanlar sadece yap()'ın metin argümanı olarak (String(...) ya da şablon içinde) kullanılır
    for alan in ("v.yer", "v.kaynak", "v.sehir", "v.tur"):
        assert alan in kod


def test_hud_genelinde_html_ekleme_yok():
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    betik = html[html.index("<script>"):]
    for yasak in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert yasak not in betik
    # yap(): string/sayı içerik document.createTextNode ile eklenir
    assert "document.createTextNode(String(c))" in betik
