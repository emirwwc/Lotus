"""Konuşma kayıtlarında hassas parça maskeleme (yardimci.hassas_maskele, uzun_hafiza.KayitliGecmis) ve
eski kayıt temizlik betiği (scripts/eski_kayit_temizle.py). Bütün dosyalar geçici klasörde."""
import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from lotus import durum, hafiza as hm, uzun_hafiza as uh
from lotus.hafiza import Hafiza
from lotus.yardimci import MASKE, hassas_maskele

KOK = Path(__file__).resolve().parent.parent

# (metin, gizlenmesi gerekenler, kalması gerekenler)
ORNEKLER = [
    ("Banka şifrem 4821, yarın ara", ["4821"], ["Banka şifrem", "yarın ara"]),
    ("4821 benim şifrem", ["4821"], ["benim şifrem"]),
    ("Wi-Fi şifresi kediler2020 olsun. Sonra film açalım.", ["kediler2020"],
     ["Wi-Fi şifresi", "olsun.", "Sonra film açalım."]),
    ("Wifi şifresi kediseverim", ["kediseverim"], ["Wifi şifresi"]),          # rakamsız şifre de gizlenir
    ("Şifrem kedi ve 1234, sakın söyleme", ["kedi", "1234"], ["sakın söyleme"]),
    ("PIN kodu 4455", ["4455"], ["PIN"]),
    ("TC kimlik numaram 12345678901 ve adım Emir", ["12345678901"], ["adım Emir"]),
    ("Kimliğim 123 456 789 01 diye geçiyor", ["123 456 789 01"], ["Kimliğim", "diye geçiyor"]),
    ("Kartım 4111 1111 1111 1111, son kullanma yok", ["4111 1111 1111 1111"], ["Kartım", "son kullanma"]),
    ("Kart: 4111-1111-1111-1111", ["4111-1111-1111-1111"], ["Kart"]),
    ("Ödemeyi TR33 0006 1005 1978 6457 8413 26 hesabına yap", ["TR33", "0006 1005 1978 6457 8413 26"],
     ["Ödemeyi", "hesabına yap"]),
    ("IBAN'ım tr330006100519786457841326", ["tr330006100519786457841326"], ["IBAN"]),
    ("Numaram 0532 123 45 67, ara beni", ["0532 123 45 67"], ["Numaram", "ara beni"]),  # bilinçli fazla eleme
    ("ŞİFREM: Ankara1923!", ["Ankara1923"], ["ŞİFREM"]),
    ("Parolası gizli bir kelime: kedi", ["gizli bir kelime", "kedi"], ["Parolası"]),
]


@pytest.mark.parametrize("metin, gizli, kalan", ORNEKLER)
def test_sadece_hassas_parca_maskelenir(metin, gizli, kalan):
    sonuc = hassas_maskele(metin)
    assert MASKE in sonuc
    for g in gizli:
        assert g not in sonuc, (g, sonuc)
    for k in kalan:
        assert k in sonuc, (k, sonuc)


@pytest.mark.parametrize("metin", ["Bugün hava nasıl?", "Saat 7'de uyandır", "2026-05-05 tarihinde doğum günüm",
                                   "Bana 3 film öner", "İstanbul'da 15 derece", ""])
def test_masum_metin_degismez(metin):
    assert hassas_maskele(metin) == metin


def test_maskeleme_turkce_buyuk_harf_ve_ayrik_yazim():
    assert "1234" not in hassas_maskele("ŞİFRE 1234")
    assert "1234" not in hassas_maskele("ŞİFRE 1234")  # ayrık yazılmış Ş ve İ


# ---------------------------------------------------------------- konuşma kaydı ve geçmiş arama


@pytest.fixture
def gecici(monkeypatch, tmp_path):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "ozetler.json")
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    return tmp_path


def test_konusma_kaydina_hassas_parca_yazilmaz(gecici):
    g = uh.KayitliGecmis()
    g.append(("Sen", "Lotus, banka şifrem 4821, bunu unutma"))
    g.append(("Lotus", "Kart numaran 4111 1111 1111 1111 olarak geçiyor, saklamamanı öneririm."))
    g.append(("Sen", "Yarın saat 9'da toplantı var"))
    dosya = (uh.KLASOR / f"{date.today().isoformat()}.jsonl").read_text(encoding="utf-8")
    assert "4821" not in dosya and "4111" not in dosya
    satirlar = [json.loads(s)["metin"] for s in dosya.splitlines()]
    assert satirlar[0] == f"Lotus, banka şifrem {MASKE}, bunu unutma"
    assert "saklamamanı öneririm" in satirlar[1]
    assert satirlar[2] == "Yarın saat 9'da toplantı var"
    assert g[0] == ("Sen", "Lotus, banka şifrem 4821, bunu unutma")  # bellekteki sohbet bağlamı aynen kalır
    assert "4821" not in str(list(uh.KayitliGecmis()))  # yeniden açılınca diskten maskeli hali yüklenir


def test_gecmis_arama_maskeli_metni_dondurur(gecici):
    g = uh.KayitliGecmis()
    g.append(("Sen", "Banka hesabım TR33 0006 1005 1978 6457 8413 26, maaş oraya yatıyor"))
    g.append(("Lotus", "Tamam, maaş hesabını not etmeyeceğim."))
    u = uh.UzunHafiza(Hafiza())
    a = {f.__name__: f for f in u.araclar(None)}
    sonuc = a["konusma_gecmisinde_ara"]("maaş")
    assert "maaş oraya yatıyor" in sonuc and MASKE in sonuc
    assert "TR33" not in sonuc and "8413" not in sonuc
    gun = a["gecmis_gunu_hatirla"]("bugün")
    assert MASKE in gun and "8413" not in gun


# ---------------------------------------------------------------- scripts/eski_kayit_temizle.py


@pytest.fixture(scope="module")
def betik():
    spec = importlib.util.spec_from_file_location("eski_kayit_temizle", KOK / "scripts" / "eski_kayit_temizle.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _eski_veri(klasor: Path) -> dict:
    """Süzgeçten önce yazılmış gibi hassas bilgi içeren sahte bir veri klasörü."""
    (klasor / "konusmalar").mkdir(parents=True)
    hafiza = [{"bilgi": "Kedileri sever", "tarih": "2026-01-01"},
              {"bilgi": "Banka şifresi 4821", "tarih": "2026-01-02"},
              {"bilgi": "Bilim kurgu sever", "tarih": "2026-01-03"},
              {"bilgi": "TC kimlik no 12345678901", "tarih": "2026-01-04"}]
    ozetler = {"2026-01-01": {"ozet": "Film konuştuk. Kart numarası 4111 1111 1111 1111 dedi.", "satir": 4},
               "2026-01-02": {"ozet": "Hava durumunu sordu.", "satir": 4}}
    satirlar = [{"saat": "10:00", "kim": "Sen", "metin": "Merhaba"},
                {"saat": "10:01", "kim": "Sen", "metin": "PIN kodum 4455, unutma"},
                {"saat": "10:02", "kim": "Lotus", "metin": "Tamam."}]
    (klasor / "hafiza.json").write_text(json.dumps(hafiza, ensure_ascii=False), encoding="utf-8")
    (klasor / "ozetler.json").write_text(json.dumps(ozetler, ensure_ascii=False), encoding="utf-8")
    jsonl = "\n".join(json.dumps(s, ensure_ascii=False) for s in satirlar) + "\nbozuk satır\n"
    (klasor / "konusmalar" / "2026-01-01.jsonl").write_text(jsonl, encoding="utf-8")
    (klasor / "konusmalar" / "2026-01-02.jsonl").write_text(
        json.dumps({"saat": "09:00", "kim": "Sen", "metin": "Günaydın"}) + "\n", encoding="utf-8")
    return {p.relative_to(klasor).as_posix(): p.read_bytes() for p in klasor.rglob("*") if p.is_file()}


GIZLILER = ("4821", "12345678901", "4111", "4455")


def test_varsayilan_hicbir_sey_degistirmez_ve_icerik_yazmaz(betik, tmp_path, capsys):
    once = _eski_veri(tmp_path)
    assert betik.main(["--klasor", str(tmp_path)]) == 0
    cikti = capsys.readouterr().out
    sonra = {p.relative_to(tmp_path).as_posix(): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert sonra == once  # tek bayt bile değişmedi, yedek de oluşmadı
    for g in GIZLILER + ("şifresi", "Kart numarası", "PIN kodum"):
        assert g not in cikti, g
    assert "hafiza.json: 2 kayıt (2., 4. kayıt) silinecek" in cikti
    assert "ozetler.json: 1 günün özeti (2026-01-01) temizlenecek" in cikti
    assert "2026-01-01.jsonl: 1 satır (2. satır; 1 okunamayan satıra dokunulmaz) maskelenecek" in cikti
    assert "2026-01-02.jsonl" not in cikti  # temiz dosya listelenmez
    assert "Hiçbir şey değiştirilmedi" in cikti


def test_uygula_once_yedek_alir_sonra_temizler(betik, tmp_path, capsys):
    once = _eski_veri(tmp_path)
    betik.main(["--klasor", str(tmp_path), "--uygula"])
    cikti = capsys.readouterr().out
    for g in GIZLILER:
        assert g not in cikti
    # yedekler birebir eski içerik
    assert (tmp_path / "hafiza.json.yedek").read_bytes() == once["hafiza.json"]
    assert (tmp_path / "ozetler.json.yedek").read_bytes() == once["ozetler.json"]
    assert (tmp_path / "konusmalar" / "2026-01-01.jsonl.yedek").read_bytes() == once["konusmalar/2026-01-01.jsonl"]
    assert not (tmp_path / "konusmalar" / "2026-01-02.jsonl.yedek").exists()  # temiz dosyaya dokunulmaz
    # temizlenmiş içerik
    hafiza = json.loads((tmp_path / "hafiza.json").read_text(encoding="utf-8"))
    assert [k["bilgi"] for k in hafiza] == ["Kedileri sever", "Bilim kurgu sever"]
    ozetler = json.loads((tmp_path / "ozetler.json").read_text(encoding="utf-8"))
    assert ozetler["2026-01-01"]["ozet"] == "Film konuştuk." and ozetler["2026-01-02"]["ozet"] == "Hava durumunu sordu."
    jsonl = (tmp_path / "konusmalar" / "2026-01-01.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(jsonl[1])["metin"] == f"PIN {MASKE}, unutma"
    assert json.loads(jsonl[0])["metin"] == "Merhaba" and jsonl[3] == "bozuk satır"
    assert (tmp_path / "konusmalar" / "2026-01-02.jsonl").read_bytes() == once["konusmalar/2026-01-02.jsonl"]
    for p in tmp_path.rglob("*"):
        if p.is_file() and not p.name.endswith(".yedek"):
            assert not any(g in p.read_text(encoding="utf-8") for g in GIZLILER), p
    assert not list(tmp_path.rglob("*.tmp"))
    # Lotus temizlenmiş dosyaları okuyabiliyor; yedekler konuşma listesine karışmıyor
    assert sorted(p.name for p in (tmp_path / "konusmalar").glob("*.jsonl")) == ["2026-01-01.jsonl",
                                                                                 "2026-01-02.jsonl"]


def test_uygula_ikinci_kez_calisinca_bir_sey_bulmaz_ve_yedegi_ezmez(betik, tmp_path, capsys):
    once = _eski_veri(tmp_path)
    betik.main(["--klasor", str(tmp_path), "--uygula"])
    capsys.readouterr()
    betik.main(["--klasor", str(tmp_path), "--uygula"])
    assert "bulunamadı" in capsys.readouterr().out
    assert (tmp_path / "hafiza.json.yedek").read_bytes() == once["hafiza.json"]  # ilk yedek korunur


def test_yedek_varsa_ustune_yazmaz(betik, tmp_path):
    _eski_veri(tmp_path)
    (tmp_path / "hafiza.json.yedek").write_text("önceki yedek", encoding="utf-8")
    betik.main(["--klasor", str(tmp_path), "--uygula"])
    assert (tmp_path / "hafiza.json.yedek").read_text(encoding="utf-8") == "önceki yedek"
    assert list(tmp_path.glob("hafiza.json.yedek-*"))


def test_bozuk_dosya_atlanir(betik, tmp_path, capsys):
    _eski_veri(tmp_path)
    (tmp_path / "hafiza.json").write_text("{bozuk", encoding="utf-8")
    betik.main(["--klasor", str(tmp_path), "--uygula"])
    assert "hafiza.json: okunamadı" in capsys.readouterr().out
    assert (tmp_path / "hafiza.json").read_text(encoding="utf-8") == "{bozuk"


def test_varsayilan_klasorler_testte_kullanilmaz(betik):
    """Güvenlik: testler betiği hep --klasor ile çalıştırır; varsayılan liste sadece gerçek konumları gösterir."""
    for k in betik.varsayilan_klasorler():
        assert k.name == "veri"


def test_kelimeye_bitisik_hassas_kelime_de_yakalanir():
    """'netflixşifresi' gibi bitişik yazımda da değer gizlenir, kelime kalır."""
    from lotus.yardimci import hassas_maskele
    m = hassas_maskele("netflixşifresi: kedi123 tamam mı")
    assert "kedi123" not in m and "netflixşifresi" in m


@pytest.mark.parametrize("olay", [(), ("hatirlatma",), ("bilinmeyen", "x")])
def test_bilinmeyen_ya_da_eksik_olay_modele_gitmez(olay):
    from lotus.yardimci import sistem_mesaji
    assert sistem_mesaji(olay) is None


# ---------------------------------------------------------------- 1.3.0: e-posta ve cep telefonu


@pytest.mark.parametrize("metin, gizli", [
    ("mailim ayse.kaya@ornek.com.tr bunu yaz", "ayse.kaya@ornek.com.tr"),
    ("numaram 532 111 22 33 ara beni", "532 111 22 33"),
    ("0 (532) 111-22-33 numaralı hat", "(532) 111-22-33"),
    ("+90 532 1112233 Ahmet'in", "532 1112233"),
    ("ev 0532.111.22.33", "111.22.33"),
])
def test_eposta_ve_cep_telefonu_maskelenir(metin, gizli):
    m = hassas_maskele(metin)
    assert gizli not in m and MASKE in m


@pytest.mark.parametrize("metin", ["saat 15:30'da", "2026 yılında 5 kişi geldi", "fiyatı 5321 TL", "@lotus selam",
                                   "puan 532-111"])
def test_telefon_benzeri_olmayanlar_degismez(metin):
    assert hassas_maskele(metin) == metin


def test_konusma_kaydina_eposta_ve_telefon_yazilmaz(gecici):
    g = uh.KayitliGecmis()
    g.append(("Sen", "Ahmet'in numarası 0532 111 22 33, maili ahmet@ornek.com"))
    dosya = (uh.KLASOR / f"{date.today().isoformat()}.jsonl").read_text(encoding="utf-8")
    assert "111 22 33" not in dosya and "ahmet@ornek.com" not in dosya and "Ahmet'in numarası" in dosya
    assert g[0][1].endswith("ahmet@ornek.com")  # bellekteki sohbet bağlamı aynen
