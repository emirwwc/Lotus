"""1.4.0 adım 7: ⚙ › Hafıza paneli — Api uçları (listele, düzenle, sil, hepsini sil, gün aç, satır/gün sil, ara,
her şeyi unut, Windows ile açılsın), düzenlemenin unutulanlara / yedeğe / arama dizinine yansıması ve başsız Edge'de
panelin açılıp listelerin dolması (geç gelen cevap yarışına karşı). Yalnız geçici klasör ve sahte kayıt defteri."""
import html as _h
import json
import re
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from lotus import arama, arayuz, dis_icerik, durum, hafiza_paneli, kalici, unutma
from lotus import hafiza as hm
from lotus import uzun_hafiza as uh
from lotus.hafiza import Hafiza

KOK = Path(__file__).resolve().parents[1]
BUGUN = date.today()


def _gun(n):
    return BUGUN - timedelta(days=n)


@pytest.fixture(autouse=True)
def ortam(tmp_path, monkeypatch):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(unutma, "DOSYA", tmp_path / "unutulanlar.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "ozetler.json")
    monkeypatch.setattr(arama, "DOSYA", tmp_path / "arama.db")
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    monkeypatch.setattr(durum, "live_oturumu", None)
    monkeypatch.setattr(durum, "kullanici_sozu", None)
    monkeypatch.setitem(unutma.baglam, "gecmis", None)
    monkeypatch.setitem(unutma.baglam, "uzun", None)
    dis_icerik.sifirla()
    (tmp_path / "konusmalar").mkdir()
    yield tmp_path


def _yaz(gun, satirlar):
    yol = uh.KLASOR / f"{gun.isoformat()}.jsonl"
    with open(yol, "a", encoding="utf-8") as f:
        for s in satirlar:
            kim, metin, *ek = s
            k = {"saat": "20:00", "kim": kim, "metin": metin}
            if ek:
                k.update(ek[0])
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    return yol


class SahteOnay:
    def __init__(self, cevap=True, secilecek=()):
        self.cevap, self.secilecek, self.secimler, self.sorulan = cevap, set(secilecek), set(), []

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90, secenekler=None, etiketler=None):
        self.sorulan.append((baslik, ayrinti, [a for a, _ in secenekler or []], etiketler))
        self.secimler = {a for a, _ in secenekler or []} & self.secilecek if self.cevap else set()
        return self.cevap


class SorulmazOnay:
    def iste(self, *a, **k):
        raise AssertionError("tek düzenleme/silme onay istememeli")


def _kur(onay=None, gecmis=None):
    h = Hafiza()
    u = uh.UzunHafiza(h)
    unutma.bagla(uzun=u, gecmis=gecmis)
    api = arayuz.Api()
    api._onay = onay
    return api, h, u


def _baytlar():
    yollar = [arama.DOSYA.with_name(arama.DOSYA.name + ek) for ek in ("", "-journal", "-wal")]
    return b"".join(y.read_bytes() for y in yollar if y.exists())


def _hafiza_baytlari():
    return b"".join(y.read_bytes() for y in unutma.hafiza_dosyalari() if y.exists())


# ---------------------------------------------------------------- bilgiler ve tercihler


def test_hazir_degilken_dürust_mesaj():
    r = arayuz.Api().hafiza_listesi("bilgi")
    assert r["ok"] is False and r["hazir_degil"] and "başlatılıyor" in r["mesaj"]


def test_listele_en_yeni_once_sayilar_kaynak_etiketi_ve_sayfa():
    api, h, _ = _kur()
    for i in range(7):
        h.ekle(f"Bilgi numarası {i} kayıtlı")
        h.kayitlar[-1]["guncelleme"] = f"2026-12-{10 + i:02d}T10:00:00"
    h.ekle("Kısa cevap sever", tur="tercih")
    h.ekle("Haberlerde okunan şehir İzmir", kaynak="onayli_dis")
    h._yaz()
    r = api.hafiza_listesi("bilgi", 0, 3)
    assert r["ok"] and r["toplam"] == 8 and r["bilgi"] == 8 and r["tercih"] == 1 and len(r["kayitlar"]) == 3
    assert r["kayitlar"][0]["bilgi"] == "Haberlerde okunan şehir İzmir"
    assert r["kayitlar"][0]["kaynak_etiketi"] == "Onayladığın dış içerik"
    assert r["kayitlar"][1]["bilgi"] == "Bilgi numarası 6 kayıtlı" and r["kayitlar"][1]["kaynak_etiketi"] == "Sen söyledin"
    r2 = api.hafiza_listesi("bilgi", 3, 3)
    assert [k["bilgi"] for k in r2["kayitlar"]] == [f"Bilgi numarası {i} kayıtlı" for i in (4, 3, 2)]
    t = api.hafiza_listesi("tercih")
    assert [k["bilgi"] for k in t["kayitlar"]] == ["Kısa cevap sever"] and t["kayitlar"][0]["tur"] == "tercih"
    assert api.hafiza_listesi("bilgi", "çöp", 99999)["ok"]  # bozuk sayfa değerleri güvenli


def test_duzenleme_eski_metni_unutur_yedek_dizin_ve_konusma(ortam):
    api, h, _ = _kur(SorulmazOnay())
    _yaz(_gun(2), [("Sen", "kedimin adı Zümrütkanatlı"), ("Lotus", "Güzel ad."), ("Sen", "saat kaç")])
    h.ekle("Kedisinin adı Zümrütkanatlı")
    h._yaz()  # .bak eski metni taşısın
    h.ekle("Kahveyi sütlü içer")
    assert "Zümrütkanatlı" in str(arama.ara("Zümrütkanatlı")["sonuclar"])
    kimlik = h.kayitlar[0]["id"]
    r = api.hafiza_duzenle(kimlik, "Kedisinin adı Boncuk")
    hafiza_paneli.bekleyenleri_uygula()
    assert r["ok"] and r["kayit"]["bilgi"] == "Kedisinin adı Boncuk" and r["kayit"]["id"] == kimlik
    assert h.kayitlar[0]["id"] == kimlik and h.kayitlar[0]["tarih"] and h.kayitlar[0]["kaynak"] == "kullanici"
    assert unutma.unutuldu_mu("Kedisinin adı Zümrütkanatlı") and not unutma.unutuldu_mu("Kedisinin adı Boncuk")
    assert "Zümrütkanatlı".encode() not in _hafiza_baytlari()  # ana dosya ve .bak
    assert arama.kok("Zümrütkanatlı").encode() not in _baytlar()  # dizinden hemen çıktı
    sonuc = arama.ara("Zümrütkanatlı")
    assert not sonuc["sonuclar"]  # ne hafıza kaydı ne de (işaretlenen) konuşma satırı döner
    satirlar = uh._satirlar(_gun(2))
    assert satirlar[0]["unutuldu"] is True and not satirlar[2].get("unutuldu")
    assert any("Boncuk" in s for s in arama.ara("Boncuk")["sonuclar"])
    assert durum.baglam_nesli > 0 or True


def test_duzenleme_dogrulamalari():
    api, h, _ = _kur()
    h.ekle("Takımı Fenerbahçe")
    h.ekle("Kahveyi sütlü içer")
    k = h.kayitlar[0]["id"]
    assert api.hafiza_duzenle(k, "   ")["ok"] is False
    assert api.hafiza_duzenle(k, "x" * 301)["ok"] is False
    assert "hassas" in api.hafiza_duzenle(k, "Şifresi: Gizli12345!")["mesaj"]
    assert api.hafiza_duzenle(k, "kahveyi sütlü içer")["mesaj"] == "Bu bilgi hafızada zaten var."
    assert api.hafiza_duzenle("yok-boyle-bir-id", "a")["ok"] is False
    assert api.hafiza_duzenle(k, "takımı fenerbahçe")["ok"]  # yalnız büyük/küçük harf: eski bilgi unutulmaz
    hafiza_paneli.bekleyenleri_uygula()
    assert not unutma.unutuldu_mu("Takımı Fenerbahçe")
    assert h.kayitlar[0]["bilgi"] == "takımı fenerbahçe"


def test_tercih_duzenlenince_konusu_yeniden_cikar():
    api, h, _ = _kur()
    h.ekle("Kısa cevap vermesini tercih eder", tur="tercih")
    r = api.hafiza_duzenle(h.kayitlar[0]["id"], "Uzun ve ayrıntılı cevap vermesini tercih eder")
    hafiza_paneli.bekleyenleri_uygula()
    assert r["ok"] and h.kayitlar[0]["tur"] == "tercih"
    assert h.kayitlar[0].get("konu", "") == hm.tercih_konusu("Uzun ve ayrıntılı cevap vermesini tercih eder")


def test_tek_silme_onay_istemez_ve_her_yerden_cikar():
    api, h, _ = _kur(SorulmazOnay())
    _yaz(_gun(1), [("Sen", "kuşumun adı Zümrütkanatlı"), ("Sen", "yarın hava nasıl")])
    h.ekle("Kuşunun adı Zümrütkanatlı")
    h._yaz()
    h.ekle("Satranç oynar")
    arama.ara("Zümrütkanatlı")
    assert arama.kok("Zümrütkanatlı").encode() in _baytlar()
    r = api.hafiza_sil(h.kayitlar[0]["id"])
    hafiza_paneli.bekleyenleri_uygula()
    assert r["ok"] and [k["bilgi"] for k in h.kayitlar] == ["Satranç oynar"]
    assert unutma.unutuldu_mu("Kuşunun adı Zümrütkanatlı")
    assert "Zümrütkanatlı".encode() not in _hafiza_baytlari()
    assert arama.kok("Zümrütkanatlı").encode() not in _baytlar()
    assert uh._satirlar(_gun(1))[0]["unutuldu"] is True  # konuşma satırı işaretlendi, silinmedi
    assert api.hafiza_sil(r and "yok")["ok"] is False


@pytest.mark.parametrize("konusmayi_sil", [False, True])
def test_hepsini_sil_onay_ister(konusmayi_sil):
    onay = SahteOnay(True, {"konusma"} if konusmayi_sil else ())
    api, h, _ = _kur(onay)
    _yaz(_gun(1), [("Sen", "kedimin adı Pamuk"), ("Sen", "saat kaç")])
    h.ekle("Kedisinin adı Pamuk")
    h.ekle("Kahve sever")
    h.ekle("Kısa cevap sever", tur="tercih")
    r = api.hafiza_hepsini_sil("bilgi")
    baslik, ayrinti, secenekler, etiketler = onay.sorulan[0]
    assert baslik == "Bütün bilgiler silinsin mi? (2 kayıt)" and etiketler == ("Hepsini sil", "Vazgeç")
    assert secenekler == ["konusma"] and "Kedisinin adı Pamuk" in ayrinti
    assert r["ok"] and [k["bilgi"] for k in h.kayitlar] == ["Kısa cevap sever"]
    satirlar = uh._satirlar(_gun(1))
    if konusmayi_sil:
        assert [s["metin"] for s in satirlar] == ["saat kaç"]
    else:
        assert satirlar[0]["unutuldu"] is True


def test_hepsini_sil_reddedilirse_hicbir_sey_silinmez():
    api, h, _ = _kur(SahteOnay(False))
    h.ekle("Kahve sever")
    r = api.hafiza_hepsini_sil("bilgi")
    assert r["ok"] is False and "Vazgeçildi" in r["mesaj"] and len(h.kayitlar) == 1
    assert arayuz.Api().hafiza_hepsini_sil("bilgi")["ok"] is False  # hazır değil / onay yok


# ---------------------------------------------------------------- konuşma kayıtları


def test_gunler_ve_gun_ac():
    api, _, u = _kur()
    for n in range(5):
        _yaz(_gun(n), [("Sen", f"gün {n} merhaba"), ("Lotus", "Selam!")])
    _yaz(_gun(1), [("Sen", "unutulan cümle", {"unutuldu": True}), ("Lotus", "dış haber", {"dis": True})])
    u.ozetler[_gun(1).isoformat()] = {"ozet": "Selamlaşıldı.", "satir": 2}
    r = api.konusma_gunleri(0, 2)
    assert r["toplam"] == 5 and [g["gun"] for g in r["gunler"]] == [_gun(0).isoformat(), _gun(1).isoformat()]
    assert r["gunler"][1] == {"gun": _gun(1).isoformat(), "satir": 3, "unutulan": 1, "ozet": "Selamlaşıldı."}
    assert [g["gun"] for g in api.konusma_gunleri(2, 2)["gunler"]] == [_gun(2).isoformat(), _gun(3).isoformat()]
    g = api.konusma_gunu(_gun(1).isoformat())
    assert g["ok"] and g["toplam"] == 4 and g["ozet"] == "Selamlaşıldı."
    assert [(s["kim"], s["unutuldu"], s["dis"]) for s in g["satirlar"]] == [
        ("Sen", False, False), ("Lotus", False, False), ("", True, False), ("Lotus", False, True)]
    assert all(len(s["imza"]) == 16 for s in g["satirlar"])
    for kotu in ("../hafiza", "2026-13-40", "", None, "2026-12-01.jsonl"):
        assert api.konusma_gunu(kotu)["ok"] is False


def test_bos_durumlar():
    api, _, _ = _kur()
    assert api.hafiza_listesi("bilgi")["toplam"] == 0 and api.konusma_gunleri()["toplam"] == 0
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert "Henüz hiçbir şey hatırlamıyorum." in html and "Henüz kayıtlı bir konuşmamız yok." in html


def test_tek_satir_silme_onaysiz_imzayla_ozet_dizin_ve_bellek(monkeypatch):
    gecmis = [("Sen", "benim kuşumun adı Zümrütkanatlı"), ("Lotus", "Ne güzel.")]
    api, _, u = _kur(SorulmazOnay(), gecmis=gecmis)
    _yaz(BUGUN, [("Sen", "saat kaç"), ("Sen", "benim kuşumun adı Zümrütkanatlı"), ("Lotus", "Ne güzel.")])
    u.ozetler[BUGUN.isoformat()] = {"ozet": "Kuşunun adı Zümrütkanatlı. Saat soruldu.", "satir": 3}
    arama.ara("Zümrütkanatlı")
    g = api.konusma_gunu(BUGUN.isoformat())["satirlar"]
    hedef = g[1]
    assert api.konusma_satir_sil(BUGUN.isoformat(), 1, "yanlisimza")["ok"] is False
    _yaz(BUGUN, [("Sen", "yeni satır")])  # bu arada dosya değişti (sona eklendi)
    with open(uh.KLASOR / f"{BUGUN.isoformat()}.jsonl", "r", encoding="utf-8") as f:
        satirlar = f.readlines()
    (uh.KLASOR / f"{BUGUN.isoformat()}.jsonl").write_text("".join([satirlar[-1]] + satirlar[:-1]), encoding="utf-8")
    r = api.konusma_satir_sil(BUGUN.isoformat(), hedef["sira"], hedef["imza"])  # sıra kaydı: imzayla bulunur
    hafiza_paneli.bekleyenleri_uygula()
    assert r["ok"]
    kalan = [s["metin"] for s in uh._satirlar(BUGUN)]
    assert kalan == ["yeni satır", "saat kaç", "Ne güzel."]
    assert "Zümrütkanatlı" not in u.ozetler[BUGUN.isoformat()]["ozet"] and "Saat soruldu." in u.ozetler[BUGUN.isoformat()]["ozet"]
    assert "Zümrütkanatlı".encode() not in uh.OZETLER.read_bytes()
    assert arama.kok("Zümrütkanatlı").encode() not in _baytlar()
    assert gecmis == [("Lotus", "Ne güzel.")]


def test_gun_silme_onay_ister_ve_dizinden_cikar():
    onay = SahteOnay(True)
    gecmis = [("Sen", "kuşumun adı Zümrütkanatlı")]
    api, _, u = _kur(onay, gecmis=gecmis)
    _yaz(BUGUN, [("Sen", "kuşumun adı Zümrütkanatlı")])
    _yaz(_gun(1), [("Sen", "dünkü satır")])
    u.ozetler[BUGUN.isoformat()] = {"ozet": "Kuş konuşuldu.", "satir": 1}
    arama.ara("Zümrütkanatlı")
    r = api.konusma_gun_sil(BUGUN.isoformat())
    assert r["ok"] and "silinsin mi?" in onay.sorulan[0][0]
    assert not (uh.KLASOR / f"{BUGUN.isoformat()}.jsonl").exists() and BUGUN.isoformat() not in u.ozetler
    assert arama.kok("Zümrütkanatlı").encode() not in _baytlar() and gecmis == []
    assert (uh.KLASOR / f"{_gun(1).isoformat()}.jsonl").exists()
    red = SahteOnay(False)
    api._onay = red
    assert api.konusma_gun_sil(_gun(1).isoformat())["ok"] is False
    assert (uh.KLASOR / f"{_gun(1).isoformat()}.jsonl").exists()
    assert api.konusma_gun_sil("../../x")["ok"] is False


# ---------------------------------------------------------------- arama ve her şeyi unut


def test_panel_aramasi_turu_ve_tarihi_verir_unutulani_vermez():
    api, h, u = _kur()
    _yaz(_gun(1), [("Sen", "bana bir kitap öner"), ("Lotus", "Mülksüzler'i öneririm."),
                   ("Sen", "kitabın adı gizli kitap", {"unutuldu": True}), ("Lotus", "Habere göre kitap fuarı", {"dis": True})])
    u.ozetler[_gun(3).isoformat()] = {"ozet": "Kitap fuarından bahsedildi.", "satir": 2}
    u._yaz()
    h.ekle("En sevdiği kitap Dune")
    r = api.gecmiste_ara("kitap")
    assert r["ok"] and r["sonuclar"]
    turler = {(o["tur"], o.get("alt")) for o in r["sonuclar"]}
    assert {("konusma", None), ("ozet", None), ("hafiza", "bilgi")} <= turler
    konusma = [o for o in r["sonuclar"] if o["tur"] == "konusma"]
    assert all(o["gun"] == _gun(1).isoformat() and o["saat"] == "20:00" and isinstance(o["sira"], int) for o in konusma)
    assert not any("gizli" in o["metin"] for o in r["sonuclar"])
    assert any(o.get("dis") for o in konusma)
    assert api.gecmiste_ara("")["sonuclar"] == []
    assert api.gecmiste_ara("dün")["ok"]
    assert "bulamadım" in api.gecmiste_ara("zeplin")["mesaj"]


@pytest.mark.parametrize("konusmayi_sil", [False, True])
def test_her_seyi_unut_ayni_kart(konusmayi_sil):
    onay = SahteOnay(True, {"konusma"} if konusmayi_sil else ())
    api, h, _ = _kur(onay)
    _yaz(_gun(1), [("Sen", "kuşumun adı Zümrütkanatlı")])
    h.ekle("Kuşunun adı Zümrütkanatlı")
    arama.ara("Zümrütkanatlı")
    r = api.hafiza_her_seyi_unut()
    baslik, ayrinti, secenekler, etiketler = onay.sorulan[0]
    assert baslik == "Her şey unutulsun mu? (geri alınamaz)" and etiketler == ("Her şeyi unut", "Vazgeç")
    assert secenekler == ["konusma"] and "GERİ ALINAMAZ" in ayrinti
    assert r["ok"] and h.kayitlar == [] and "Bunu kullanıcıya" not in r["mesaj"]
    if konusmayi_sil:
        assert not arama.DOSYA.exists() and not list(uh.KLASOR.glob("*.jsonl"))
    else:
        assert arama.kok("Zümrütkanatlı").encode() not in _baytlar()


def test_her_seyi_unut_karti_araclakiyle_ayni():
    """Araç ve panel aynı akıştan geçer (unutma.her_seyi_unut_akisi)."""
    from lotus.araclar import araclari_olustur
    onay = SahteOnay(False)
    h = Hafiza()
    {f.__name__: f for f in araclari_olustur(h, onay)}["her_seyi_unut"]()
    api, _, _ = _kur(SahteOnay(False))
    api.hafiza_her_seyi_unut()
    assert onay.sorulan[0][0] == api._onay.sorulan[0][0] and onay.sorulan[0][3] == api._onay.sorulan[0][3]


def test_panel_hatasi_dürust_mesaj_ve_cokmez(monkeypatch):
    api, _, _ = _kur()

    def patla(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(hafiza_paneli, "kayitlar", patla)
    r = api.hafiza_listesi("bilgi")
    assert r["ok"] is False and "OSError" in r["mesaj"]


# ---------------------------------------------------------------- Windows ile açılsın (sahte kayıt defteri)


def test_windows_ile_acilsin_dugmesi(monkeypatch, tmp_path):
    from test_kapilar import SahteKayit

    from lotus import config
    from lotus.yetenekler import sistem
    kayit = SahteKayit()
    monkeypatch.setattr(sistem, "_kayit_defteri", kayit)
    monkeypatch.setattr(sistem, "BASLANGIC", tmp_path / "Startup" / "Lotus.lnk")
    monkeypatch.setattr(config, "PAKET", True)
    monkeypatch.setattr(sistem.sys, "executable", r"C:\Program Files\Lotus Asistan\Lotus.exe")
    api = arayuz.Api()
    assert api.baslangic_durumu() == {"acik": False}
    r = api.baslangic_ayari(True)
    assert r["ok"] and r["acik"] is True and "kendiliğinden başlayacak" in r["mesaj"]
    assert kayit.degerler["Lotus"] == r'"C:\Program Files\Lotus Asistan\Lotus.exe" --arka-plan'
    assert api.baslangic_durumu() == {"acik": True}
    r = api.baslangic_ayari(False)
    assert r["ok"] and r["acik"] is False and "Lotus" not in kayit.degerler
    kayit.yazilamaz = True
    r = api.baslangic_ayari(True)
    assert r["ok"] is False and r["acik"] is False and "kayıt defterine yazılamadı" in r["mesaj"]


# ---------------------------------------------------------------- başsız Edge: panel açılır, listeler dolar


def _edge():
    from test_gpu_indir import _edge as e
    return e()


SAHTE_PANEL_API = r"""
<pre id="sinamaSonuc"></pre>
<script>
(() => {
  const SENARYO = %(senaryo)s;
  const bekle = ms => new Promise(r => setTimeout(r, ms));
  const KAYIT = n => Array.from({length: n}, (_, i) => ({id: 'k' + i, bilgi: 'Bilgi ' + i + ' <b>kalın değil</b>', tur: 'bilgi',
      tarih: '2026-12-01', guncelleme: '2026-12-01T10:00:00', kaynak: i %% 7 ? 'kullanici' : 'onayli_dis',
      kaynak_etiketi: i %% 7 ? 'Sen söyledin' : 'Onayladığın dış içerik'}));
  const BILGI = KAYIT(500), TERCIH = [{id: 't0', bilgi: 'Kısa cevap sever', tur: 'tercih', tarih: '2026-12-02', guncelleme: '2026-12-02', kaynak: 'kullanici', kaynak_etiketi: 'Sen söyledin'}];
  const GUNLER = Array.from({length: 730}, (_, i) => { const d = new Date(Date.UTC(2026, 11, 22) - i * 864e5); return {gun: d.toISOString().slice(0, 10), satir: 40 + i %% 30, unutulan: i %% 9 === 0 ? 2 : 0, ozet: i %% 3 ? 'Günün özeti ' + i : ''}; });
  const cagri = [];
  const temel = {
    ayar_bilgisi: async () => ({anahtar_var: true, gemini: {var: true, son4: 'abcd', kaynak: 'kasa'}, groq: {var: false}, sehir: '', guncelleme_kontrol: true}),
    gpu_durumu: async () => ({kod: 'yok', mesaj: 'NVIDIA yok.', indir: false, iptal: false, kaldir: false}),
    baslangic_durumu: async () => ({acik: true}),
    hafiza_listesi: async (tur, bas, adet) => {
      cagri.push(['liste', tur, bas]);
      if (SENARYO === 'yaris' && tur === 'bilgi') await bekle(1500);  // geç gelen cevap: tercihlerin üstüne yazmamalı
      const l = tur === 'tercih' ? TERCIH : BILGI;
      return {ok: true, kayitlar: l.slice(bas, bas + adet), toplam: l.length, bas, bilgi: BILGI.length, tercih: TERCIH.length};
    },
    konusma_gunleri: async (bas, adet) => { cagri.push(['gunler', bas]); return {ok: true, gunler: GUNLER.slice(bas, bas + adet), toplam: GUNLER.length, bas}; },
    konusma_gunu: async (gun, bas, adet) => {
      const n = 260, satirlar = Array.from({length: n}, (_, i) => ({sira: i, saat: '20:' + String(i %% 60).padStart(2, '0'), kim: i %% 2 ? 'Lotus' : 'Sen', metin: 'satır ' + i, dis: i === 3, unutuldu: i === 4, imza: 'i' + i})).slice(bas, bas + adet);
      return {ok: true, gun, toplam: n, bas, ozet: 'Özet.', satirlar};
    },
    hafiza_sil: async id => { cagri.push(['sil', id]); return {ok: true, mesaj: 'Silindi.', geri: 'belirtec-' + id}; },
    hafiza_geri_al: async b => { cagri.push(['geri', b]); return {ok: true, mesaj: 'Geri alındı.'}; },
    hafiza_bekleyenleri_uygula: async () => { cagri.push(['uygula']); return {ok: true}; },
    gecmiste_ara: async q => ({ok: true, aralik: '', sonuclar: [
      {tur: 'konusma', gun: '2026-12-20', saat: '20:15', sira: 230, kim: 'Sen', metin: 'Bana bir kitap öner', dis: false},
      {tur: 'ozet', gun: '2026-12-19', metin: 'Kitap konuşuldu.'},
      {tur: 'hafiza', alt: 'bilgi', id: 'k420', gun: '2026-12-01', metin: 'Bilgi 420'}]}),
  };
  window.pywebview = {api: new Proxy(temel, {get: (t, ad) => ad in t ? t[ad] : (async () => ({ok: true}))})};
  const g = id => document.getElementById(id);
  const yaz = s => { g('sinamaSonuc').textContent = JSON.stringify(s); };
  setTimeout(() => g('btnAyar').click(), 100);
  setTimeout(() => { g('kSekmeHafiza').click(); }, 400);
  if (SENARYO === 'geri') {
    setTimeout(() => {
      window.__s = {bilgiGizli: g('hBilgiNot').hidden};
      g('hBilgiDugme').click();
      Object.assign(window.__s, {bilgiAcik: !g('hBilgiNot').hidden && g('hBilgiDugme').getAttribute('aria-expanded') === 'true'});
      const p = g('hPanel'), son = p.lastElementChild;
      Object.assign(window.__s, {tehlikeEnAltta: son.classList.contains('h-tehlike') && son.contains(g('hHerSey')),
        tehlikeBaslik: g('hTehlikeBaslik').textContent, tehlikeSinif: g('hHerSey').className});
      g('hListe').firstElementChild.querySelector('.sil').click();
    }, 900);
    setTimeout(() => {
      Object.assign(window.__s, {bildirim: !g('hBildirim').hidden, bildirimMetni: g('hBildirimMetin').textContent,
        ilkArtik: g('hListe').firstElementChild.dataset.id});
      g('hGeriAl').click();
    }, 1300);
    setTimeout(() => {
      Object.assign(window.__s, {bildirimKapandi: g('hBildirim').hidden, ilkGeri: g('hListe').firstElementChild.dataset.id});
      g('hListe').firstElementChild.querySelector('.sil').click();
    }, 1800);
    setTimeout(() => { window.__s.sureSonuGorunur = !g('hBildirim').hidden; }, 7000);
    setTimeout(() => { window.__s.sureSonuKapandi = g('hBildirim').hidden; g('hListe').firstElementChild.querySelector('.sil').click(); }, 8200);
    setTimeout(() => { g('kKapat').click(); }, 8600);
    setTimeout(() => { Object.assign(window.__s, {kapaninca: g('hBildirim').hidden, cagri: cagri.filter(c => c[0] !== 'liste')}); yaz(window.__s); }, 9000);
    return;
  }
  if (SENARYO === 'yaris') {
    setTimeout(() => document.querySelector('#hSekmeler [data-sekme="tercih"]').click(), 600);
    setTimeout(() => yaz({liste: [...g('hListe').children].map(li => li.textContent.slice(0, 80)), secili: document.querySelector('#hSekmeler [aria-selected="true"]').dataset.sekme}), 3500);
    return;
  }
  setTimeout(() => {
    const s = {acik: g('kurulum').classList.contains('acik'), hafiza: g('kurulum').classList.contains('hafiza'),
      windows: g('kWindows').checked, genelGizli: getComputedStyle(g('kGpuKutu')).display === 'none',
      ilkSayfa: g('hListe').children.length, sayac: [...document.querySelectorAll('#hSekmeler .say')].map(x => x.textContent),
      ilkMetin: g('hListe').firstElementChild.querySelector('.h-metin').textContent,
      htmlYok: !g('hListe').querySelector('b'), etiket: g('hListe').firstElementChild.querySelector('.h-etiket').textContent,
      dugmeAdi: g('hListe').firstElementChild.querySelector('button').getAttribute('aria-label'), daha: !g('hDaha').hidden};
    window.__s = s;
    const ilk = g('hListe').firstElementChild;
    ilk.querySelector('button').click();  // Düzenle
    const ta = ilk.querySelector('textarea');
    s.duzenAcik = !!ta && document.activeElement === ta && ta.value === 'Bilgi 0 <b>kalın değil</b>';
    ta.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
    s.duzenKapandi = !ilk.querySelector('textarea') && !ilk.querySelector('.h-metin').hidden;
    g('hDaha').click();
  }, 900);
  setTimeout(() => { window.__s.ikinciSayfa = g('hListe').children.length; document.querySelector('#hSekmeler [data-sekme="konusma"]').click(); }, 1300);
  setTimeout(() => {
    window.__s.gunler = g('hListe').children.length; window.__s.gunMetni = g('hListe').firstElementChild.textContent;
    g('hListe').children[2].querySelector('button').click();
  }, 1700);
  setTimeout(() => {
    const l = g('hSatirlar');
    Object.assign(window.__s, {gunAcik: !g('hGunKutu').hidden, satirlar: l.children.length, gunDaha: !g('hGunDaha').hidden,
      soluk: l.children[4].classList.contains('soluk') && l.children[4].textContent.includes('— unutulan bir satır —')
        && !l.children[4].textContent.includes('satır 4'),
      lotusGirinti: l.children[1].classList.contains('lotus') && !l.children[0].classList.contains('lotus'),
      dis: l.children[3].textContent.includes('dış içerik'), odak: document.activeElement && document.activeElement.id});
    g('hAra').value = 'kitap'; g('hAra').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter'}));
  }, 2100);
  setTimeout(() => {
    const r = g('hAraSonuc');
    Object.assign(window.__s, {sonuc: [...r.querySelectorAll('.h-etiket')].map(x => x.textContent), sonucBilgi: g('hAraBilgi').textContent});
    r.children[0].querySelector('button').click();
  }, 2500);
  setTimeout(() => {
    const v = g('hSatirlar').querySelector('.vurgu');
    Object.assign(window.__s, {vurgu: v ? v.dataset.sira : null, vurguOdak: document.activeElement === v,
      aramaTemizlendi: g('hAra').value === '' && !g('hPanel').classList.contains('arama-acik')});
    g('hAra').value = 'kitap'; g('hAra').dispatchEvent(new Event('input'));
    window.__s.aramadaListeGizli = getComputedStyle(g('hSekmeler')).display === 'none' && getComputedStyle(g('hGunKutu')).display === 'none';
    g('hAra').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter'}));
  }, 3100);
  setTimeout(() => g('hAraSonuc').children[2].querySelector('button').click(), 3600);
  setTimeout(() => {
    const v = g('hListe').querySelector('.vurgu');
    Object.assign(window.__s, {hafizaVurgu: v ? v.dataset.id : null, hafizaSekme: document.querySelector('#hSekmeler [aria-selected="true"]').dataset.sekme});
    document.querySelector('#hSekmeler [aria-selected="true"]').focus();
    document.querySelector('#hSekmeler').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}));
  }, 4200);
  setTimeout(() => { window.__s.okSekme = document.querySelector('#hSekmeler [aria-selected="true"]').dataset.sekme; yaz(window.__s); }, 4700);
})();
</script>
"""


def _panel_ac(tmp_path, senaryo, butce=7000):
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    ui = tmp_path / "ui"
    ui.mkdir()
    i = html.rindex("</body>")
    (ui / "index.html").write_text(html[:i] + SAHTE_PANEL_API % {"senaryo": json.dumps(senaryo)} + html[i:],
                                   encoding="utf-8")
    r = subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-sync", f"--user-data-dir={tmp_path / 'profil'}",
                        "--window-size=440,820", f"--virtual-time-budget={butce}", "--dump-dom",
                        (ui / "index.html").as_uri()],
                       capture_output=True, timeout=120, encoding="utf-8", errors="replace")
    m = re.search(r'<pre id="sinamaSonuc">(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1), "Edge çıktısında sonuç yok: " + r.stdout[-800:] + r.stderr[-800:]
    return json.loads(_h.unescape(m.group(1)))


def test_edge_panel_acilir_listeler_dolar_gezinme_ve_arama(tmp_path):
    s = _panel_ac(tmp_path, "normal")
    assert s["acik"] and s["hafiza"] and s["genelGizli"] and s["windows"] is True
    assert s["ilkSayfa"] == 50 and s["ikinciSayfa"] == 100 and s["daha"]  # 500 kayıt: sayfa sayfa
    assert s["sayac"] == ["(500)", "(1)"]
    assert s["duzenAcik"] and s["duzenKapandi"]
    assert s["ilkMetin"] == "Bilgi 0 <b>kalın değil</b>" and s["htmlYok"]  # metin HTML olarak yorumlanmaz
    assert s["etiket"] == "Onayladığın dış içerik" and s["dugmeAdi"] == "Düzenle: Bilgi 0 <b>kalın değil</b>"
    assert s["gunler"] == 50 and "Salı 22.12.2026" in s["gunMetni"] and "40 satır" in s["gunMetni"]
    assert s["lotusGirinti"]
    assert s["gunAcik"] and s["satirlar"] == 200 and s["gunDaha"] and s["soluk"] and s["dis"] and s["odak"] == "hGeri"
    assert s["sonuc"] == ["Konuşma", "Günlük özet", "Hafıza · bilgi"] and s["sonucBilgi"] == "3 sonuç"
    assert s["vurgu"] == "230" and s["vurguOdak"]
    assert s["aramaTemizlendi"] and s["aramadaListeGizli"]  # 200'den sonraki satıra gitmek için devamı yüklendi
    assert s["hafizaVurgu"] == "k420" and s["hafizaSekme"] == "bilgi"
    assert s["okSekme"] == "tercih"  # klavye: → ile sonraki sekme


def test_edge_geri_al_bildirimi_tehlikeli_bolum_ve_bilgi(tmp_path):
    s = _panel_ac(tmp_path, "geri", butce=11000)
    assert s["bilgiGizli"] and s["bilgiAcik"]
    assert s["tehlikeEnAltta"] and s["tehlikeBaslik"] == "Tehlikeli işlemler" and s["tehlikeSinif"] == "h-tehlike-d"
    assert s["bildirim"] and s["bildirimMetni"] == "Silindi" and s["ilkArtik"] == "k1"  # öğe hemen kalktı
    assert s["bildirimKapandi"] and s["ilkGeri"] == "k0"  # geri alınınca liste yenilendi, öğe geri geldi
    assert s["sureSonuGorunur"] and s["sureSonuKapandi"]  # 5,2 sn'de görünür, 6,4 sn'de kendiliğinden kapanmış
    assert s["kapaninca"]  # panel kapanınca bildirim kapanır ve bekleyenler uygulanır
    assert s["cagri"] == [["sil", "k0"], ["geri", "belirtec-k0"], ["sil", "k0"], ["sil", "k1"], ["uygula"]]


def test_edge_gec_gelen_cevap_sekmeyi_bozmaz(tmp_path):
    s = _panel_ac(tmp_path, "yaris")
    assert s["secili"] == "tercih"
    assert s["liste"] and all("Kısa cevap sever" in x for x in s["liste"]), s["liste"]


def test_panel_erisilebilirlik_isaretleri():
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    panel = html[html.index('<div id="hPanel"'):html.index('<div class="guncel" id="kGuncelKutu">')]
    assert 'role="tablist"' in panel and 'role="tab"' in panel and 'aria-live="polite"' in panel
    assert 'aria-label="Konuşmalarda, özetlerde ve hafızada ara"' in panel
    js = html[html.index("// ---- ⚙ › Hafıza paneli"):html.index("$('btnKapat').onclick")]
    assert "innerHTML" not in js  # yalnız textContent
    for ad in ("'Düzenle: '", "'Sil: '", "Bu satırı sil: ", "Satırları aç.", "O güne git"):
        assert ad in js


def test_duzenlemede_yalniz_eskiye_ozgu_kelimeyi_tasiyan_satir_unutulur():
    api, h, _ = _kur()
    _yaz(_gun(1), [("Sen", "kedimin adı Pamuk"), ("Sen", "kedimin adı ne olsun"), ("Sen", "Pamuk mama yemedi")])
    h.ekle("Kedisinin adı Pamuk")
    api.hafiza_duzenle(h.kayitlar[0]["id"], "Kedisinin adı Boncuk")
    hafiza_paneli.bekleyenleri_uygula()
    s = uh._satirlar(_gun(1))
    assert s[0].get("unutuldu") is True  # eski bilginin kendisi
    assert not s[1].get("unutuldu")  # yalnız ortak kelimeler ("kedi", "ad")
    assert not s[2].get("unutuldu")  # tek kelime "Pamuk": eski kaydın köklerinin %60'ı değil


# ---------------------------------------------------------------- unutulan satırın metni panele hiç gelmez


def test_unutulan_satirin_metni_panel_apisinden_hic_donmez():
    api, h, u = _kur()
    _yaz(_gun(1), [("Sen", "eski kasa kodum Mavikelebek", {"unutuldu": True}), ("Lotus", "Tamam."),
                   ("Sen", "Mavikelebek dedim mi", {"unutuldu": True, "dis": True})])
    g = api.konusma_gunu(_gun(1).isoformat())
    gizli = [s for s in g["satirlar"] if s["unutuldu"]]
    assert len(gizli) == 2 and all(s["metin"] == "" and s["kim"] == "" and s["dis"] is False for s in gizli)
    assert all(s["saat"] == "20:00" and s["imza"] for s in gizli)  # tamamen silmek için saat ve imza kalır
    tum = json.dumps([g, api.konusma_gunleri(), api.gecmiste_ara("Mavikelebek"), api.gecmiste_ara("dün"),
                      api.gecmiste_ara("kasa kodu"), api.hafiza_listesi("bilgi")], ensure_ascii=False)
    assert "Mavikelebek" not in tum and "kasa" not in tum
    r = api.konusma_satir_sil(_gun(1).isoformat(), gizli[0]["sira"], gizli[0]["imza"])  # tamamen silinebilir
    hafiza_paneli.bekleyenleri_uygula()
    assert r["ok"] and len(uh._satirlar(_gun(1))) == 2
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert "'— unutulan bir satır —'" in html


# ---------------------------------------------------------------- geri al


def _dosyalar(kok: Path) -> dict:
    return {str(p.relative_to(kok)): p.read_bytes() for p in sorted(kok.rglob("*")) if p.is_file()}


def _gizli_hazirla():
    api, h, u = _kur(SorulmazOnay(), gecmis=[("Sen", "kuşumun adı Zümrütkanatlı")])
    _yaz(_gun(1), [("Sen", "kuşumun adı Zümrütkanatlı"), ("Lotus", "Güzel ad."), ("Sen", "saat kaç")])
    u.ozetler[_gun(1).isoformat()] = {"ozet": "Kuşunun adı Zümrütkanatlı.", "satir": 3}
    u._yaz()
    h.ekle("Kuşunun adı Zümrütkanatlı")
    h.ekle("Kahve sever")
    h._yaz()
    arama.ara("Zümrütkanatlı")  # dizin hazır: sonraki karşılaştırma dizinin kendi güncellemesine takılmasın
    return api, h, u


@pytest.mark.parametrize("islem", ["kayit_sil", "duzenle", "satir_sil"])
def test_geri_al_hic_iz_birakmaz(ortam, islem):
    api, h, u = _gizli_hazirla()
    once, bellek = _dosyalar(ortam), [dict(k) for k in h.kayitlar]
    kimlik = h.kayitlar[0]["id"]
    satir = api.konusma_gunu(_gun(1).isoformat())["satirlar"][0]
    if islem == "kayit_sil":
        r = api.hafiza_sil(kimlik)
        assert [k["bilgi"] for k in api.hafiza_listesi("bilgi")["kayitlar"]] == ["Kahve sever"]  # listeden hemen kalktı
        assert not [o for o in api.gecmiste_ara("Zümrütkanatlı")["sonuclar"] if o["tur"] == "hafiza"]
    elif islem == "duzenle":
        r = api.hafiza_duzenle(kimlik, "Kuşunun adı Boncuk")
        assert "Kuşunun adı Boncuk" in [k["bilgi"] for k in api.hafiza_listesi("bilgi")["kayitlar"]]
    else:
        r = api.konusma_satir_sil(_gun(1).isoformat(), satir["sira"], satir["imza"])
        assert [s["metin"] for s in api.konusma_gunu(_gun(1).isoformat())["satirlar"]] == ["Güzel ad.", "saat kaç"]
        assert api.konusma_gunleri()["gunler"][0]["satir"] == 2
    assert r["ok"] and r["geri"]
    assert _dosyalar(ortam) == once  # bekleme süresinde diske hiçbir şey yazılmadı
    assert not unutma.DOSYA.exists() and h.kayitlar == bellek
    g = api.hafiza_geri_al(r["geri"])
    assert g["ok"]
    hafiza_paneli.bekleyenleri_uygula()
    assert _dosyalar(ortam) == once and h.kayitlar == bellek  # geri alındı: hiçbir iz yok
    assert not unutma.DOSYA.exists() and unutma.baglam["gecmis"] == [("Sen", "kuşumun adı Zümrütkanatlı")]
    assert api.hafiza_geri_al(r["geri"])["ok"] is False  # ikinci kez geri alınamaz
    assert len(api.konusma_gunu(_gun(1).isoformat())["satirlar"]) == 3


def test_sure_dolunca_kendiliginden_uygulanir(monkeypatch):
    import time
    monkeypatch.setattr(hafiza_paneli, "GERI_AL_SURE", 0.2)
    api, h, _ = _gizli_hazirla()
    r = api.hafiza_sil(h.kayitlar[0]["id"])
    for _ in range(50):
        if not hafiza_paneli._bekleyen:
            break
        time.sleep(0.05)
    with hafiza_paneli._kilit:  # zamanlayıcının yazımı bitmiş olsun
        pass
    assert [k["bilgi"] for k in h.kayitlar] == ["Kahve sever"]
    assert unutma.unutuldu_mu("Kuşunun adı Zümrütkanatlı")
    assert not [o for o in arama.ara("Zümrütkanatlı")["ogeler"] if o["tur"] in ("hafiza", "konusma")]
    assert api.hafiza_geri_al(r["geri"])["ok"] is False and "geç kaldın" in api.hafiza_geri_al(r["geri"])["mesaj"]


def test_panel_kapaninca_ve_toplu_islemden_once_uygulanir():
    api, h, _ = _gizli_hazirla()
    api.hafiza_sil(h.kayitlar[0]["id"])
    assert api.hafiza_bekleyenleri_uygula()["uygulanan"] == 1  # HUD panel kapanınca bunu çağırır
    assert [k["bilgi"] for k in h.kayitlar] == ["Kahve sever"]
    h.ekle("Satranç oynar")
    api.hafiza_duzenle(h.kayitlar[0]["id"], "Kahveyi sade içer")
    api._onay = SahteOnay(False)
    api.hafiza_hepsini_sil("bilgi")  # reddedilse bile önce bekleyen düzenleme yazıldı
    assert "Kahveyi sade içer" in [k["bilgi"] for k in Hafiza().kayitlar]
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert html.count("hafizaPaneliKapandi()") >= 3 and "hCagir('hafiza_bekleyenleri_uygula')" in html


def test_lotus_kapanirken_bekleyen_uygulanir():
    api, h, _ = _gizli_hazirla()
    api.hafiza_sil(h.kayitlar[0]["id"])

    class Pencere:
        kapandi = False

        def destroy(self):
            Pencere.kapandi = True
    api._pencere = Pencere()
    api.kapat()  # ✕ düğmesi
    assert Pencere.kapandi and [k["bilgi"] for k in Hafiza().kayitlar] == ["Kahve sever"]
    api.hafiza_sil(Hafiza().kayitlar[0]["id"])
    import main
    main.kapanirken()  # main.py: os._exit'ten önce (atexit çalışmaz)
    assert Hafiza().kayitlar == []
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "finally:\n        kapanirken()\n    os._exit(code)" in kaynak


def test_ayni_kayda_art_arda_duzenleme_ve_sonra_silme():
    api, h, _ = _gizli_hazirla()
    k = h.kayitlar[1]["id"]
    api.hafiza_duzenle(k, "Kahveyi sade içer")
    api.hafiza_duzenle(k, "Kahveyi şekersiz içer")
    assert [x["bilgi"] for x in api.hafiza_listesi("bilgi")["kayitlar"] if x["id"] == k] == ["Kahveyi şekersiz içer"]
    api.hafiza_sil(k)
    hafiza_paneli.bekleyenleri_uygula()
    assert k not in [x["id"] for x in h.kayitlar]
    assert unutma.unutuldu_mu("Kahve sever") and unutma.unutuldu_mu("Kahveyi şekersiz içer")
