"""1.3.0 hassas veri denetimi kararları:
- log'a Lotus'a söylenmemiş duyulan cümleler ve hafıza bilgisi yazılmaz (yalnız karakter sayısı); HUD aynen gösterir,
- notlar, yapılacaklar, hatırlatıcılar hafıza gibi hassas bilgiyi (şifre/PIN, kimlik/kart no, IBAN) reddeder.
Gerçek veri klasörüne, mikrofona ya da modele dokunulmaz."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from lotus.onay import Hata
from lotus.yardimci import HASSAS_KAYIT_RED
from lotus.yetenekler import notlar as notlar_modulu

KOK = Path(__file__).resolve().parent.parent
GIZLI = "annemi aradın mı bugün doktor"


# ---------------------------------------------------------------- notlar ve yapılacaklar


@pytest.fixture
def notlar(monkeypatch, tmp_path):
    monkeypatch.setattr(notlar_modulu, "DOSYA", tmp_path / "notlar.json")
    n = notlar_modulu.Notlar()
    return n, {f.__name__: f for f in n.araclar()}


RED = ["şifrem 4821", "banka şifrem 4821", "parolam: kedi123", "wifi şifresi elma2024", "Netflix parolası kedi123",
       "telefon PIN'im 0000", "pin kodu 1234", "parolam kedi",
       "TC kimlik no 10000000146", "annemin kimliği 10000000146",  # geçerli test TC'si (kontrol haneleri tutar)
       "kart numaram 4111 1111 1111 1111", "4111-1111-1111-1111",  # Luhn'dan geçer
       "IBAN TR33 0006 1005 1978 6457 8413 26", "maaş hesabı tr330006100519786457841326"]
KABUL = ["annemin numarası 0532 111 22 33", "wifi şifresini değiştir", "yarın PIN kodunu yenile",
         "kargo takip 12345678901", "fatura no 2026000012345", "şifremi unuttum, bankayı ara",
         "banka şifremi yenile", "şifremi 3 gün sonra değiştir", "PIN kodumu değiştir", "wifi şifresi değişti",
         "Ahmet'in maili ahmet@ornek.com", "süt ve ekmek al"]


@pytest.mark.parametrize("metin", RED)
def test_kayit_siri_reddedilir(metin):
    from lotus.yardimci import kayit_siri_mi
    assert kayit_siri_mi(metin)


@pytest.mark.parametrize("metin", KABUL)
def test_sirsiz_not_reddedilmez(metin):
    from lotus.yardimci import kayit_siri_mi
    assert not kayit_siri_mi(metin)


@pytest.mark.parametrize("metin", ["12345678901", "01234567890", "10000000147"])  # kontrol hanesi tutmaz / 0 ile başlar
def test_gecersiz_tc_reddedilmez(metin):
    from lotus.yardimci import kayit_siri_mi
    assert not kayit_siri_mi(f"numara {metin}")


def test_kart_numarasi_luhn_tutmazsa_reddedilmez():
    from lotus.yardimci import kayit_siri_mi
    assert kayit_siri_mi("4111 1111 1111 1111") and not kayit_siri_mi("4111 1111 1111 1112")


def test_genis_suzgec_degismedi():
    """Hafıza, günlük özet ve maskeleme geniş süzgeci (hassas_bilgi_mi) kullanmaya devam eder."""
    from lotus.yardimci import hassas_bilgi_mi
    for metin in ("wifi şifresini değiştir", "kargo takip 12345678901", "annemin numarası 0532 111 22 33"):
        assert hassas_bilgi_mi(metin), metin


@pytest.mark.parametrize("metin", KABUL)
def test_sirsiz_not_ve_is_kaydedilir_telefon_eposta_kalir(notlar, metin):
    n, a = notlar
    assert a["not_al"](metin) == "Not alındı." and a["yapilacak_ekle"](metin) == "Yapılacaklara eklendi."
    kayit = json.loads(notlar_modulu.DOSYA.read_text(encoding="utf-8"))
    assert kayit["notlar"][0]["metin"] == metin.strip()  # telefon/e-posta notta maskelenmez


@pytest.mark.parametrize("metin", RED)
def test_hassas_not_ve_is_kaydedilmez(notlar, metin):
    n, a = notlar
    sonuc = a["not_al"](metin)
    assert isinstance(sonuc, Hata) and sonuc == HASSAS_KAYIT_RED.format(ne="not")
    assert isinstance(a["yapilacak_ekle"](metin), Hata)
    assert n.veri == {"notlar": [], "yapilacaklar": []} and not notlar_modulu.DOSYA.exists()


def test_siradan_not_eskisi_gibi(notlar):
    n, a = notlar
    assert a["not_al"]("süt ve ekmek al") == "Not alındı."
    assert a["yapilacak_ekle"]("faturayı öde") == "Yapılacaklara eklendi."
    kayit = json.loads(notlar_modulu.DOSYA.read_text(encoding="utf-8"))
    assert kayit["notlar"][0]["metin"] == "süt ve ekmek al" and kayit["yapilacaklar"][0]["metin"] == "faturayı öde"


def test_ret_mesaji_dogrudan_soylenebilir():
    """Deneme modu araç sonucunu aynen söyler: mesaj modele talimat değil, kullanıcıya cümle."""
    m = HASSAS_KAYIT_RED.format(ne="not")
    assert m.startswith("Bu not hassas bilgi içerdiği için") and "Kullanıcıya" not in m


def test_deneme_modunda_hassas_not_reddedilir_ve_nedeni_soylenir(notlar):
    from lotus.deneme_modu import DenemeYonlendirici
    from lotus.yedek import KomutKaydi
    n, a = notlar
    cevap = DenemeYonlendirici(list(a.values()), KomutKaydi()).calistir("not al banka şifrem 4821").cevap
    assert cevap == HASSAS_KAYIT_RED.format(ne="not") and n.veri["notlar"] == []


# ---------------------------------------------------------------- log: duyulan söz ve hafıza bilgisi yazılmaz


def test_hud_tam_metni_gosterir_log_yalniz_sayi(capsys):
    from lotus.arayuz import HudArayuz, bilgi_gizli
    h = HudArayuz.__new__(HudArayuz)
    js = []
    h._js = js.append
    bilgi_gizli(h, f"Duyuldu: {GIZLI}", f"Duyuldu: {len(GIZLI)} karakter")
    assert GIZLI in json.loads(js[0][len("lotus.bilgi("):-1])  # HUD'da kullanıcı ne duyulduğunu görür
    cikti = capsys.readouterr().out
    assert cikti == f"  [Duyuldu: {len(GIZLI)} karakter]\n"


def test_bilgi_kayitli_olmayan_arayuzde_eski_davranis():
    from lotus.arayuz import bilgi_gizli
    gelen = []
    bilgi_gizli(SimpleNamespace(bilgi=gelen.append), "Susturuldu: “sus”", "Susturuldu: 3 karakter")
    assert gelen == ["Susturuldu: “sus”"]


def test_on_kontrolun_eledigi_soz_loga_yazilmaz(capsys):
    from lotus.kulak import Kulak
    k = Kulak.__new__(Kulak)
    k.hizli = object()
    k.hizli_metin = lambda ses: GIZLI
    assert k.uyandirma_var_mi(np.zeros(16000, dtype=np.float32)) is False
    cikti = capsys.readouterr().out
    assert "ön kontrol eledi" in cikti and f"{len(GIZLI)} karakter" in cikti and "annemi" not in cikti


def test_ozetin_hafizaya_ekledigi_bilgi_loga_yazilmaz(monkeypatch, tmp_path, capsys):
    import sys
    import types
    from datetime import date
    from lotus import config, hafiza as hm, uzun_hafiza as uh
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "k")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "o.json")

    class Client:
        def __init__(self, api_key=None):
            self.models = types.SimpleNamespace(generate_content=lambda **k: types.SimpleNamespace(
                text=json.dumps({"ozet": "Kedi konuşuldu.", "yeni_bilgiler": ["Kullanıcının kedisinin adı Pamuk"]})))
    modul = types.SimpleNamespace(Client=Client, types=types.SimpleNamespace(GenerateContentConfig=lambda **k: k))
    import google
    monkeypatch.setattr(google, "genai", modul, raising=False)
    monkeypatch.setitem(sys.modules, "google.genai", modul)
    monkeypatch.setitem(sys.modules, "google.genai.types", modul.types)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "sahte-test-anahtari")
    u = uh.UzunHafiza(hm.Hafiza())
    u._ozetle(date.today(), [{"saat": "10:00", "kim": "Sen", "metin": "kedimin adı Pamuk"}])
    assert [k["bilgi"] for k in u.hafiza.kayitlar] == ["Kullanıcının kedisinin adı Pamuk"]
    cikti = capsys.readouterr().out
    assert "[hafızaya eklendi]" in cikti and "Pamuk" not in cikti


def test_kaynakta_duyulan_soz_loga_yazan_bicim_kalmadi():
    """Kaynak taraması: duyulan söz / hafıza bilgisi yazan eski print biçimleri geri gelmesin."""
    kaynak = (KOK / "main.py").read_text(encoding="utf-8") + "".join(
        p.read_text(encoding="utf-8") for p in (KOK / "lotus").rglob("*.py"))
    assert 'duyuldu, uyandırma yok: {len(metin)} karakter' in kaynak
    assert not re.search(r"duyuldu, uyandırma yok: \{(?!len\()", kaynak)
    assert not re.search(r"ön kontrol eledi[^\n]*kayit_metni", kaynak)
    assert not re.search(r"hafızaya eklendi\] \{bilgi\}", kaynak)
    assert not re.search(r"\.bilgi\(f\"(Duyuldu|Susturuldu)", kaynak)
