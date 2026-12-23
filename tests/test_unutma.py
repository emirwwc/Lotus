"""1.4.0 adım 5: unutma akışı (lotus/unutma.py + araclar.hafizadan_sil / her_seyi_unut / son_soyledigimi_unut /
hafizami_goster). Yalnız geçici klasör; ağ ve gerçek model yok."""
import json
import re
import sys
import threading
import time
import types
from datetime import date

import pytest

from lotus import config, dis_icerik, durum, kalici, unutma
from lotus import hafiza as hm
from lotus import uzun_hafiza as uh
from lotus.hafiza import Hafiza
from lotus.onay import RED_MESAJI, Hata, Onay


@pytest.fixture(autouse=True)
def yollar(tmp_path, monkeypatch):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(unutma, "DOSYA", tmp_path / "unutulanlar.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "ozetler.json")
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    monkeypatch.setattr(durum, "live_oturumu", None)
    monkeypatch.setattr(durum, "kullanici_sozu", None)
    monkeypatch.setattr(durum, "baglam_nesli", 0)
    monkeypatch.setitem(unutma.baglam, "gecmis", None)
    monkeypatch.setitem(unutma.baglam, "uzun", None)
    dis_icerik.sifirla()
    (tmp_path / "konusmalar").mkdir()
    yield tmp_path
    dis_icerik.sifirla()


class SahteOnay:
    """Seçenekli kartı destekler: cevap ve işaretlenecek seçenekler önceden verilir."""

    def __init__(self, cevap=True, secilecek=()):
        self.cevap, self.secilecek, self.kartlar, self.secimler = cevap, set(secilecek), [], set()

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90, secenekler=None, etiketler=None):
        self.kartlar.append({"baslik": baslik, "ayrinti": ayrinti, "secenekler": list(secenekler or []),
                             "etiketler": etiketler})
        self.secimler = ({a for a, _ in secenekler or []} & self.secilecek) if self.cevap else set()
        return self.cevap


def _araclar(h, onay):
    from lotus.araclar import araclari_olustur
    return {f.__name__: f for f in araclari_olustur(h, onay)}


def _hafiza(*bilgiler):
    h = Hafiza()
    for b in bilgiler:
        h.ekle(b)
    return h


def _kayit_yaz(satirlar, gun=None):
    yol = uh.KLASOR / f"{(gun or date.today()).isoformat()}.jsonl"
    with open(yol, "a", encoding="utf-8") as f:
        for kim, metin in satirlar:
            f.write(json.dumps({"saat": "10:00", "kim": kim, "metin": metin}, ensure_ascii=False) + "\n")
    return yol


def _uzun(h, ozetler=None):
    u = uh.UzunHafiza(h)
    if ozetler:
        u.ozetler.update(ozetler)
        u._yaz()
    unutma.bagla(uzun=u)
    return u


# ---------------------------------------------------------------- hafizadan_sil: sorgu ve aday kartı


@pytest.mark.parametrize("sorgu", ["a", "ab", " a ", "", "  ", "k.", "ne", "unut"])
def test_kisa_ya_da_bos_sorgu_reddedilir_kart_yok_silme_yok(sorgu):
    h = _hafiza("Kedisinin adı Pamuk", "Kahveyi sütlü içer", "Ankara'da yaşıyor")
    onay = SahteOnay(cevap=True)
    sonuc = _araclar(h, onay)["hafizadan_sil"](sorgu)
    assert isinstance(sonuc, Hata) and "Tahminle bir şey silmedim" in sonuc
    assert onay.kartlar == [] and len(Hafiza().kayitlar) == 3


def test_aday_karti_eslesenleri_listeler_ve_onaylaninca_yalniz_onlari_siler():
    h = _hafiza("Kedisinin adı Pamuk", "Pamuk adlı kedisini veterinere götürdü", "Kahveyi sütlü içer")
    onay = SahteOnay(cevap=True)
    sonuc = _araclar(h, onay)["hafizadan_sil"]("Pamuk")
    kart = onay.kartlar[0]
    assert kart["baslik"] == "Hafızadan 2 kayıt silinsin mi?" and kart["etiketler"] == ("Sil", "Silme")
    assert "1. [bilgi] Kedisinin adı Pamuk" in kart["ayrinti"] and "2. [bilgi] Pamuk adlı" in kart["ayrinti"]
    assert "Kahve" not in kart["ayrinti"]
    assert sonuc.startswith("2 kayıt silindi.")
    assert [k["bilgi"] for k in Hafiza().kayitlar] == ["Kahveyi sütlü içer"]
    assert "Pamuk" not in kalici.yedek_yolu(hm.DOSYA).read_text(encoding="utf-8")  # .bak yenilendi


def test_tek_eslesme_de_onaylanir_oturum_temizken_de():
    h = _hafiza("Kedisinin adı Pamuk", "Kahveyi sütlü içer")
    assert not dis_icerik.kirli()
    onay = SahteOnay(cevap=True)
    _araclar(h, onay)["hafizadan_sil"]("kahve")
    assert len(onay.kartlar) == 1 and "1. [bilgi] Kahveyi sütlü içer" in onay.kartlar[0]["ayrinti"]


def test_reddedilirse_hicbir_sey_silinmez():
    h = _hafiza("Kedisinin adı Pamuk")
    once = hm.DOSYA.read_bytes()
    onay = SahteOnay(cevap=False)
    assert _araclar(h, onay)["hafizadan_sil"]("Pamuk") == RED_MESAJI
    assert hm.DOSYA.read_bytes() == once and len(h.kayitlar) == 1
    assert not unutma.DOSYA.exists()


def test_onay_nesnesi_yoksa_silmez():
    h = _hafiza("Kedisinin adı Pamuk")
    sonuc = _araclar(h, None)["hafizadan_sil"]("Pamuk")
    assert isinstance(sonuc, Hata) and "onay" in sonuc and len(Hafiza().kayitlar) == 1


def test_eslesme_yoksa_bulamadim_tahminle_silmez():
    h = _hafiza("Kedisinin adı Pamuk")
    onay = SahteOnay(cevap=True)
    sonuc = _araclar(h, onay)["hafizadan_sil"]("köpek")
    assert isinstance(sonuc, Hata) and "bulamadım" in sonuc and onay.kartlar == []
    assert len(Hafiza().kayitlar) == 1


def test_eslesme_kelime_basi_uc_harfli_parca_her_seyi_silmez():
    """1.3.0'da sil("a") her şeyi siliyordu; artık kelime başı eşleşmesi: 'ada' 'Kadıköy'ü seçmez."""
    h = _hafiza("Kadıköy'de oturuyor", "Adana kebabı sever", "Kedisinin adı Pamuk")
    onay = SahteOnay(cevap=True)
    _araclar(h, onay)["hafizadan_sil"]("ada")
    assert [k["bilgi"] for k in Hafiza().kayitlar] == ["Kadıköy'de oturuyor", "Kedisinin adı Pamuk"]


def test_secenekli_karti_desteklemeyen_onayda_konusma_silinmez():
    class EskiOnay:
        def __init__(self):
            self.kartlar = []

        def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90):
            self.kartlar.append(baslik)
            return True
    h = _hafiza("Kedisinin adı Pamuk")
    _uzun(h)
    yol = _kayit_yaz([("Sen", "kedimin adı Pamuk")])
    _araclar(h, EskiOnay())["hafizadan_sil"]("Pamuk")
    assert "Pamuk" in yol.read_text(encoding="utf-8")  # seçenek işaretlenemedi -> satır silinmedi (işaretlendi)
    assert h.kayitlar == []


# ---------------------------------------------------------------- unutulanlar: metin saklanmaz


def test_unutulanlar_dosyasinda_duz_metin_yok():
    h = _hafiza("Kedisinin adı Pamuk", "Annesinin doğum günü 14 Mart")
    _araclar(h, SahteOnay())["hafizadan_sil"]("Pamuk")
    ham = unutma.DOSYA.read_text(encoding="utf-8")
    for parca in ("Pamuk", "pamuk", "Kedisi", "kedisi", "kedi"):
        assert parca not in ham
    veri = json.loads(ham)
    assert set(veri) == {"tuz", "kayitlar"} and re.fullmatch(r"[0-9a-f]{32}", veri["tuz"])
    assert veri["kayitlar"] == [{"ozet": veri["kayitlar"][0]["ozet"], "tarih": date.today().isoformat()}]
    assert re.fullmatch(r"[0-9a-f]{64}", veri["kayitlar"][0]["ozet"])
    for yol in [unutma.DOSYA, kalici.yedek_yolu(unutma.DOSYA)]:
        if yol.exists():
            assert "amuk" not in yol.read_text(encoding="utf-8")


def test_unutuldu_mu_normalize_ve_tuzlu():
    unutma.unutulanlara_ekle(["Kedisinin adı Pamuk"])
    for aday in ["Kedisinin adı Pamuk", "kedisinin adı pamuk.", "Kullanıcının kedisinin adı Pamuk", "KEDİSİNİN ADI PAMUK"]:
        assert unutma.unutuldu_mu(aday), aday
    assert not unutma.unutuldu_mu("Kedisinin adı Boncuk")
    tuz = json.loads(unutma.DOSYA.read_text(encoding="utf-8"))["tuz"]
    import hashlib
    duz = hashlib.sha256("kedisinin adi pamuk".encode()).hexdigest()
    assert duz not in unutma.DOSYA.read_text(encoding="utf-8") and tuz  # tuzsuz özet değil


def test_kullanici_kendisi_yeniden_kaydettirirse_unutulanlardan_cikar():
    h = _hafiza("Kedisinin adı Pamuk")
    a = _araclar(h, SahteOnay())
    a["hafizadan_sil"]("Pamuk")
    assert unutma.unutuldu_mu("Kedisinin adı Pamuk")
    assert a["hafizaya_kaydet"]("Kedisinin adı Pamuk") == "Kaydedildi."
    assert not unutma.unutuldu_mu("Kedisinin adı Pamuk")


# ---------------------------------------------------------------- günlük özet unutulanı geri getirmez


class _ItaatkarOzetci:
    """Konuşmadaki 'Pamuk' cümlelerini başka sözcüklerle bilgiye çeviren, ayrıca unutulan metni aynen de döndüren
    (en kötü durum) sahte Gemini."""

    def __init__(self, monkeypatch):
        self.istemler = []
        ozetci = self

        class Client:
            def __init__(self, api_key=None):
                self.models = types.SimpleNamespace(generate_content=self._uret)

            def _uret(self, model, contents, config=None):
                ozetci.istemler.append(contents)
                konusma = contents.split("Konuşma:\n", 1)[1]
                bilgiler = ["Kedisinin adı Pamuk"]  # unutulanın aynısı
                if "Pamuk" in konusma:
                    bilgiler.append("Kullanıcının tekir kedisi Pamuk adını taşıyor")  # farklı sözcüklerle
                bilgiler.append("Kullanıcı satranç oynamayı sever")
                return types.SimpleNamespace(text=json.dumps(
                    {"ozet": "Kullanıcı kedisinden ve satrançtan bahsetti.", "yeni_bilgiler": bilgiler},
                    ensure_ascii=False))
        modul = types.SimpleNamespace(Client=Client, types=types.SimpleNamespace(GenerateContentConfig=lambda **k: k))
        import google
        monkeypatch.setattr(google, "genai", modul, raising=False)
        monkeypatch.setitem(sys.modules, "google.genai", modul)
        monkeypatch.setitem(sys.modules, "google.genai.types", modul.types)
        monkeypatch.setattr(config, "GEMINI_API_KEY", "sahte-test-anahtari")


@pytest.mark.parametrize("konusmayi_da_sil", [False, True])
def test_unutulan_bilgi_gunun_yeniden_ozetlenmesiyle_geri_gelmez(monkeypatch, konusmayi_da_sil):
    g = _ItaatkarOzetci(monkeypatch)
    _kayit_yaz([("Sen", "kedimin adı Pamuk, aklında olsun"), ("Lotus", "Tamam, Pamuk'u hatırlayacağım."),
                ("Sen", "satranç oynamayı severim"), ("Lotus", "Harika.")])
    h = _hafiza("Kedisinin adı Pamuk")
    u = _uzun(h, {date.today().isoformat(): {"ozet": "Kullanıcı kedisi Pamuk'tan bahsetti. Satranç konuşuldu.",
                                             "satir": 4}})
    onay = SahteOnay(cevap=True, secilecek={"konusma"} if konusmayi_da_sil else ())
    _araclar(h, onay)["hafizadan_sil"]("Pamuk")
    assert h.kayitlar == []
    u._ozetle(date.today(), uh._satirlar(date.today()))  # o günün yeniden özetlenmesi
    bilgiler = [k["bilgi"] for k in Hafiza().kayitlar]
    assert bilgiler == ["Kullanıcı satranç oynamayı sever"]
    assert "Pamuk" not in g.istemler[0].split("Konuşma:\n", 1)[1]  # unutulan satırlar modele gitmedi
    assert "Pamuk" not in json.dumps(u.ozetler, ensure_ascii=False)


def test_isaretli_satirlar_aramaya_ve_baglama_girmez():
    _kayit_yaz([("Sen", "kedimin adı Pamuk"), ("Lotus", "Tamam."), ("Sen", "bugün hava güzel")])
    h = _hafiza("Kedisinin adı Pamuk")
    u = _uzun(h)
    _araclar(h, SahteOnay(cevap=True))["hafizadan_sil"]("Pamuk")
    yol = uh.KLASOR / f"{date.today().isoformat()}.jsonl"
    assert "Pamuk" in yol.read_text(encoding="utf-8")  # kutu işaretlenmedi: diskte kalır
    ara = {f.__name__: f for f in u.araclar()}
    assert "bulunamadı" in ara["konusma_gecmisinde_ara"]("Pamuk")
    assert "Pamuk" not in ara["gecmis_gunu_hatirla"]("bugün")
    assert all("Pamuk" not in m for _, m in uh.KayitliGecmis())


# ---------------------------------------------------------------- "konuşma kayıtlarından da sil"


def test_konusma_secenegi_satirlari_ve_ozet_cumlesini_siler_bak_yenilenir():
    dun = date.fromordinal(date.today().toordinal() - 1)
    _kayit_yaz([("Sen", "kedimin adı Pamuk"), ("Lotus", "Pamuk çok güzel bir ad."), ("Sen", "saat kaç")], dun)
    _kayit_yaz([("Sen", "Pamuk bugün yaramazlık yaptı"), ("Sen", "müzik aç")])
    h = _hafiza("Kedisinin adı Pamuk")
    u = _uzun(h, {dun.isoformat(): {"ozet": "Kullanıcı kedisi Pamuk'u anlattı. Saat soruldu.", "satir": 3}})
    gecmis = [("Sen", "Pamuk bugün yaramazlık yaptı"), ("Lotus", "Vah."), ("Sen", "müzik aç")]
    unutma.bagla(gecmis=gecmis)
    onay = SahteOnay(cevap=True, secilecek={"konusma"})
    sonuc = _araclar(h, onay)["hafizadan_sil"]("Pamuk")
    secenek = onay.kartlar[0]["secenekler"]
    assert secenek == [("konusma", "Konuşma kayıtlarından da sil (3 satır, 2 günün özeti)")]
    assert "3 satır" in sonuc
    for gun in (dun, date.today()):
        assert "Pamuk" not in (uh.KLASOR / f"{gun.isoformat()}.jsonl").read_text(encoding="utf-8")
    assert [s["metin"] for s in uh._satirlar(dun)] == ["saat kaç"]
    assert u.ozetler[dun.isoformat()]["ozet"] == "Saat soruldu."
    assert u.ozetler[dun.isoformat()]["satir"] == 1
    for yol in (uh.OZETLER, kalici.yedek_yolu(uh.OZETLER)):
        if yol.exists():
            assert "Pamuk" not in yol.read_text(encoding="utf-8")
    assert gecmis == [("Lotus", "Vah."), ("Sen", "müzik aç")]


def test_konusma_secenegi_varsayilan_kapali():
    _kayit_yaz([("Sen", "kedimin adı Pamuk")])
    h = _hafiza("Kedisinin adı Pamuk")
    _uzun(h)
    onay = SahteOnay(cevap=True)  # kutuya dokunmadan onay
    _araclar(h, onay)["hafizadan_sil"]("Pamuk")
    satir = uh._satirlar(date.today())[0]
    assert satir["metin"] == "kedimin adı Pamuk" and satir["unutuldu"] is True


def test_konusma_kaydi_yoksa_secenek_gosterilmez():
    h = _hafiza("Kedisinin adı Pamuk")
    onay = SahteOnay(cevap=True)
    _araclar(h, onay)["hafizadan_sil"]("Pamuk")
    assert onay.kartlar[0]["secenekler"] == []


# ---------------------------------------------------------------- son söylediğimi unut


def test_son_cumle_kayittan_bellekten_ve_hafizadan_silinir(monkeypatch):
    h = Hafiza()
    a = _araclar(h, SahteOnay())
    gecmis = [("Sen", "merhaba"), ("Lotus", "Merhaba!")]
    unutma.bagla(gecmis=gecmis)
    _kayit_yaz(gecmis)
    # kullanıcı bir şey söyler, model kaydeder, Lotus cevap verir
    monkeypatch.setattr(durum, "kullanici_sozu", "kedimin adı Pamuk")
    a["hafizaya_kaydet"]("Kedisinin adı Pamuk")
    a["hafizaya_kaydet"]("Kahveyi sütlü içer")  # aynı sözden iki kayıt
    yeni = [("Sen", "kedimin adı Pamuk"), ("Lotus", "Tamam, Pamuk'u aklımda tutacağım.")]
    gecmis += yeni
    _kayit_yaz(yeni)
    h.ekle("Satranç sever")  # başka bir sözden gelen kayıt kalır
    # sonra unut ister
    monkeypatch.setattr(durum, "kullanici_sozu", "son söylediğimi unut")
    gecmis.append(("Sen", "son söylediğimi unut"))
    sonuc = a["son_soyledigimi_unut"]()
    assert sonuc.startswith("Son söylediğini unuttum, konuşma kaydından sildim, ondan kaydettiğim 2 hafıza")
    assert gecmis == [("Sen", "merhaba"), ("Lotus", "Merhaba!"), ("Sen", "son söylediğimi unut")]
    assert [s["metin"] for s in uh._satirlar(date.today())] == ["merhaba", "Merhaba!"]
    assert [k["bilgi"] for k in Hafiza().kayitlar] == ["Satranç sever"]
    assert unutma.unutuldu_mu("Kedisinin adı Pamuk")
    assert durum.baglam_nesli == 1 and "yeniden başlatıyorum" not in sonuc


def test_son_cumle_canli_oturumda_durust_ve_yeniden_baslatir(monkeypatch):
    gecmis = [("Sen", "yarın sınavım var"), ("Lotus", "Başarılar!")]
    unutma.bagla(gecmis=gecmis)
    _kayit_yaz(gecmis)
    monkeypatch.setattr(durum, "live_oturumu", object())
    monkeypatch.setattr(durum, "kullanici_sozu", "az önce dediğimi unut")
    sonuc = _araclar(Hafiza(), SahteOnay())["son_soyledigimi_unut"]()
    assert "oturumu yeniden başlatıyorum" in sonuc and "dürüstçe" in sonuc
    assert gecmis == [] and uh._satirlar(date.today()) == []


def test_son_cumle_bulunamazsa_silmez():
    unutma.bagla(gecmis=[("Lotus", "Merhaba!")])
    sonuc = _araclar(Hafiza(), SahteOnay())["son_soyledigimi_unut"]()
    assert isinstance(sonuc, Hata) and durum.baglam_nesli == 0


def test_son_cumle_bugunun_ozetinden_de_cikar():
    gecmis = [("Sen", "kız kardeşim Ayşe yarın geliyor"), ("Lotus", "Ne güzel.")]
    unutma.bagla(gecmis=gecmis)
    _kayit_yaz(gecmis)
    u = _uzun(Hafiza(), {date.today().isoformat(): {"ozet": "Kız kardeşi Ayşe'nin yarın geleceğini söyledi. Hava "
                                                           "soruldu.", "satir": 2}})
    _araclar(Hafiza(), SahteOnay())["son_soyledigimi_unut"]()
    assert u.ozetler[date.today().isoformat()] == {"ozet": "Hava soruldu.", "satir": 0}


# ---------------------------------------------------------------- her şeyi unut


def _dolu_hafiza():
    hm.DOSYA.write_text(json.dumps([{"bilgi": "Eski bilgi", "tarih": "2026-01-01"}]), encoding="utf-8")
    h = Hafiza()  # dönüşüm: .1.3.bak oluşur
    h.ekle("Kedisinin adı Pamuk")
    h.ekle("Kısa cevap ver", tur="tercih")
    hm.DOSYA.with_name("hafiza.json.bozuk-20261201-101010").write_text("bozuk Pamuk", encoding="utf-8")
    assert kalici.yedek_yolu(hm.DOSYA).exists() and hm.DOSYA.with_name("hafiza.json.1.3.bak").exists()
    return h


def test_her_seyi_unut_karti_uyarili_secenek_varsayilan_kapali():
    h = _dolu_hafiza()
    _uzun(h)
    yol = _kayit_yaz([("Sen", "kedimin adı Pamuk")])
    onay = SahteOnay(cevap=True)
    sonuc = _araclar(h, onay)["her_seyi_unut"]()
    kart = onay.kartlar[0]
    assert kart["baslik"] == "Her şey unutulsun mu? (geri alınamaz)" and kart["etiketler"] == ("Her şeyi unut", "Vazgeç")
    assert kart["ayrinti"].startswith("⚠ DİKKAT") and "GERİ ALINAMAZ" in kart["ayrinti"] and "2 bilgi, 1 tercih" in kart["ayrinti"]
    assert kart["secenekler"] == [("konusma", "Konuşma kayıtlarını ve günlük özetleri de sil")]
    assert "3 kayıt silindi" in sonuc
    for ad in ("hafiza.json", "hafiza.json.bak", "hafiza.json.1.3.bak", "hafiza.json.bozuk-20261201-101010"):
        assert not hm.DOSYA.with_name(ad).exists(), ad
    assert Hafiza().kayitlar == []
    assert yol.exists() and uh._satirlar(date.today())[0]["unutuldu"] is True  # kayıt kalır, kullanılmaz
    assert unutma.unutuldu_mu("Kısa cevap ver") and unutma.unutuldu_mu("Eski bilgi")


def test_her_seyi_unut_konusmalarla_birlikte():
    h = _dolu_hafiza()
    u = _uzun(h, {"2026-12-01": {"ozet": "Pamuk konuşuldu.", "satir": 3}})
    _kayit_yaz([("Sen", "kedimin adı Pamuk")])
    gecmis = [("Sen", "kedimin adı Pamuk")]
    unutma.bagla(gecmis=gecmis)
    sonuc = _araclar(h, SahteOnay(cevap=True, secilecek={"konusma"}))["her_seyi_unut"]()
    assert "1 günlük konuşma kaydı silindi" in sonuc
    assert list(uh.KLASOR.glob("*.jsonl")) == [] and u.ozetler == {} and gecmis == []
    assert json.loads(uh.OZETLER.read_text(encoding="utf-8")) == {}
    assert "Pamuk" not in kalici.yedek_yolu(uh.OZETLER).read_text(encoding="utf-8")


def test_her_seyi_unut_reddedilirse_hicbir_sey_olmaz():
    h = _dolu_hafiza()
    once = hm.DOSYA.read_bytes()
    assert _araclar(h, SahteOnay(cevap=False, secilecek={"konusma"}))["her_seyi_unut"]() == RED_MESAJI
    assert hm.DOSYA.read_bytes() == once and len(Hafiza().kayitlar) == 3


def test_her_seyi_unut_onaysiz_calismaz():
    h = _dolu_hafiza()
    assert isinstance(_araclar(h, None)["her_seyi_unut"](), Hata) and len(Hafiza().kayitlar) == 3


# ---------------------------------------------------------------- onay kartı: seçenekler ve ⚠


class _Arayuz:
    def __init__(self):
        self.mevcut, self.kartlar = "bekliyor", []

    def durum(self, d):
        self.mevcut = d

    def onay_goster(self, no, baslik, ayrinti, resim, secenekler=None, etiketler=None, yalniz_tikla=False):
        self.kartlar.append((baslik, ayrinti, secenekler, etiketler))
        self.yalniz_tikla = yalniz_tikla

    def onay_gizle(self):
        pass


def _kartla(onay, cevap):
    sonuc = {}

    def calis():
        sonuc["evet"] = onay.iste("B", "A", secenekler=[("konusma", "Konuşmaları da sil")], etiketler=("Sil", "Silme"))
    t = threading.Thread(target=calis)
    t.start()
    for _ in range(200):
        if onay.bekliyor:
            break
        time.sleep(0.01)
    cevap(onay)
    t.join(2)
    return sonuc["evet"]


def test_gercek_onay_secimleri_yalniz_onaylaninca_ve_sunulanlardan():
    o = Onay(_Arayuz())
    assert _kartla(o, lambda x: x.cevapla(True, ["konusma", "baska"])) is True and o.secimler == {"konusma"}
    assert o.arayuz.kartlar[-1][2:] == ([("konusma", "Konuşmaları da sil")], ["Sil", "Silme"])
    assert _kartla(o, lambda x: x.cevapla(False, ["konusma"])) is False and o.secimler == set()
    assert _kartla(o, lambda x: x.sesli_cevap("evet")) is True and o.secimler == set()  # ses kutu işaretlemez


def test_hud_api_secimleri_iletir():
    from lotus.arayuz import Api
    api = object.__new__(Api)
    gelen = []
    api._onay = types.SimpleNamespace(cevapla=lambda evet, secimler=None, kimlik=None: gelen.append((evet, secimler)))
    api.onay(3, True, ["konusma"])
    api.onay(4, True)
    api.onay(5, False, "kötü")
    assert gelen == [(True, ["konusma"]), (True, []), (False, [])]


def test_kirli_turda_silme_kartinda_uyari():
    dis_icerik.kirlet()
    arayuz = _Arayuz()
    o = Onay(arayuz)
    h = _hafiza("Kedisinin adı Pamuk")
    a = _araclar(h, o)
    t = threading.Thread(target=lambda: a["hafizadan_sil"]("Pamuk"))
    t.start()
    for _ in range(200):
        if o.bekliyor:
            break
        time.sleep(0.01)
    o.cevapla(False)
    t.join(2)
    assert len(arayuz.kartlar) == 1 and arayuz.kartlar[0][1].startswith(dis_icerik.UYARI)
    assert arayuz.yalniz_tikla is True  # 1.4.3: geri alınamaz silme kartı yalnız tıklamayla
    assert len(Hafiza().kayitlar) == 1


def test_risk_siniflari_ve_kirliyken_son_soz_onay_ister():
    for ad in ("hafizadan_sil", "her_seyi_unut", "son_soyledigimi_unut"):
        assert dis_icerik.sinif(ad) == (dis_icerik.IC, dis_icerik.KALICI)
    assert dis_icerik.sinif("hafizami_goster") == (dis_icerik.IC, dis_icerik.YOK)
    gecmis = [("Sen", "kedimin adı Pamuk")]
    unutma.bagla(gecmis=gecmis)
    dis_icerik.kirlet()
    onay = SahteOnay(cevap=False)
    assert _araclar(Hafiza(), onay)["son_soyledigimi_unut"]() == dis_icerik.KIRLI_RED
    assert onay.kartlar[0]["baslik"] == "Lotus son söylediğini unutsun mu?" and gecmis == [("Sen", "kedimin adı Pamuk")]


# ---------------------------------------------------------------- bağlam yenileme


def test_klasik_sohbet_unutmadan_sonra_yeniden_kurulur(monkeypatch):
    from lotus import beyin
    b = object.__new__(beyin.Beyin)
    kurulan = []

    def yeni():
        b._nesil = durum.baglam_nesli
        kurulan.append(durum.baglam_nesli)
        b.sohbet = types.SimpleNamespace(get_history=lambda: [], send_message=lambda m: types.SimpleNamespace(text="ok"))
    monkeypatch.setattr(b, "_yeni_sohbet", yeni)
    monkeypatch.setattr(beyin.gorme if hasattr(beyin, "gorme") else types.SimpleNamespace(), "x", 1, raising=False)
    yeni()
    b._model = config.GEMINI_MODEL
    b._goruntulu = False
    try:
        b.sor_ham("merhaba")
    except Exception:
        pass
    assert kurulan == [0]
    durum.baglam_nesli += 1
    try:
        b.sor_ham("merhaba")
    except Exception:
        pass
    assert kurulan == [0, 1]


# ---------------------------------------------------------------- deneme modu


def _anlayici(h, onay):
    from lotus.deneme_modu import Anlayici
    return Anlayici(_araclar(h, onay))


@pytest.mark.parametrize("metin, arac", [
    ("bunu unut", "son_soyledigimi_unut"), ("son söylediğimi unut", "son_soyledigimi_unut"),
    ("az önce dediğimi unut", "son_soyledigimi_unut"), ("lütfen bunu unut", "son_soyledigimi_unut"),
    ("her şeyi unut", "her_seyi_unut"), ("hepsini unut", "her_seyi_unut"), ("hafızanı sıfırla", "her_seyi_unut"),
    ("Pamuk'u unut", "hafizadan_sil"), ("kahve bilgisini hafızandan sil ve unut", "hafizadan_sil"),
    ("hakkımda ne biliyorsun", "hafizami_goster"), ("hafızanda neler var", "hafizami_goster"),
])
def test_deneme_unut_niyetleri(metin, arac):
    n = _anlayici(Hafiza(), SahteOnay()).anla(metin)
    assert n.ad == "unut" and n.degerler["arac"] == arac, (metin, n)


def test_deneme_her_seyi_unut_ve_hakkimda_kartla():
    h = _hafiza("Kedisinin adı Pamuk")
    onay = SahteOnay(cevap=True)
    a = _anlayici(h, onay)
    assert a.cevapla("hakkımda ne biliyorsun") == "Hafızamda 1 bilgi ve 0 tercih var; listeyi ekranda gösterdim."
    assert "Kedisinin adı Pamuk" in onay.kartlar[-1]["ayrinti"]
    assert a.cevapla("her şeyi unut").startswith("Her şeyi unuttum: 1 kayıt silindi.")
    assert onay.kartlar[-1]["baslik"].startswith("Her şey unutulsun mu")


def test_deneme_pamugu_unut_kartla_ve_retle():
    h = _hafiza("Kedisinin adı Pamuk")
    onay = SahteOnay(cevap=False)
    assert _anlayici(h, onay).cevapla("Pamuk'u unut") == "Tamam, hiçbir şey silmedim."
    assert onay.kartlar[0]["baslik"] == "Hafızadan 1 kayıt silinsin mi?" and len(Hafiza().kayitlar) == 1


def test_deneme_hatirlatici_ve_hatirlama_etkilenmez():
    a = _anlayici(Hafiza(), SahteOnay())
    assert a.anla("hatırlatıcıları listele").ad == "hatirlatici_listesi"
    assert a.anla("kedimin adını hatırlıyor musun").ad == "hafiza_ara"
    assert a.anla("neler yapabilirsin").ad == "yardim"


# ---------------------------------------------------------------- kaynak satır referansı (yeniden açılış)


def test_kayit_kaynak_satir_referansi_metin_tasimaz(monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "kedimin adı Pamuk")
    h = Hafiza()
    _araclar(h, SahteOnay())["hafizaya_kaydet"]("Kedisinin adı Pamuk")
    ref = Hafiza().kayitlar[0]["kaynak_satir"]
    assert set(ref) == {"gun", "saat", "id"} and ref["gun"] == date.today().isoformat()
    assert re.fullmatch(r"\d\d:\d\d", ref["saat"]) and re.fullmatch(r"[0-9a-f]{12}", ref["id"])
    assert "amuk" not in json.dumps(ref)
    gecmis = uh.KayitliGecmis()
    gecmis.append(("Sen", "kedimin adı Pamuk"))
    assert uh._satirlar(date.today())[-1]["id"] == ref["id"]  # konuşma satırı aynı kimliği taşır


def test_yeniden_acildiktan_sonra_son_soz_kaydi_bulunur(monkeypatch):
    # 1. oturum: kullanıcı söyler, model kaydeder, Lotus cevap verir; sonra Lotus kapanır
    monkeypatch.setattr(durum, "kullanici_sozu", "kedimin adı Pamuk")
    gecmis = uh.KayitliGecmis()
    gecmis.append(("Sen", "kedimin adı Pamuk"))
    _araclar(Hafiza(), SahteOnay())["hafizaya_kaydet"]("Kedisinin adı Pamuk")
    gecmis.append(("Lotus", "Tamam."))
    Hafiza().ekle("Satranç sever")
    # 2. oturum: yeni süreç gibi her şey diskten yeniden kurulur
    yeni_gecmis = uh.KayitliGecmis()
    unutma.bagla(gecmis=yeni_gecmis)
    h = Hafiza()
    monkeypatch.setattr(durum, "kullanici_sozu", "son söylediğimi unut")
    sonuc = _araclar(h, SahteOnay())["son_soyledigimi_unut"]()
    assert "ondan kaydettiğim 1 hafıza bilgisini de sildim" in sonuc
    assert [k["bilgi"] for k in Hafiza().kayitlar] == ["Satranç sever"]
    assert uh._satirlar(date.today()) == []


def test_ayni_metin_baska_gun_kaydini_silmez(monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "kedimin adı Pamuk")
    h = Hafiza()
    _araclar(h, SahteOnay())["hafizaya_kaydet"]("Kedisinin adı Pamuk")
    h.kayitlar[0]["kaynak_satir"]["gun"] = "2026-01-01"  # dün söylenmiş gibi
    h.kayitlar[0]["kaynak_satir"]["id"] = uh.satir_kimligi("2026-01-01", "kedimin adı Pamuk")
    h._yaz()
    unutma.bagla(gecmis=[("Sen", "kedimin adı Pamuk")])
    monkeypatch.setattr(durum, "kullanici_sozu", "son söylediğimi unut")
    assert "hafıza bilgisini" not in _araclar(Hafiza(), SahteOnay())["son_soyledigimi_unut"]()
    assert len(Hafiza().kayitlar) == 1
