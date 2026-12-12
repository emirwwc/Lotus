"""Konuşma turu zaman çizelgesi (lotus/zaman.py): tek satır, ms, sadece log dosyasına."""
import inspect
import logging
import types
from pathlib import Path

import pytest

from lotus import zaman

KOK = Path(__file__).resolve().parent.parent


class Saat:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def kayit(monkeypatch):
    """lotus.zaman loguna yazılan satırlar (gerçek log dosyasına değil)."""
    satirlar = []

    class Toplayici(logging.Handler):
        def emit(self, record):
            satirlar.append(record.getMessage())
    h = Toplayici()
    monkeypatch.setattr(zaman.log, "handlers", [h])
    monkeypatch.setattr(zaman, "_aktif", None)
    return satirlar


def test_satir_bicimi_ms_ve_farklar():
    s = Saat(100.0)
    c = zaman.Cizelge(100.0, saat=s, kaynak="ses", yol="klasik")
    for ad, t in [("konusma_bitti", 100.0), ("sessizlik", 101.0), ("on_kontrol", 101.42), ("yazi", 103.51),
                  ("gonderildi", 103.512), ("cevap_geldi", 105.24), ("tts_hazir", 105.9), ("ilk_ses", 105.905),
                  ("cevap_bitti", 109.1)]:
        c.isaret(ad, t)
    c.araclar.append(("kur_bilgisi", 1234))
    satir = c.satir()
    assert "\n" not in satir
    assert satir == ("TUR kaynak=ses yol=klasik | konusma_bitti=0 sessizlik=1000(+1000) on_kontrol=1420(+420) "
                     "yazi=3510(+2090) gonderildi=3512(+2) cevap_geldi=5240(+1728) tts_hazir=5900(+660) "
                     "ilk_ses=5905(+5) cevap_bitti=9100(+3195) | araclar: kur_bilgisi=1234 | toplam=9100")


def test_ilk_isaret_korunur_ilk_false_son_zamani_alir():
    s = Saat(0.0)
    c = zaman.Cizelge(0.0, saat=s)
    c.isaret("gonderildi", 1.0)
    c.isaret("gonderildi", 2.0)           # Live denendi, sonra klasik: ilk gönderim sayılır
    c.isaret("cevap_geldi", 3.0, ilk=False)
    c.isaret("cevap_geldi", 4.0, ilk=False)  # Groq'ta araç turu: son cevap sayılır
    assert c.olaylar == [("gonderildi", 1.0), ("cevap_geldi", 4.0)]


def test_bir_tur_tek_satir_loga_yazilir(kayit):
    zaman.basla(kaynak="yazi")
    zaman.isaret("gonderildi")
    zaman.arac("hava_durumu", 812)
    zaman.isaret("cevap_bitti")
    satir = zaman.bitir(yol="klasik")
    assert kayit == [satir] and satir.startswith("TUR kaynak=yazi yol=klasik |")
    assert "araclar: hava_durumu=812" in satir
    assert zaman.aktif() is None and zaman.bitir() is None  # ikinci bitir bir şey yazmaz


def test_tur_sayilmayan_konusma_yazilmaz(kayit):
    zaman.basla(kaynak="ses")
    zaman.isaret("sessizlik")
    zaman.iptal()  # uyandırma kelimesi yok
    zaman.isaret("yazi")  # aktif tur yokken işaret: sessizce yok sayılır
    zaman.arac("x", 1)
    assert kayit == []


def test_bitmeyen_tur_yeni_turda_yarim_olarak_yazilir(kayit):
    zaman.basla(kaynak="ses")
    zaman.isaret("yazi")
    zaman.basla(kaynak="yazi")  # önceki turda hata oldu, bitir çağrılmadı
    assert len(kayit) == 1 and "not=yarim" in kayit[0]


def test_sureli_arac_suresini_ekler_ve_imzayi_korur(kayit):
    def kur_bilgisi(birim: str, hedef: str, tur: str = "satış") -> str:
        """Döviz kuru."""
        return f"{birim}->{hedef}"
    sarili = zaman.sureli(kur_bilgisi)
    assert sarili.__name__ == "kur_bilgisi" and sarili.__doc__ == "Döviz kuru."
    assert inspect.signature(sarili) == inspect.signature(kur_bilgisi)
    zaman.basla(kaynak="yazi")
    assert sarili("dolar", hedef="TL") == "dolar->TL"
    satir = zaman.bitir(yol="live")
    assert "araclar: kur_bilgisi=" in satir


def test_sureli_hata_veren_aracta_da_sureyi_yazar(kayit):
    def bozuk():
        raise ValueError("x")
    zaman.basla()
    with pytest.raises(ValueError):
        zaman.sureli(bozuk)()
    assert "bozuk=" in zaman.bitir()


def test_korumali_araclar_zaman_ve_cift_calisma_korumasiyla_sema_uretir():
    """main.korumali_araclar: KomutKaydi.sar(zaman.sureli(f)). Şema (Gemini/Groq) aynı kalmalı."""
    from lotus.yedek import KomutKaydi, arac_semasi

    def hava_durumu(sehir: str = "") -> str:
        """Hava durumu."""
        return sehir
    kayit = KomutKaydi()
    sarili = kayit.sar(zaman.sureli(hava_durumu))
    assert arac_semasi(sarili) == arac_semasi(hava_durumu)
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "kayit.sar(zaman.sureli(f))" in kaynak


def test_sadece_dosyaya_yazilir_konsola_ve_huda_gitmez(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(zaman.log, "handlers", [])
    monkeypatch.setattr(zaman, "_aktif", None)
    dosya = tmp_path / "lotus.log"
    zaman.dosyaya_bagla(dosya)
    zaman.dosyaya_bagla(dosya)  # iki kez bağlanmaz
    assert len(zaman.log.handlers) == 1 and zaman.log.propagate is False
    zaman.basla(kaynak="yazi")
    zaman.bitir(yol="klasik")
    for h in zaman.log.handlers:
        h.close()
    metin = dosya.read_text(encoding="utf-8")
    assert metin.count("TUR kaynak=yazi yol=klasik") == 1 and metin.count("\n") == 1
    cikti = capsys.readouterr()
    assert "TUR" not in cikti.out + cikti.err
    kaynak = (KOK / "lotus" / "zaman.py").read_text(encoding="utf-8")
    assert "arayuz" not in kaynak.split('"""', 2)[2] and "print(" not in kaynak  # HUD'a / konsola hiçbir şey


def test_main_turu_baslatip_bitirir_ve_log_dosyasina_baglar():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "zaman.dosyaya_bagla(LOG)" in kaynak
    assert 'zaman.basla(bitis, kaynak="ses"' in kaynak and 'zaman.isaret("on_kontrol")' in kaynak
    assert 'zaman.isaret("yazi")' in kaynak and "zaman.bitir(yol=yol)" in kaynak
    assert kaynak.count("zaman.iptal()") >= 4  # uyandırmasız konuşmalar tur sayılmaz


@pytest.mark.parametrize("dosya, isaretler", [
    ("lotus/kulak.py", ["self.sessizlik_zamani = time.time()", "self.konusma_bitisi ="]),
    ("lotus/agiz.py", ['zaman.isaret("tts_hazir")', 'zaman.isaret("ilk_ses")', 'zaman.isaret("cevap_bitti"']),
    ("lotus/beyin.py", ['zaman.isaret("gonderildi")', 'zaman.isaret("cevap_geldi"']),
    ("lotus/yedek.py", ['zaman.isaret("gonderildi")', 'zaman.isaret("cevap_geldi"']),
    ("lotus/canli.py", ['zaman.isaret("gonderildi")', 'zaman.isaret("ilk_ses")', 'zaman.bitir(yol="live")',
                        'zaman.basla(kaynak="live-devam")'])])
def test_asama_isaretleri_yerinde(dosya, isaretler):
    kaynak = (KOK / dosya).read_text(encoding="utf-8")
    for i in isaretler:
        assert i in kaynak, (dosya, i)


def test_klasik_beyin_gonderim_ve_cevap_isaretler(kayit):
    from lotus.beyin import Beyin
    b = object.__new__(Beyin)
    b.sohbet = types.SimpleNamespace(get_history=lambda: [], send_message=lambda m: types.SimpleNamespace(text="Tamam"))
    zaman.basla(kaynak="yazi")
    assert b.sor_ham("selam") == "Tamam"
    c = zaman.aktif()
    assert [a for a, _ in c.olaylar] == ["gonderildi", "cevap_geldi"]
    zaman.iptal()


def test_groq_gonderim_ve_cevap_isaretler(kayit):
    from lotus.yedek import GroqBeyin

    class C:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"role": "assistant", "content": "Merhaba"}}]}
    g = GroqBeyin([], types.SimpleNamespace(ozet=lambda: "", kayitlar=[]), [], anahtar="gsk_test",
                  post=lambda *a, **k: C(), uyku=lambda s: None)
    zaman.basla(kaynak="yazi")
    assert g.sor("merhaba") == "Merhaba"
    assert [a for a, _ in zaman.aktif().olaylar] == ["gonderildi", "cevap_geldi"]
    zaman.iptal()


def test_agiz_tts_ilk_ses_ve_bitis_isaretler(kayit, monkeypatch):
    import numpy as np
    from lotus import agiz as agiz_mod
    monkeypatch.setattr(agiz_mod.sd, "play", lambda *a, **k: None)
    monkeypatch.setattr(agiz_mod.sd, "wait", lambda: None)
    arayuz = types.SimpleNamespace(mesaj=lambda *a: None, durum=lambda d: None, altyazi=lambda *a: None,
                                   seviye=lambda x: None, mevcut="dusunuyor", bilgi=lambda m: None)
    a = agiz_mod.Agiz(arayuz)
    monkeypatch.setattr(a, "sentezle", lambda m: (np.zeros(240, dtype=np.int16), 24000))
    zaman.basla(kaynak="yazi")
    a.soyle("Merhaba")
    assert [x for x, _ in zaman.aktif().olaylar] == ["tts_hazir", "ilk_ses", "cevap_bitti"]
    zaman.iptal()
