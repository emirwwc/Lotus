"""1.4.0 adım 6: geçmiş araması (lotus/arama.py) — Türkçe kök, tarih ifadeleri, VEYA + BM25, özet ve hafıza
sonuçları, unutulan/silinen satırların asla dönmemesi, FTS5 dizini (secure_delete bayt testi, bozuk dizin, sürüm)
ve FTS5 yoksa düz aramaya düşme. Yalnız geçici klasör."""
import json
from datetime import date, timedelta

import pytest

from lotus import arama, dis_icerik, durum, kalici, unutma
from lotus import hafiza as hm
from lotus import uzun_hafiza as uh
from lotus.hafiza import Hafiza
from lotus.onay import Hata

BUGUN = date.today()


@pytest.fixture(autouse=True)
def yollar(tmp_path, monkeypatch):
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
    dis_icerik.sifirla()


def _gun(n):
    return BUGUN - timedelta(days=n)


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


def _arac():
    u = uh.UzunHafiza(Hafiza())
    unutma.bagla(uzun=u)
    return {f.__name__: f for f in u.araclar()}, u


def _ara(sorgu, tarih=""):
    return str(_arac()[0]["konusma_gecmisinde_ara"](sorgu, tarih))


# ---------------------------------------------------------------- Türkçe kök


@pytest.mark.parametrize("grup", [
    ["kitap", "kitabı", "kitaplar", "kitaplarından", "kitabın", "KİTABI"],
    ["koşu", "koşmak", "koşuya", "koştum", "koşuyorum"],
    ["kedi", "kediden", "kedim", "kedisi", "kedimin", "kediler"],
    ["ağaç", "ağacı", "ağaçlar"],
    ["renk", "rengi", "renkler"],
    ["film", "filmi", "filmler", "filmde"],
    ["izledim", "izlemek", "izledik"],
])
def test_ayni_sozcugun_cekimleri_ayni_koke_duser(grup):
    """Kökler önek olarak eşleşir: en kısa kök ötekilerin hepsinin öneki olmalı (koş < koşu, koşt; 4 harf sınırı
    ve mastar istisnası yüzünden fiil çekimleri tek köke inmeyebilir)."""
    kokler = {w: arama.kok(w) for w in grup}
    en_kisa = min(kokler.values(), key=len)
    assert all(k.startswith(en_kisa) for k in kokler.values()), kokler


def test_kok_kisa_sozcukleri_asindirmaz():
    assert arama.kok("ada") == "ada" and arama.kok("su") == "su" and len(arama.kok("anne")) >= 3


def test_sorgu_kokleri_soru_ve_dolgu_sozcuklerini_atar():
    k = arama.kok
    assert arama.kokler("geçen hafta kediden bahsetmiş miydim", sorgu=True) == [k("geçen"), k("hafta"), k("kedi")]
    assert arama.kokler("bana hangi kitabı önermiştin", sorgu=True) == ["kitap", k("önermek")]


# ---------------------------------------------------------------- tarih ifadeleri

SALI = date(2026, 12, 22)  # salı


@pytest.mark.parametrize("ifade, bas, son", [
    ("dün ne konuştuk", "2026-12-21", "2026-12-21"),
    ("bugün", "2026-12-22", "2026-12-22"),
    ("evvelsi gün", "2026-12-20", "2026-12-20"),
    ("3 gün önce", "2026-12-19", "2026-12-19"),
    ("üç gün önce", "2026-12-19", "2026-12-19"),
    ("geçen hafta kedi", "2026-12-14", "2026-12-20"),
    ("bu hafta", "2026-12-21", "2026-12-22"),
    ("2 hafta önce", "2026-12-07", "2026-12-13"),
    ("son 7 gün", "2026-12-16", "2026-12-22"),
    ("bu ay", "2026-12-01", "2026-12-22"),
    ("geçen ay", "2026-11-01", "2026-11-30"),
    ("Kasım'da ne izledim", "2026-11-01", "2026-11-30"),
    ("kasım ayında", "2026-11-01", "2026-11-30"),
    ("Ocak'ta", "2026-01-01", "2026-01-31"),
    ("Şubat 2025'te", "2025-02-01", "2025-02-28"),
    ("geçen yıl", "2025-01-01", "2025-12-31"),
    ("2026-11-03", "2026-11-03", "2026-11-03"),
    ("2026-10", "2026-10-01", "2026-10-31"),
])
def test_tarih_ifadeleri(ifade, bas, son):
    b, s, _ = arama.tarih_araligi(ifade, SALI)
    assert (b.isoformat(), s.isoformat()) == (bas, son)


def test_tarih_sozcukleri_sorgudan_cikar_ve_ciplak_ay_icerik_sayilir():
    b, s, kalan = arama.tarih_araligi("geçen hafta kediden bahsetmiş miydim", SALI)
    assert "hafta" not in kalan and "kediden" in kalan
    assert arama.tarih_araligi("annemin doğum günü 14 Mart", SALI)[0] is None  # içerik, süzgeç değil
    assert arama.tarih_araligi("mart", SALI, ciplak_ay=True)[0] == date(2026, 3, 1)  # modelin ayrı tarih argümanı


# ---------------------------------------------------------------- arama sonuçları


def _ornek_veri():
    _yaz(_gun(9), [("Sen", "Lotus, bizim kedi Pamuk bugün yine perdeye tırmandı"), ("Lotus", "Pamuk'un enerjisi bitmiyor.")])
    _yaz(_gun(4), [("Sen", "Bana bir bilim kurgu kitabı öner"), ("Lotus", "Mülksüzler'i öneririm.")])
    _yaz(_gun(2), [("Sen", "Yarın sabah koşuya çıkacağım, 5 kilometre hedefim"), ("Lotus", "Başarılar!")])
    _yaz(_gun(1), [("Sen", "Dün akşam Interstellar'ı izledim"), ("Lotus", "Muhteşem bir film.")])


@pytest.mark.parametrize("sorgu, beklenen", [
    ("kitap öner", "Sen: Bana bir bilim kurgu kitabı öner"), ("kitaplar", "kitabı öner"),
    ("koşmak", "koşuya çıkacağım"), ("kediden bahsetmiş", "kedi Pamuk"), ("film izledim", "Interstellar"),
    ("ONERI KITAP", "kitabı öner"),
])
def test_turkce_eslestirme_ilk_sonuc(sorgu, beklenen):
    _ornek_veri()
    ilk = _ara(sorgu).splitlines()[0]
    assert beklenen in ilk, (sorgu, ilk)
    assert ilk.startswith("[konuşma] ")


def test_veya_ve_bm25_iki_kelimeyi_tasiyan_once():
    _yaz(_gun(3), [("Sen", "kitap okudum"), ("Sen", "bir kitap öner"), ("Sen", "film öner")])
    satirlar = [s for s in _ara("kitap öner").splitlines() if not s.startswith("    →")]
    assert "bir kitap öner" in satirlar[0] and len(satirlar) == 3


def test_en_fazla_on_sonuc_gun_ve_saatle():
    _yaz(_gun(1), [("Sen", f"kedi notu {i}") for i in range(30)])
    satirlar = [s for s in _ara("kedi").splitlines() if not s.startswith("    →")]
    assert len(satirlar) == 10 and all(s.startswith(f"[konuşma] {_gun(1).isoformat()} 20:00 Sen: ") for s in satirlar)


def test_cevap_ayrica_tekrarlanmaz():
    _yaz(_gun(1), [("Sen", "bir kitap öner"), ("Lotus", "Bu kitabı öneririm.")])
    sonuc = _ara("kitap öner")
    assert sonuc.count("Bu kitabı öneririm") == 1 and "\n    → Lotus: Bu kitabı öneririm." in sonuc


def test_tarih_suzgeci_sorgu_icinden_ve_ayri_argumanla():
    _yaz(_gun(40), [("Sen", "kedim çok yaramaz")])
    _yaz(_gun(1), [("Sen", "kedim uyuyor")])
    assert "uyuyor" in _ara("dün kedi") and "yaramaz" not in _ara("dün kedi")
    ay = (BUGUN.replace(day=1) - timedelta(days=1))
    if (BUGUN - _gun(40)).days and _gun(40).month == ay.month:
        assert "yaramaz" in _ara("kedi", "geçen ay")
    assert "uyuyor" in _ara("kedi", _gun(1).isoformat()) and "yaramaz" not in _ara("kedi", _gun(1).isoformat())
    assert isinstance(_arac()[0]["konusma_gecmisinde_ara"]("kedi", "yarın öbür gün"), Hata)
    assert "arasında) bununla ilgili bir şey bulunamadı" in _ara("köpek", "bu hafta")


def test_yalniz_tarih_verilince_o_gunun_ozeti_ve_satirlari():
    _yaz(_gun(1), [("Sen", "merhaba"), ("Lotus", "Selam!")])
    kalici.yaz(uh.OZETLER, {_gun(1).isoformat(): {"ozet": "Selamlaşıldı.", "satir": 2}})
    sonuc = _ara("dün ne konuştuk")
    assert sonuc.splitlines()[0] == f"[günlük özet] {_gun(1).isoformat()}: Selamlaşıldı." and "Selam!" in sonuc


def test_ozet_ve_hafiza_da_aranir_turu_belli():
    kalici.yaz(uh.OZETLER, {_gun(5).isoformat(): {"ozet": "Kullanıcı satranç turnuvasından bahsetti.", "satir": 4}})
    h = Hafiza()
    h.ekle("Satranç kulübüne gidiyor")
    h.ekle("Satranç oynarken müzik dinlemez", tur="tercih")
    sonuc = _ara("satranç")
    assert f"[günlük özet] {_gun(5).isoformat()}: Kullanıcı satranç turnuvasından" in sonuc
    assert "[hafıza · bilgi] Satranç kulübüne gidiyor" in sonuc and "[hafıza · tercih] Satranç oynarken" in sonuc


def test_dis_icerik_satiri_isaretlenir():
    _yaz(_gun(1), [("Sen", "haberleri ara"), ("Lotus", "Habere göre deprem oldu.", {"dis": True})])
    sonuc = _ara("deprem")
    assert "[konuşma · dış içerik]" in sonuc and "Habere göre deprem" in sonuc


def test_doksan_gun_siniri_kalkti():
    _yaz(_gun(400), [("Sen", "zeplin müzesine gittim")])
    assert "zeplin müzesine" in _ara("zeplin")


# ---------------------------------------------------------------- unutulan / silinen asla dönmez


def test_unutuldu_satiri_donmez():
    _yaz(_gun(1), [("Sen", "kedimin adı Pamuk", {"unutuldu": True}), ("Sen", "kedim uyuyor")])
    sonuc = _ara("kedi Pamuk")
    assert "Pamuk" not in sonuc and "uyuyor" in sonuc


def test_dizin_geride_kalsa_bile_unutulan_ve_silinen_donmez(monkeypatch):
    yol1 = _yaz(_gun(2), [("Sen", "kedimin adı Pamuk"), ("Sen", "kedim uyuyor")])
    yol2 = _yaz(_gun(1), [("Sen", "Pamuk mama yedi")])
    assert "Pamuk mama" in _ara("Pamuk") and "adı Pamuk" in _ara("Pamuk")
    monkeypatch.setattr(arama, "_senkronla", lambda con, zorla=(): 0)  # dizin bilerek eski kalsın
    satirlar = uh._satirlar(_gun(2))
    satirlar[0]["unutuldu"] = True
    yol1.write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in satirlar), encoding="utf-8")
    yol2.unlink()
    assert "Pamuk" not in _ara("Pamuk")


def test_silinen_gun_donmez():
    _yaz(_gun(1), [("Sen", "kedimin adı Pamuk")])
    a, _ = _arac()
    assert "Pamuk" in a["konusma_gecmisinde_ara"]("Pamuk")

    class Evet:
        def iste(self, *a, **k):
            return True
    u = uh.UzunHafiza(Hafiza())
    sil = {f.__name__: f for f in u.araclar(Evet())}["konusma_gecmisini_sil"]
    assert sil("dün") == "Konuşma geçmişi silindi."
    assert "bulunamadı" in a["konusma_gecmisinde_ara"]("Pamuk")


# ---------------------------------------------------------------- dizin: gizlilik (bayt testi)

GIZLI = "Zümrütkanatlı"


def _dizin_baytlari():
    yollar = [arama.DOSYA.with_name(arama.DOSYA.name + ek) for ek in ("", "-journal", "-wal", "-shm")]
    return b"".join(y.read_bytes() for y in yollar if y.exists())


def _gizli_dizinde():
    kok = arama.kok(GIZLI).encode()
    return kok in _dizin_baytlari()


class _SahteOnay:
    def __init__(self, secilecek=()):
        self.secilecek, self.secimler = set(secilecek), set()

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90, secenekler=None, etiketler=None):
        self.secimler = {a for a, _ in secenekler or []} & self.secilecek
        return True


def _hazirla_gizli():
    _yaz(_gun(1), [("Sen", f"benim kuşumun adı {GIZLI}"), ("Lotus", "Ne güzel bir ad."), ("Sen", "saat kaç")])
    _yaz(_gun(2), [("Sen", "yarın hava nasıl")])
    h = Hafiza()
    h.ekle(f"Kuşunun adı {GIZLI}")
    _arac()
    assert GIZLI in _ara(GIZLI)
    assert _gizli_dizinde()  # ön koşul: kök gerçekten dizinde
    return h


@pytest.mark.parametrize("konusmayi_da_sil", [False, True])
def test_unutulan_metin_dizin_dosyasinin_baytlarinda_kalmaz(konusmayi_da_sil):
    h = _hazirla_gizli()
    from lotus.araclar import araclari_olustur
    a = {f.__name__: f for f in araclari_olustur(h, _SahteOnay({"konusma"} if konusmayi_da_sil else ()))}
    a["hafizadan_sil"](GIZLI)
    assert not _gizli_dizinde()  # hemen: arama yapılmadan önce
    assert GIZLI not in _ara(GIZLI)
    assert "hava nasıl" in _ara("hava")  # dizin hâlâ çalışıyor


def test_konusma_gunu_silinince_dizinden_de_siliniyor():
    _hazirla_gizli()

    class Evet:
        def iste(self, *a, **k):
            return True
    sil = {f.__name__: f for f in uh.UzunHafiza(Hafiza()).araclar(Evet())}["konusma_gecmisini_sil"]
    sil(_gun(1).isoformat())
    hm.DOSYA.unlink()
    arama.guncelle(buyuk=True)
    assert not _gizli_dizinde()


def test_her_seyi_unut_ve_konusmalar_dizin_dosyasini_siler():
    h = _hazirla_gizli()
    from lotus.araclar import araclari_olustur
    a = {f.__name__: f for f in araclari_olustur(h, _SahteOnay({"konusma"}))}
    a["her_seyi_unut"]()
    assert not arama.DOSYA.exists() and _dizin_baytlari() == b""


def test_her_seyi_unut_konusmalar_kalsa_da_dizinden_cikar():
    h = _hazirla_gizli()
    from lotus.araclar import araclari_olustur
    {f.__name__: f for f in araclari_olustur(h, _SahteOnay())}["her_seyi_unut"]()
    assert not _gizli_dizinde() and "bulunamadı" in _ara(GIZLI)


def test_son_soyledigimi_unut_dizinden_de_siler(monkeypatch):
    _hazirla_gizli()
    gecmis = [("Sen", f"benim kuşumun adı {GIZLI}"), ("Lotus", "Ne güzel bir ad.")]
    unutma.bagla(gecmis=gecmis)
    yol = _yaz(BUGUN, gecmis)
    assert yol.exists() and GIZLI in _ara(GIZLI, "bugün")
    from lotus.araclar import araclari_olustur
    {f.__name__: f for f in araclari_olustur(Hafiza(), _SahteOnay())}["son_soyledigimi_unut"]()
    assert GIZLI not in _ara(GIZLI, "bugün")


# ---------------------------------------------------------------- dizin: bozulma, sürüm, FTS5 yok


def test_bozuk_dizin_silinip_yeniden_kurulur():
    _ornek_veri()
    assert "Interstellar" in _ara("film")
    arama.DOSYA.write_bytes(b"bu bir sqlite dosyasi degil" * 100)
    assert "Interstellar" in _ara("film")
    import sqlite3
    con = sqlite3.connect(arama.DOSYA)
    assert con.execute("SELECT count(*) FROM belge").fetchone()[0] > 0
    con.close()


def test_surum_degisirse_yeniden_kurulur(monkeypatch):
    _ornek_veri()
    _ara("film")
    monkeypatch.setattr(arama, "ARAMA_SURUMU", "999")
    assert "Interstellar" in _ara("film")
    import sqlite3
    con = sqlite3.connect(arama.DOSYA)
    assert con.execute("SELECT v FROM meta WHERE k='surum'").fetchone()[0] == "999"
    con.close()


def test_fts5_yoksa_duz_aramaya_duser_ve_ayni_sonuclari_verir(monkeypatch):
    _ornek_veri()
    h = Hafiza()
    h.ekle("Satranç kulübüne gidiyor")
    beklenen = {q: _ara(q) for q in ("kitap öner", "koşmak", "dün film", "satranç")}
    monkeypatch.setattr(arama, "_FTS_SQL", "CREATE VIRTUAL TABLE IF NOT EXISTS belge USING fts_yok_modul(kokler)")
    monkeypatch.setattr(arama, "_fts_yok", False)
    arama._dosyalari_sil()
    for q, b in beklenen.items():
        assert _ara(q).splitlines()[0] == b.splitlines()[0], q
    assert arama._fts_yok is True and not arama.DOSYA.exists()
    _yaz(_gun(1), [("Sen", "kedimin adı Boncukkuyruk", {"unutuldu": True})])
    assert "bulunamadı" in _ara("Boncukkuyruk")


def test_dizin_yazilamazsa_duz_arama(monkeypatch):
    _ornek_veri()

    def ac():
        raise OSError("disk dolu")
    monkeypatch.setattr(arama, "_ac", ac)
    assert "kitabı öner" in _ara("kitap")


def test_paketteki_sqlite_fts5_kontrolu_betigi():
    """Derleme kontrolü (paket/fts5_kontrolu.py) bu ortamın SQLite'ıyla FTS5 + secure-delete'i doğrular."""
    import subprocess
    import sys
    from pathlib import Path
    betik = Path(__file__).resolve().parents[1] / "paket" / "fts5_kontrolu.py"
    import sqlite3
    dll = Path(sqlite3.__file__).resolve().parents[1].parent / "DLLs" / "sqlite3.dll"
    if not dll.exists():
        pytest.skip("sqlite3.dll bulunamadı")
    sonuc = subprocess.run([sys.executable, str(betik), str(dll.parent)], capture_output=True, text=True, timeout=60)
    assert sonuc.returncode == 0, sonuc.stdout + sonuc.stderr
    assert "FTS5 var" in sonuc.stdout


# ---------------------------------------------------------------- kök: 4 harf sınırı, istisnalar, tek arama yolu


@pytest.mark.parametrize("sozcuk, kok", [
    ("hafta", "hafta"), ("haftalar", "hafta"), ("haftada", "hafta"), ("haftalık", "hafta"),
    ("para", "para"), ("paralar", "para"), ("kitap", "kitap"), ("kitaplarından", "kitap"),
    ("telefonu", "telefon"), ("telefonlar", "telefon"), ("kahveyi", "kahve"), ("pazartesiye", "pazartesi"),
])
def test_istisna_listesi_fazla_kisaltmayi_onler(sozcuk, kok):
    assert arama.kok(sozcuk) == kok


@pytest.mark.parametrize("sozcuk", ["kediden", "evlerimizden", "annemin", "okula", "rengi", "izledim", "masada"])
def test_kok_dort_harfin_altina_inmez(sozcuk):
    assert len(arama.kok(sozcuk)) >= 4


@pytest.mark.parametrize("sozcuk", ["ev", "su", "ada", "evde", "çay", "kedi"])
def test_kisa_sozcuk_oldugu_gibi_kalir(sozcuk):
    assert arama.kok(sozcuk) == arama.sade(sozcuk)


def test_mastar_uc_harfli_fiil_koku_birakabilir():
    assert arama.kok("koşmak") == "kos" and arama.kok("gelmek") == "gel"
    _yaz(_gun(1), [("Sen", "yarın koşuya çıkacağım")])
    assert "koşuya" in _ara("koşmak")


def test_hafizada_ara_ayni_kok_bulucu_ve_bm25():
    from lotus.araclar import araclari_olustur
    h = Hafiza()
    h.ekle("En sevdiği kitap Dune")
    h.ekle("Kitapçıya her cuma gider")
    h.ekle("Haftada üç gün yüzer")
    ara = {f.__name__: f for f in araclari_olustur(h, None)}["hafizada_ara"]
    assert "Dune" in ara("kitabımı hatırlıyor musun").splitlines()[0]
    assert "yüzer" in ara("haftalık spor")
    assert "bulunamadı" not in ara("kitaplar") and "Dune" in ara("kitaplar")
    # sabit 4 harflik kesme kalktı: tam kök döner ("kita" değil)
    assert hm.kokler("kitaplarım") == {"kitap"} and hm.kokler("telefonumu") == {"telefon"}


def test_talimat_bulunamazsa_yeniden_arama_kuralini_soyler():
    from lotus import beyin
    metin = " ".join(beyin.SISTEM.split())
    assert "sonuç çıkmazsa bir kez eşanlamlı ya da başka kelimelerle yeniden ara, yine yoksa bilmediğini söyle" in metin
