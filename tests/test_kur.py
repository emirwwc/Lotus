"""Döviz kurları: TCMB ana kaynak, Avrupa Merkez Bankası (frankfurter) yedek. İnternetsiz, sahte cevaplarla."""
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from lotus import kartlar
from lotus.yetenekler import internet, tcmb as tm

KOK = Path(__file__).resolve().parent.parent


def xml(tarih: date, kurlar=None) -> bytes:
    """TCMB biçiminde sahte bülten (gerçek today.xml ile aynı yapı). kurlar: kod -> (birim, fb, fs, bb, bs)."""
    kurlar = kurlar if kurlar is not None else {
        "USD": ("1", "51.0188", "51.1107", "50.9830", "51.1873"),
        "EUR": ("1", "55.1968", "55.2962", "55.1581", "55.3792"),
        "JPY": ("100", "31.5666", "31.7757", "31.4498", "31.8964"),
        "CNY": ("1", "7.5969", "7.6963", "", ""),
    }
    govde = "".join(
        f'<Currency CrossOrder="0" Kod="{k}" CurrencyCode="{k}"><Unit>{u}</Unit><Isim>X</Isim>'
        f"<ForexBuying>{fb}</ForexBuying><ForexSelling>{fs}</ForexSelling>"
        + (f"<BanknoteBuying>{bb}</BanknoteBuying>" if bb else "<BanknoteBuying/>")
        + (f"<BanknoteSelling>{bs}</BanknoteSelling>" if bs else "<BanknoteSelling/>")
        + "<CrossRateUSD/><CrossRateOther/></Currency>"
        for k, (u, fb, fs, bb, bs) in kurlar.items())
    return (f'<?xml version="1.0" encoding="UTF-8"?><?xml-stylesheet type="text/xsl" href="isokur.xsl"?>'
            f'<Tarih_Date Tarih="{tarih:%d.%m.%Y}" Date="{tarih:%m/%d/%Y}" Bulten_No="2026/1">{govde}'
            f"</Tarih_Date>").encode("utf-8")


class Cevap:
    def __init__(self, kod, icerik=b"", veri=None):
        self.status_code, self.content, self._veri = kod, icerik, veri

    def json(self):
        return self._veri


class SahteTcmb:
    """URL -> cevap. Bilinmeyen arşiv günü 404 (tatil). İstenen adresler kaydedilir."""

    def __init__(self, bugun_bulteni: date, gunler=(), tatiller=(), kurlar=None, hata=None):
        self.bugun_bulteni, self.kurlar, self.hata = bugun_bulteni, kurlar, hata
        self.gunler = set(gunler) | {bugun_bulteni}
        self.tatiller = set(tatiller)
        self.istekler = []

    def __call__(self, adres, **k):
        self.istekler.append(adres)
        if self.hata:
            raise self.hata
        if adres == tm.BUGUN_ADRESI:
            return Cevap(200, xml(self.bugun_bulteni, self.kurlar))
        g = re.search(r"/(\d{2})(\d{2})(\d{4})\.xml$", adres)
        gun = date(int(g[3]), int(g[2]), int(g[1]))
        if gun in self.gunler and gun not in self.tatiller:
            return Cevap(200, xml(gun, self.kurlar))
        return Cevap(404, b"<html>404</html>")


class Saat:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


CUMA = date(2026, 12, 11)
CUMARTESI = date(2026, 12, 12)


def yap_tcmb(tmp_path, sahte, bugun, saat=None):
    return tm.Tcmb(klasor=tmp_path / "kur_arsivi", get=sahte, bugun=lambda: bugun, saat=saat or Saat())


@pytest.fixture
def kur_araci(monkeypatch, tmp_path):
    """kur_bilgisi aracını sahte TCMB ile kurar; ECB (frankfurter) isteklerini de yakalar."""
    monkeypatch.setattr(internet.genai, "Client", lambda *a, **k: None)
    ecb = []

    def frankfurter(adres, params=None, **k):
        ecb.append((adres, params))
        return Cevap(200, veri={"date": "2026-12-11", "rates": {params["symbols"]: 1.0832}})
    monkeypatch.setattr(internet.httpx, "get", frankfurter)

    def kur(sahte, bugun):
        t = yap_tcmb(tmp_path, sahte, bugun)
        arac = {f.__name__: f for f in internet.araclar(tcmb=t)}["kur_bilgisi"]
        return arac, t
    kur.ecb = ecb
    return kur


# ---------------------------------------------------------------- ayrıştırma


def test_tcmb_ayristirma_ve_100_birimlik_para_birimi():
    b = tm.ayristir(xml(CUMA))
    assert b.tarih == CUMA and set(b.kurlar) == {"USD", "EUR", "JPY", "CNY"}
    assert b.kurlar["JPY"]["birim"] == 100
    assert b.deger("JPY") == pytest.approx(31.7757 / 100)  # 1 yen, birim alanına göre
    assert b.deger("USD") == pytest.approx(51.1107)
    assert b.deger("USD", "doviz_alis") == pytest.approx(51.0188)
    assert b.deger("USD", "efektif_satis") == pytest.approx(51.1873)
    assert b.deger("CNY", "efektif_satis") is None  # TCMB CNY için efektif kur yayımlamıyor
    assert b.deger("GBP") is None


def test_tcmb_bozuk_ve_eksik_alanlar_atlanir():
    b = tm.ayristir(xml(CUMA, {
        "USD": ("1", "51.0188", "51.1107", "", ""),
        "XDR": ("1", "68.1871", "", "", ""),        # gerçek veride de satış alanı boş
        "BOZ": ("abc", "1", "2", "", ""),           # birim bozuk -> atlanır
        "SIF": ("0", "1", "2", "", ""),             # birim 0 -> atlanır
        "YAZ": ("1", "x", "y,z", "", ""),           # sayılar bozuk -> hiç değeri yok, atlanır
        "VIR": ("1", "7,5", "7,6", "", ""),         # virgüllü ondalık da okunur
    }))
    assert set(b.kurlar) == {"USD", "XDR", "VIR"}
    assert b.deger("XDR") is None and b.deger("XDR", "doviz_alis") == pytest.approx(68.1871)
    assert b.deger("VIR") == pytest.approx(7.6)


@pytest.mark.parametrize("ham", [b"<html>hata</html>", b"bozuk<", b'<Tarih_Date Tarih="31.02.2026"></Tarih_Date>',
                                 b'<Tarih_Date Tarih="11.12.2026"></Tarih_Date>'])
def test_tcmb_bozuk_cevap_hata_verir(ham):
    with pytest.raises(tm.TcmbHatasi):
        tm.ayristir(ham)


def test_gercek_adres_bicimleri():
    assert tm.BUGUN_ADRESI == "https://www.tcmb.gov.tr/kurlar/today.xml"
    assert tm.arsiv_adresi(date(2026, 12, 1)) == "https://www.tcmb.gov.tr/kurlar/202612/01122026.xml"


# ---------------------------------------------------------------- tür seçimi


@pytest.mark.parametrize("metin, tur", [
    ("", "doviz_satis"), ("satış", "doviz_satis"), ("alış", "doviz_alis"), ("ALIŞ", "doviz_alis"),
    ("efektif", "efektif_satis"), ("efektif satış", "efektif_satis"), ("efektif alış", "efektif_alis"),
    ("banknot", "efektif_satis"), ("banknot alış", "efektif_alis")])
def test_kur_turu_secimi(metin, tur):
    assert tm.tur_sec(metin) == tur


@pytest.mark.parametrize("tur, beklenen", [("satış", "51,1107"), ("alış", "51,0188"), ("efektif", "51,1873"),
                                            ("efektif alış", "50,9830"), ("banknot", "51,1873")])
def test_alis_satis_efektif_degeri(kur_araci, tur, beklenen):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMA)
    sonuc = arac("dolar", "TL", tur)
    assert sonuc.startswith(f"1 USD = {beklenen} TRY") and "TCMB" in sonuc
    assert kur_araci.ecb == []


def test_varsayilan_doviz_satis_ve_yen_100_birim(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMA)
    sonuc = arac("yen", "TL")
    assert "1 JPY = 0,317757 TRY" in sonuc and "(100 JPY = 31,7757 TRY)" in sonuc and "döviz satış" in sonuc


def test_tl_den_dovize_ters_kur(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMA)
    assert arac("TL", "dolar").startswith(f"1 TRY = {1 / 51.1107:.6f}".replace(".", ","))


def test_efektif_kuru_olmayan_para_biriminde_doviz_kuru_ve_not(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMA)
    sonuc = arac("yuan", "TL", "efektif")
    assert sonuc.startswith("1 CNY = 7,6963 TRY") and "efektif (banknot) kur yayımlamıyor" in sonuc


# ---------------------------------------------------------------- tarih dürüstlüğü


def test_bugunun_kuruysa_tarih_soylenmez_ama_anlik_degil_notu_var(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMA)
    sonuc = arac("euro", "TL")
    assert "günkü" not in sonuc and "tarihli" not in sonuc and "yayımlanmış kur yok" not in sonuc
    assert "anlık piyasa kuru değildir" in sonuc


def test_hafta_sonu_cuma_gunku_kur_soylenir(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMARTESI)  # cumartesi: today.xml cumayı verir
    sonuc = arac("dolar", "TL")
    assert "cuma günkü (11.12.2026) Merkez Bankası kuruna göre" in sonuc
    assert "1 USD = 51,1107 TRY" in sonuc


def test_tatil_ve_sabah_saatlerinde_son_is_gunu(kur_araci):
    """Salı sabahı, pazartesi tatil: today.xml hâlâ cumanın bültenini verir."""
    arac, _ = kur_araci(SahteTcmb(date(2026, 12, 4)), date(2026, 12, 8))
    assert "cuma günkü (04.12.2026) Merkez Bankası kuruna göre" in arac("dolar", "TL")


@pytest.mark.parametrize("bulten, bugun, ifade", [
    (CUMA, CUMA, ""), (CUMA, CUMARTESI, "cuma günkü (11.12.2026)"),
    (date(2026, 12, 10), CUMA, "perşembe günkü (10.12.2026)"), (date(2026, 12, 1), CUMA, "10 günden eski")])
def test_tarih_ifadesi(bulten, bugun, ifade):
    sonuc = tm.tarih_ifadesi(bulten, bugun)
    assert sonuc == ("01.12.2026 tarihli" if ifade == "10 günden eski" else ifade)


# ---------------------------------------------------------------- Avrupa Merkez Bankası'na düşme


def test_tcmb_de_olmayan_para_birimi_avrupa_merkez_bankasindan(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA), CUMA)
    sonuc = arac("THB", "TL")
    assert kur_araci.ecb and kur_araci.ecb[0][1] == {"base": "THB", "symbols": "TRY"}
    assert "THB Merkez Bankası (TCMB) listesinde yok" in sonuc and "Avrupa Merkez Bankası" in sonuc


def test_tcmb_ye_ulasilamazsa_avrupa_merkez_bankasina_duser_ve_soyler(kur_araci):
    arac, _ = kur_araci(SahteTcmb(CUMA, hata=httpx.ConnectError("yok")), CUMA)
    sonuc = arac("dolar", "TL")
    assert kur_araci.ecb and "ulaşılamadı" in sonuc and "Avrupa Merkez Bankası" in sonuc


def test_tcmb_bozuk_cevap_verirse_de_avrupa_merkez_bankasina_duser(kur_araci):
    class Bozuk(SahteTcmb):
        def __call__(self, adres, **k):
            return Cevap(200, b"<html>bakim</html>")
    arac, _ = kur_araci(Bozuk(CUMA), CUMA)
    assert "Avrupa Merkez Bankası" in arac("euro", "TL") and kur_araci.ecb


def test_tl_siz_cift_dogrudan_avrupa_merkez_bankasindan(kur_araci):
    sahte = SahteTcmb(CUMA)
    arac, _ = kur_araci(sahte, CUMA)
    sonuc = arac("euro", "dolar")
    assert sahte.istekler == [] and kur_araci.ecb[0][1] == {"base": "EUR", "symbols": "USD"}
    assert "Avrupa Merkez Bankası" in sonuc and "TCMB" not in sonuc


def test_kripto_degismedi(kur_araci, monkeypatch):
    sahte = SahteTcmb(CUMA)
    arac, _ = kur_araci(sahte, CUMA)
    monkeypatch.setattr(internet.httpx, "get", lambda adres, **k: Cevap(
        200, veri={"bitcoin": {"try": 4_000_000.0, "try_24h_change": 1.5}}))
    sonuc = arac("bitcoin", "TL")
    assert "CoinGecko" in sonuc and sahte.istekler == []


# ---------------------------------------------------------------- 7 günlük grafik


def test_son_7_is_gunu_tatiller_ve_hafta_sonu_atlanir(tmp_path):
    gunler = [CUMA - timedelta(days=i) for i in range(1, 20)]
    tatil = date(2026, 12, 8)  # salı
    sahte = SahteTcmb(CUMA, gunler=gunler, tatiller={tatil})
    t = yap_tcmb(tmp_path, sahte, CUMA)
    tarihler = [b.tarih for b in t.son_gunler(7)]
    assert tarihler == [date(2026, 12, d) for d in (2, 3, 4, 7, 9, 10, 11)]
    istenen = [re.search(r"/(\d{8})\.xml$", a)[1] for a in sahte.istekler if a != tm.BUGUN_ADRESI]
    assert "08122026" in istenen  # tatil denendi (404) ve atlandı
    assert not any(x in istenen for x in ("05122026", "06122026"))  # hafta sonu hiç istenmedi


def test_kartta_kaynak_tarih_ve_tatilsiz_grafik(tmp_path, monkeypatch):
    gunler = [CUMA - timedelta(days=i) for i in range(1, 20)]
    t = yap_tcmb(tmp_path, SahteTcmb(CUMA, gunler=gunler, tatiller={date(2026, 12, 8)}), CUMARTESI)
    kart = []
    monkeypatch.setattr(kartlar, "_goster", lambda tur, veri: kart.append((tur, veri)))
    internet._tcmb_karti(t, "dolar", "USD", "TRY", "doviz_satis", 51.1107, CUMA)
    tur, v = kart[0]
    assert tur == "kur" and v["ad"] == "dolar" and v["hedef"] == "TRY" and v["deger"] == 51.1107
    assert v["kaynak"] == "TCMB · 11.12.2026 · döviz satış · 7 iş günü"
    assert len(v["seri"]) == 7 and v["degisim"] == pytest.approx(0)  # sahte veride her gün aynı


def test_kur_karti_dis_metni_html_olarak_yorumlamaz():
    """Kart metinleri (ad, hedef, kaynak) DOM'a düz metin düğümü olarak girer; sayfada innerHTML yok."""
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html and "outerHTML" not in html
    yap = re.search(r"function yap\(.*?\n\}", html, re.S)[0]
    assert "document.createTextNode(String(c))" in yap
    kur = re.search(r"\n  kur\(v\) \{.*?\n  \},", html, re.S)[0]
    assert "yap('div', 'soluk', v.kaynak)" in kur and "ust(`${v.ad} → ${v.hedef}`)" in kur


# ---------------------------------------------------------------- önbellek


def test_ayni_gun_ikinci_istekte_indirme_yok(tmp_path):
    sahte = SahteTcmb(CUMA)
    saat = Saat()
    t = yap_tcmb(tmp_path, sahte, CUMA, saat)
    t.son_bulten()
    saat.t += 5 * 3600  # bugünün bülteni yayımlanmış: gün boyunca değişmez
    t.son_bulten()
    assert t.indirmeler == 1
    t2 = yap_tcmb(tmp_path, sahte, CUMA)  # Lotus yeniden açıldı: diskten
    assert t2.son_bulten().tarih == CUMA and t2.indirmeler == 0


def test_hafta_sonu_cuma_kuru_guncel_sayilir_tekrar_indirilmez(tmp_path):
    sahte = SahteTcmb(CUMA)
    saat = Saat()
    t = yap_tcmb(tmp_path, sahte, CUMARTESI, saat)
    t.son_bulten()
    saat.t += tm.KISA_SURE * 10
    t.son_bulten()
    assert t.indirmeler == 1


def test_beklenen_kur_gelmediyse_tatil_kisa_sure_sonra_yeniden_denenir(tmp_path):
    """Salı 16:00, ama TCMB hâlâ cumanın bültenini veriyor (pazartesi-salı tatil)."""
    sahte = SahteTcmb(date(2026, 12, 4))
    saat = Saat()
    t = tm.Tcmb(klasor=tmp_path / "k", get=sahte, saat=saat, simdi=lambda: datetime(2026, 12, 8, 16, 0))
    assert t.son_bulten().tarih == date(2026, 12, 4)
    saat.t += 60
    t.son_bulten()
    assert t.indirmeler == 1
    saat.t += tm.KISA_SURE
    t.son_bulten()
    assert t.indirmeler == 2


def test_arsiv_gunleri_ve_tatiller_kalici_onbellekte(tmp_path):
    gunler = [CUMA - timedelta(days=i) for i in range(1, 20)]
    sahte = SahteTcmb(CUMA, gunler=gunler, tatiller={date(2026, 12, 8)})
    yap_tcmb(tmp_path, sahte, CUMA).son_gunler(7)
    sahte.istekler.clear()
    t2 = yap_tcmb(tmp_path, sahte, CUMA)
    assert [b.tarih for b in t2.son_gunler(7)][-1] == CUMA
    assert sahte.istekler == [] and t2.indirmeler == 0  # ne arşiv günleri ne tatil yeniden istendi
    assert (tmp_path / "kur_arsivi" / "2026-12-08.json").read_text(encoding="utf-8") == '{"yok": true}'


def test_bugunun_404_u_tatil_diye_isaretlenmez(tmp_path):
    sahte = SahteTcmb(date(2026, 12, 10))
    t = yap_tcmb(tmp_path, sahte, CUMA)
    assert t.gun(CUMA) is None
    assert not (tmp_path / "kur_arsivi" / "2026-12-11.json").exists()


def test_bozuk_onbellek_dosyasi_yeniden_indirilir(tmp_path):
    sahte = SahteTcmb(CUMA, gunler=[date(2026, 12, 10)])
    klasor = tmp_path / "kur_arsivi"
    klasor.mkdir()
    (klasor / "2026-12-10.json").write_text("{bozuk", encoding="utf-8")
    t = yap_tcmb(tmp_path, sahte, CUMA)
    assert t.gun(date(2026, 12, 10)).tarih == date(2026, 12, 10) and t.indirmeler == 1


def test_varsayilan_onbellek_veri_klasorunde():
    from lotus import config
    assert tm.Tcmb().klasor == config.VERI / "kur_arsivi"


def test_30_gunden_eski_onbellek_dosyalari_acilista_ve_yeni_kayitta_silinir(tmp_path):
    klasor = tmp_path / "kur_arsivi"
    klasor.mkdir()
    sinir = CUMA - timedelta(days=tm.SAKLAMA_GUNU)
    eski_bulten = tm.Bulten(sinir - timedelta(days=1), {"USD": {"birim": 1, "doviz_satis": 30.0}})
    (klasor / f"{eski_bulten.tarih}.json").write_text(__import__("json").dumps(eski_bulten.sozluk()), encoding="utf-8")
    (klasor / f"{sinir - timedelta(days=40)}.json").write_text('{"yok": true}', encoding="utf-8")  # eski tatil
    (klasor / f"{sinir - timedelta(days=2)}.tmp").write_text("yarım", encoding="utf-8")
    (klasor / f"{sinir}.json").write_text('{"yok": true}', encoding="utf-8")  # tam 30 gün: kalır
    (klasor / "baska_dosya.txt").write_text("x", encoding="utf-8")          # başka dosyalara dokunulmaz
    (klasor / "bozuk-ad.json").write_text("x", encoding="utf-8")
    t = yap_tcmb(tmp_path, SahteTcmb(CUMA), CUMA)  # açılış
    assert sorted(d.name for d in klasor.iterdir()) == sorted([f"{sinir}.json", "baska_dosya.txt", "bozuk-ad.json"])
    # gün ilerledi, yeni kayıt geldi: artık 30 günü geçen dosya da silinir
    ertesi = CUMA + timedelta(days=3)
    t._bugun = lambda: ertesi
    sahte = SahteTcmb(ertesi)
    t._get = sahte
    t.son_bulten()
    adlar = {d.name for d in klasor.iterdir()}
    assert f"{sinir}.json" not in adlar and f"{ertesi}.json" in adlar and "baska_dosya.txt" in adlar


def test_kart_isleri_beklenebilir(monkeypatch):
    """Arka plandaki kart işi (kur grafiği) bitmeden test bitmez: kartlar.bekle() (conftest her testte bekler)."""
    import time
    gelen = []
    monkeypatch.setattr(kartlar, "_goster", lambda tur, veri: gelen.append(tur))
    kartlar.arkada(lambda: (time.sleep(0.3), kartlar.goster("kur")))
    assert kartlar.bekle(5) is True and gelen == ["kur"]
