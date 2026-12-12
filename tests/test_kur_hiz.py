"""TCMB gecikmesi: arka planda indirme, en fazla ~4 sn bekleme, hatadan sonra 30 dk deneme yok, tek httpx.Client.
İnternetsiz: TCMB ve Avrupa Merkez Bankası cevapları sahte."""
import threading
import time
from datetime import date, datetime, timedelta

import httpx
import pytest

from lotus.yetenekler import internet, tcmb as tm
from test_kur import CUMA, CUMARTESI, Cevap, Saat, SahteTcmb, xml

CUMA_16 = datetime(2026, 12, 11, 16, 0)
CUMA_SABAH = datetime(2026, 12, 11, 9, 0)


def tcmb(tmp_path, get, simdi=CUMA_16, saat=None):
    return tm.Tcmb(klasor=tmp_path / "kur_arsivi", get=get, simdi=lambda: simdi, saat=saat or Saat())


class Yavas(SahteTcmb):
    """TLS el sıkışması gibi takılan TCMB: `birak` olayı gelene kadar cevap vermez."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.birak = threading.Event()

    def __call__(self, adres, **k):
        self.birak.wait(10)
        return super().__call__(adres, **k)


@pytest.fixture
def kur(monkeypatch, tmp_path):
    """kur_bilgisi aracı + ECB isteklerinin kaydı."""
    monkeypatch.setattr(internet.genai, "Client", lambda *a, **k: None)
    ecb = []

    def frankfurter(adres, params=None, **k):
        ecb.append(params)
        return Cevap(200, veri={"date": "2026-12-11", "rates": {params["symbols"]: 55.30}})
    monkeypatch.setattr(internet.httpx, "get", frankfurter)

    def kur_(t):
        return {f.__name__: f for f in internet.araclar(tcmb=t)}["kur_bilgisi"]
    kur_.ecb = ecb
    return kur_


# ---------------------------------------------------------------- yayım takvimi


@pytest.mark.parametrize("simdi, beklenen", [
    (datetime(2026, 12, 11, 16, 0), date(2026, 12, 11)),   # cuma, yayımdan sonra
    (datetime(2026, 12, 11, 9, 0), date(2026, 12, 10)),    # cuma sabahı: perşembe
    (datetime(2026, 12, 12, 12, 0), date(2026, 12, 11)),   # cumartesi: cuma
    (datetime(2026, 12, 14, 1, 25), date(2026, 12, 11)),   # pazartesi gecesi: cuma
    (datetime(2026, 12, 14, 15, 45), date(2026, 12, 14))])
def test_beklenen_bulten_tarihi(simdi, beklenen):
    assert tm.beklenen_bulten_tarihi(simdi) == beklenen


@pytest.mark.parametrize("simdi, sonraki", [
    (datetime(2026, 12, 11, 9, 0), datetime(2026, 12, 11, 15, 45)),
    (datetime(2026, 12, 11, 16, 0), datetime(2026, 12, 14, 15, 45)),
    (datetime(2026, 12, 13, 10, 0), datetime(2026, 12, 14, 15, 45))])
def test_sonraki_yayim(simdi, sonraki):
    assert tm.sonraki_yayim(simdi) == sonraki


# ---------------------------------------------------------------- arka planda indirme


def test_acilista_arka_planda_indirilir_kullanici_tcmb_yi_beklemez(tmp_path, kur):
    sahte = SahteTcmb(CUMA, gunler=[CUMA - timedelta(days=i) for i in range(1, 15)])
    t = tcmb(tmp_path, sahte)
    t.arka_plan_adimi()  # Lotus açılınca arka planda
    assert sahte.istekler[0] == tm.BUGUN_ADRESI and len(sahte.istekler) >= 7  # bugün + grafik arşivi
    sahte.istekler.clear()
    bas = time.perf_counter()
    sonuc = kur(t)("dolar", "TL")
    assert sahte.istekler == [] and time.perf_counter() - bas < 0.5  # önbellekten
    assert sonuc.startswith("1 USD = 51,1107 TRY") and kur.ecb == []


def test_arka_plan_adimi_sonraki_yayima_kadar_uyur(tmp_path):
    sahte = SahteTcmb(CUMA)
    t = tcmb(tmp_path, sahte, simdi=CUMA_16)
    assert t.arka_plan_adimi() == 3600  # güncel: pazartesi 15:45'e kadar (en fazla 1 saatlik adımlarla)
    once = len(sahte.istekler)
    t.arka_plan_adimi()
    assert sahte.istekler[once:] == []  # güncelken hiç istek yok


def test_is_gunu_yayimdan_sonra_yeni_kur_indirilir(tmp_path):
    """Sabah perşembenin kuru güncel; 15:45'ten sonra cumanın kuru beklenir ve arka planda indirilir."""
    simdi = [datetime(2026, 12, 11, 9, 0)]
    sahte = SahteTcmb(date(2026, 12, 10))
    t = tm.Tcmb(klasor=tmp_path / "k", get=sahte, simdi=lambda: simdi[0], saat=Saat())
    t.arka_plan_adimi()
    assert t.en_yeni().tarih == date(2026, 12, 10)
    ilk = len(sahte.istekler)
    sure = t.arka_plan_adimi()
    assert sahte.istekler[ilk:] == [] and sure <= 3600
    simdi[0] = datetime(2026, 12, 11, 15, 50)
    sahte.bugun_bulteni = CUMA
    sahte.gunler.add(CUMA)
    t.arka_plan_adimi()
    assert t.en_yeni().tarih == CUMA


def test_hafta_sonu_ve_sabah_istek_atilmaz(tmp_path):
    sahte = SahteTcmb(CUMA)
    t = tcmb(tmp_path, sahte, simdi=datetime(2026, 12, 11, 16, 0))
    t.son_bulten()
    for simdi in (datetime(2026, 12, 12, 10, 0), datetime(2026, 12, 13, 22, 0), datetime(2026, 12, 14, 1, 28)):
        t._simdi = lambda s=simdi: s
        t._bugun = lambda s=simdi: s.date()
        n = len(sahte.istekler)
        assert t.son_bulten().tarih == CUMA and len(sahte.istekler) == n


def test_arka_planda_baslat_bir_kez_calisir_ve_durur(tmp_path):
    sahte = SahteTcmb(CUMA)
    t = tcmb(tmp_path, sahte)
    t.arka_planda_baslat()
    t.arka_planda_baslat()  # ikinci çağrı yeni iş parçacığı açmaz
    for _ in range(100):
        if t.en_yeni() is not None:
            break
        time.sleep(0.02)
    t.kapat()
    assert t.en_yeni().tarih == CUMA
    assert sum(1 for th in threading.enumerate() if th.name == "tcmb-arka-plan") <= 1


# ---------------------------------------------------------------- en fazla ~4 sn bekleme


def test_kullanici_en_fazla_4_sn_bekler():
    assert tm.KULLANICI_BEKLEME == 4.0


def test_tcmb_yavassa_kullanici_beklemez_ecb_ye_duser_indirme_arkada_biter(tmp_path, kur, monkeypatch):
    monkeypatch.setattr(tm, "KULLANICI_BEKLEME", 0.2)
    yavas = Yavas(CUMA)
    t = tcmb(tmp_path, yavas)
    arac = kur(t)
    bas = time.perf_counter()
    sonuc = arac("dolar", "TL")
    assert time.perf_counter() - bas < 1.5
    assert "Avrupa Merkez Bankası" in sonuc and "ulaşılamadı" in sonuc
    yavas.birak.set()  # TCMB sonunda cevap verdi: indirme arkada bitti, önbelleğe yazdı
    for _ in range(100):
        if t.en_yeni() is not None:
            break
        time.sleep(0.02)
    n = len(kur.ecb)
    assert arac("dolar", "TL").startswith("1 USD = 51,1107 TRY") and len(kur.ecb) == n


def test_ayni_anda_iki_soru_tek_indirme(tmp_path):
    yavas = Yavas(CUMA)
    t = tcmb(tmp_path, yavas)
    sonuclar = []
    isler = [threading.Thread(target=lambda: sonuclar.append(t.son_bulten(bekle=5))) for _ in range(3)]
    for i in isler:
        i.start()
    time.sleep(0.1)
    yavas.birak.set()
    for i in isler:
        i.join(5)
    assert len(sonuclar) == 3 and yavas.istekler == [tm.BUGUN_ADRESI]


# ---------------------------------------------------------------- başarısızlıkta 30 dk deneme yok


def test_tcmb_basarisizsa_30_dk_hic_denenmez(tmp_path, kur):
    saat = Saat()
    sahte = SahteTcmb(CUMA, hata=httpx.ConnectTimeout("zaman aşımı"))
    t = tcmb(tmp_path, sahte, saat=saat)
    arac = kur(t)
    assert "Avrupa Merkez Bankası" in arac("dolar", "TL") and len(sahte.istekler) == 1
    saat.t += 25 * 60
    bas = time.perf_counter()
    assert "Avrupa Merkez Bankası" in arac("euro", "TL")
    assert len(sahte.istekler) == 1 and time.perf_counter() - bas < 0.5  # TCMB hiç denenmedi, bekleme yok
    assert t.arka_plan_adimi() == pytest.approx(5 * 60, abs=1)  # arka plan da kalan süreyi bekler
    assert len(sahte.istekler) == 1
    saat.t += 6 * 60
    sahte.hata = None
    assert arac("dolar", "TL").startswith("1 USD = 51,1107 TRY") and len(sahte.istekler) == 2


def test_beklemedeyken_grafik_arsivi_de_istenmez_tatil_yazilmaz(tmp_path):
    sahte = SahteTcmb(CUMA, hata=httpx.ConnectTimeout("x"))
    t = tcmb(tmp_path, sahte)
    with pytest.raises(tm.TcmbHatasi):
        t.son_bulten()
    assert t.gun(date(2026, 12, 10)) is None and len(sahte.istekler) == 1
    assert not (tmp_path / "kur_arsivi" / "2026-12-10.json").exists()


def test_ulasilamazken_yakin_tarihli_onbellek_kuru_tarihiyle_verilir(tmp_path, kur):
    """Cuma 16:00, cumanın kuru beklenir; TCMB'ye ulaşılamıyor ama perşembenin kuru önbellekte: o verilir."""
    t = tcmb(tmp_path, SahteTcmb(date(2026, 12, 10)), simdi=datetime(2026, 12, 10, 16, 0))
    t.son_bulten()  # perşembe önbellekte
    t2 = tcmb(tmp_path, SahteTcmb(CUMA, hata=httpx.ConnectTimeout("x")), simdi=CUMA_16)
    sonuc = kur(t2)("dolar", "TL")
    assert sonuc.startswith("1 USD = 51,1107 TRY") and kur.ecb == []
    assert "ulaşılamadı" in sonuc and "perşembe günkü (10.12.2026) Merkez Bankası kuruna göre" in sonuc
    assert "yayımlanmış kur yok" not in sonuc  # yayımlandı ama ulaşılamadı: yanlış gerekçe söylenmesin


def test_ulasilamazken_onbellek_cok_eskiyse_avrupa_merkez_bankasi(tmp_path, kur):
    eski = date(2026, 12, 1)
    t = tcmb(tmp_path, SahteTcmb(eski), simdi=datetime(2026, 12, 1, 16, 0))
    t.son_bulten()
    t2 = tcmb(tmp_path, SahteTcmb(CUMA, hata=httpx.ConnectTimeout("x")), simdi=CUMA_16)
    sonuc = kur(t2)("dolar", "TL")
    assert "Avrupa Merkez Bankası" in sonuc and kur.ecb


def test_bozuk_cevap_da_basarisizlik_sayilir(tmp_path):
    class Bozuk(SahteTcmb):
        def __call__(self, adres, **k):
            self.istekler.append(adres)
            return Cevap(200, b"<html>bakim</html>")
    b = Bozuk(CUMA)
    t = tcmb(tmp_path, b)
    with pytest.raises(tm.TcmbHatasi):
        t.son_bulten()
    with pytest.raises(tm.TcmbHatasi):
        t.son_bulten()
    assert len(b.istekler) == 1 and t.beklemede()


# ---------------------------------------------------------------- tek httpx.Client


def test_tek_httpx_client_yeniden_kullanilir(tmp_path, monkeypatch):
    olusturulan = []

    class SahteIstemci:
        def __init__(self, **k):
            self.ayar, self.istekler, self.kapali = k, [], False
            olusturulan.append(self)

        def get(self, adres, **k):
            self.istekler.append(adres)
            if adres == tm.BUGUN_ADRESI:
                return Cevap(200, xml(CUMA))
            return Cevap(200, xml(date(2026, 12, 10)) if "10122026" in adres else xml(CUMA - timedelta(days=30)))

        def close(self):
            self.kapali = True
    monkeypatch.setattr(tm.httpx, "Client", SahteIstemci)
    t = tm.Tcmb(klasor=tmp_path / "k", simdi=lambda: CUMA_16, saat=Saat())
    t.son_bulten()
    t.gun(date(2026, 12, 10))
    t.gun(date(2026, 12, 9))
    assert len(olusturulan) == 1 and len(olusturulan[0].istekler) == 3
    assert olusturulan[0].ayar["follow_redirects"] is True and "User-Agent" in olusturulan[0].ayar["headers"]
    t.kapat()
    assert olusturulan[0].kapali


def test_main_arka_plan_indirmesini_baslatir():
    from pathlib import Path
    kaynak = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    assert kaynak.count("internet.TCMB.arka_planda_baslat()") == 2  # HUD ve yazı modu
