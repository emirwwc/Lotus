"""Log döndürme ve sorun raporu. Gerçek lotus.log'a / veri klasörüne dokunulmaz: her şey tmp_path'te,
sahte bir logla. EN ÖNEMLİ TEST: raporda konuşma, hafıza, şehir, kullanıcı/bilgisayar adı ya da anahtar kalmaz."""
import json
import logging
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from lotus import anahtarlar, config, log_dosyasi, sorun_raporu as sr, surum

KOK = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------- sahte, gerçekçi, karışık log

KULLANICI = "ayse.kaya"
BILGISAYAR = "AYSE-LAPTOP"
SEHIR = "Eskişehir"
GEMINI = "AIzaSyD-sahte-anahtar-1234567890abcdefgh"
GROQ = "gsk_SahteGroqAnahtari1234567890abcdefXYZ"
TAVILY = "tvly-sahte-anahtar-1234567890"
HAFIZA = ["Kullanıcının kedisinin adı Pamuk", "Kullanıcı Galatasaray taraftarı", "Doğum günü 14 Mart"]

# Kişisel içerik: bu kelimelerden hiçbiri raporda geçmemeli
GIZLI_KELIMELER = [
    "ilacımı", "Pamuk", "Galatasaray", "Mart", "annemi", "doktor randevusu", "kredi kartı", "Ahmet",
    "boşanma", "şifrem", "maaşım", "Mehmet", "sevgilim", "tansiyon", "kira", "Nişantaşı", "Bağdat Caddesi",
    "eşimle", "terapi", "kariyer", "hamile", "sınav notum", "Netflix şifresi", "Ayşe",
    "ayse.kaya", "AYSE-LAPTOP", "ayse-laptop", "Eskişehir", "Eskisehir", "ESKİŞEHİR", "eskişehir",
    "İstanbul", "Ankara'da", "Kadıköy kebap", "pizza siparişi", "telefon numaram", "0532",
    GEMINI, GROQ, TAVILY, GEMINI[-6:], GROQ[-6:], "AIza", "gsk_", "tvly-",
    "ayse@example.com", "ozel+etiket@posta.net", "q=boşanma", "galatasaray+mac",
]

SAHTE_LOG = f"""\
2026-12-12 09:00:01,123 WARNING Whisper cihazı: small=cuda (ekran kartı denemesi başarılı), tiny=cuda (ekran kartı denemesi başarılı)
Mikrofon hazır (gürültü 0.0041, eşik 0.0123)
  [“Lotus” diye seslen ya da CTRL+ALT+L · Canlı mod]
Sen: Lotus ilacımı saat dokuzda içmem gerektiğini hatırlat
Lotus: Tamam, saat dokuzda ilacımı içmeni hatırlatacağım.
2026-12-12 09:00:05,001 INFO TUR kaynak=ses ses_ms=2300 | konusma_bitti=0(+0) | yazi=812(+812) | gonderildi=900(+88) | toplam=1900
  (duyuldu, uyandırma yok: annemi aradın mı bugün doktor randevusu vardı)
  (ön kontrol eledi, 2.1 sn: kredi kartı borcumu ödemem lazım)
  [hafızaya eklendi] Kullanıcının kedisinin adı Pamuk
  [hafızaya alınmadı: hassas bilgi]
  [Duyuldu: Ahmet'e boşanma avukatını sor]
  [Susturuldu: “şifrem neydi”]
  [onay istendi] Pano okunsun mu? maaşım 45000
  [Araç: hava_durumu]
Sen: Lotus {SEHIR}'de hava nasıl
Lotus: {SEHIR}'de şu an 3 derece, parçalı bulutlu.
Lotus: Mehmet'in doğum günü listesi:
1. sevgilim ile akşam yemeği
2. tansiyon ölçümü
Sen: kira ne zaman yatıyor
2026-12-12 09:01:00,000 WARNING Deprem uzaklığı için şehir konumu bulunamadı: {SEHIR} bulunamadı
2026-12-12 09:01:02,000 WARNING Haber araması: Client error '404' for url 'https://news.google.com/rss/search?q=boşanma+avukatı&hl=tr'
2026-12-12 09:01:03,000 WARNING Google araması: HTTPError for https://www.google.com/search?q=galatasaray+mac+skoru
2026-12-12 09:01:04,000 WARNING [sekme] eşleşmeyen YouTube adı sonu: 'Nişantaşı ev turu - YouTube'
2026-12-12 09:01:05,000 ERROR Döngü hatası
Traceback (most recent call last):
  File "C:\\Users\\{KULLANICI}\\Lotus\\main.py", line 380, in asistan
    yol = isle(komut)
  File "C:\\Users\\{KULLANICI}\\AppData\\Local\\Programs\\Python\\Python311\\Lib\\json\\decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
  [Hata: Expecting value: line 1 column 1 (char 0)]
[Gemini hatası] 429 RESOURCE_EXHAUSTED. key={GEMINI}
2026-12-12 09:02:00,000 WARNING Groq da başarısız: kota: 429 Rate limit reached. Authorization: Bearer {GROQ}
2026-12-12 09:02:01,000 WARNING Tavily araması: 401 for key {TAVILY}
2026-12-12 09:02:02,000 WARNING Kart verisi alınamadı: \\\\{BILGISAYAR}\\paylasim\\dosya.txt erişilemedi
2026-12-12 09:02:03,000 WARNING Konuşma kaydı yazılamadı: C:/Users/{KULLANICI}/Lotus/veri/konusmalar/2026-12-12.jsonl, kullanıcı {KULLANICI}, bilgisayar {BILGISAYAR}
2026-12-12 09:02:04,000 WARNING Bilgi: Kullanıcı Galatasaray taraftarı (hafızadan)
2026-12-12 09:02:05,000 WARNING E-posta gönderilemedi: ayse@example.com, ozel+etiket@posta.net
Sen: Netflix şifresi neydi
Lotus: Bunu bilmiyorum.
Hatırlatma: Kadıköy kebap ve pizza siparişi
Sen: telefon numaram 0532 111 22 33
Lotus: Kaydetmiyorum, hassas bilgi.

[ONAY] Bu metin yazılsın mı?
eşimle terapi randevusu
hamile olduğumu söyledim
2026-12-12 09:03:00,000 WARNING Canlı oturum koptu: 1011 None. Internal error
Sen: sınav notum kaç
Lotus: Ayşe, kariyer planın İstanbul ve Ankara'da güzel olur. Doğum günü 14 Mart
  [Canlı bağlantı kurulamadı, klasik moda geçildi (ClientError)]
Traceback (most recent call last):
  File "C:\\Users\\{KULLANICI}\\Lotus\\lotus\\canli.py", line 200, in _sohbet
    async with self.client.aio.live.connect(model=config.LIVE_MODEL, config=self._ayar()) as s:
google.genai.errors.APIError: 1011 None. Quota exceeded
"""


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    veri = tmp_path / "veri"
    veri.mkdir()
    (veri / "lotus.log").write_text(SAHTE_LOG, encoding="utf-8")
    (veri / "hafiza.json").write_text(json.dumps({"bilgiler": HAFIZA}, ensure_ascii=False), encoding="utf-8")
    (veri / "gpu_denemesi.json").write_text(json.dumps({"tarih": "2026-12-12 09:00", "sonuc": {
        "ok": True, "modeller": {"small": {"ok": True, "cpu_ms": 2076, "gpu_ms": 532}}}}), encoding="utf-8")
    monkeypatch.setattr(config, "VERI", veri)
    monkeypatch.setattr(config, "VARSAYILAN_SEHIR", SEHIR)
    monkeypatch.setattr(config, "GEMINI_API_KEY", GEMINI)
    monkeypatch.setattr(config, "GROQ_API_KEY", GROQ)
    monkeypatch.setattr(config, "TAVILY_API_KEY", TAVILY)
    monkeypatch.setattr(anahtarlar, "_bilinen", set(), raising=False)  # maskele'nin bildiği anahtar: yok say
    sahte_ortam = {"USERNAME": KULLANICI, "USERPROFILE": f"C:\\Users\\{KULLANICI}", "COMPUTERNAME": BILGISAYAR,
                   "USERDOMAIN": BILGISAYAR}
    return veri, sahte_ortam


def _rapor(ortam):
    veri, sahte_ortam = ortam
    return sr.olustur(log_yolu=veri / "lotus.log", veri=veri, ortam=sahte_ortam,
                      simdi=datetime(2026, 12, 12, 9, 30))


def test_raporda_hicbir_kisisel_icerik_kalmaz(ortam):
    """EN ÖNEMLİ TEST: konuşma satırları, hafıza, şehir, kullanıcı/bilgisayar adı, anahtar, e-posta, arama
    sorgusu — hiçbiri raporda yok."""
    rapor = _rapor(ortam)
    kalanlar = [k for k in GIZLI_KELIMELER if k.lower() in rapor.lower()]
    assert kalanlar == [], f"raporda kalan kişisel içerik: {kalanlar}"
    for satir in rapor.splitlines():  # hiçbir konuşma satırı biçimi kalmadı
        assert not re.match(r"^(Sen|Lotus|Hatırlatma)\s*:", satir), satir
        assert "(duyuldu" not in satir and "ön kontrol eledi" not in satir and "[hafızaya" not in satir
        assert "[Duyuldu" not in satir and "[Susturuldu" not in satir and "[ONAY]" not in satir


def test_rapor_teshis_icin_gerekenleri_korur(ortam):
    rapor = _rapor(ortam)
    assert sr.GIZLI_KONUSMA in rapor
    assert f"Lotus sürümü: {surum.SURUM}" in rapor and "Windows" in rapor and "Çalışma biçimi" in rapor
    assert f"Mod (LOTUS_MOD): {config.MOD}" in rapor and "Beyin (BEYIN)" in rapor
    assert "WHISPER_DEVICE=" in rapor and "Ekran kartı denemesi: tarih 2026-12-12 09:00; başarılı" in rapor
    assert "Kayıtlı anahtarlar: Gemini var, Groq var, Tavily var" in rapor
    assert surum.SORUN_ADRESI in rapor
    # hatalar ve traceback'ler (yollar maskeli)
    assert "json.decoder.JSONDecodeError: Expecting value" in rapor
    assert "google.genai.errors.APIError: 1011 None. Quota exceeded" in rapor
    assert "C:\\Users\\[kullanıcı]\\Lotus\\main.py" in rapor
    assert "TUR kaynak=ses" in rapor and "Whisper cihazı" in rapor and "Mikrofon hazır" in rapor
    assert "[şehir]" in rapor and "[e-posta]" in rapor and "?[gizlendi]" in rapor and "[hafıza]" in rapor
    assert "[Araç: hava_durumu]" in rapor and "Canlı oturum koptu" in rapor


def test_hatalar_bolumu_traceback_bloklarini_toplar(ortam):
    rapor = _rapor(ortam)
    hatalar = rapor.split("HATALAR")[1].split("SON ")[0]
    assert "ERROR Döngü hatası" in hatalar and "Traceback (most recent call last)" in hatalar
    assert hatalar.count("Traceback") == 2 and "APIError" in hatalar


def test_cok_satirli_konusma_devami_da_gizlenir(ortam):
    rapor = _rapor(ortam)
    for k in ("sevgilim", "tansiyon", "eşimle", "hamile"):
        assert k not in rapor


def test_anahtar_degerleri_yok_sadece_var_yok(ortam, monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    rapor = _rapor(ortam)
    assert "Gemini var, Groq yok, Tavily var" in rapor
    assert GEMINI not in rapor and GEMINI[-4:] not in rapor


@pytest.mark.parametrize("satir", [
    "Sen: merhaba",
    "Lotus: selam",
    "  (duyuldu, uyandırma yok: gizli cümle)",
    "  (ön kontrol eledi, 1.0 sn: gizli cümle)",
    "  [hafızaya eklendi] gizli cümle",
    "  [Duyuldu: gizli cümle]",
    "  [Susturuldu: “gizli cümle”]",
    "  [onay istendi] gizli cümle",
    "2026-12-12 09:00:00,000 WARNING [sekme] eşleşmeyen YouTube adı sonu: 'gizli cümle'",
    "Hatırlatma: gizli cümle",
    "Annem: gizli cümle",  # bilinmeyen konuşmacı biçimi de konuşma sayılır
])
def test_her_konusma_satiri_turu_gizlenir(satir):
    cikti = sr.Temizleyici().satirlar([satir])
    assert all("gizli cümle" not in c and "merhaba" not in c and "selam" not in c for c in cikti)
    assert any(sr.GIZLI_KONUSMA in c for c in cikti)


def test_ardisik_gizli_satirlar_tek_isaret():
    cikti = sr.Temizleyici().satirlar(["Sen: a", "Lotus: b", "devam satırı", "  [Araç: x]"])
    assert cikti == [sr.GIZLI_KONUSMA, "  [Araç: x]"]


def test_hata_satiri_konusma_sayilmaz():
    cikti = sr.Temizleyici().satirlar(["Traceback (most recent call last):", '  File "x.py", line 1, in f',
                                       "ValueError: bozuk değer"])
    assert cikti[-1] == "ValueError: bozuk değer"


# ---------------------------------------------------------------- kaynak kod taraması (gelecekteki print'ler)

_KAYNAK_GUVENLI = {
    # İçerik taşımayan biçimler (yer tutucular sayı, durum, araç adı, sistem mesajı ya da hata nesnesi)
    "Mikrofon hazır (gürültü {}, eşik {})", "  [oyun modu {}]", "  [{}]", "[Gemini hatası] {}",
    "[Gemini sunucu hatası] {}", "[hata] {}: {}", "Yazı modu. Çıkmak için 'çık' yaz.\\n", "{}",
    "  [hafızaya alınmadı: hassas bilgi]", "[uyarı] hafiza.json okunamadı, boş hafızayla başlanıyor",
    "Gemini API anahtarı yok. HUD açıp ⚙ Ayarlar'dan gir (anahtar Windows Credential Manager'a kaydedilir).",
    "Ses tanıma modeli yükleniyor ({})…", "Ortam sesi ölçülüyor…", "Araç: {}", "Başlatılamadı: {}", "Hata: {}",
    "Ses üretilemedi: {}", "“Lotus” diye seslen ya da {}",
    "  [link kontrolü: {}]",  # yalnız sonuç seviyesi (link_kontrol.SEVIYE_ADI); link/SMS içeriği yok
}


def _kaynak_bicimleri():
    """Kaynaktaki print(...) / .mesaj(kim, ...) / .bilgi(...) çağrılarının biçim metinleri ({...} -> {}),
    çağrı türüyle: (dosya, tür, konuşmacı, biçim)."""
    bicimler = []
    for yol in [KOK / "main.py", *sorted((KOK / "lotus").rglob("*.py"))]:
        if yol.name in ("gpu.py",):  # alt süreç çıktısı (JSON), log'a gitmez
            continue
        kaynak = yol.read_text(encoding="utf-8")
        for m in re.finditer(r"""(\bprint|\.mesaj|\.bilgi)\((?:"([^"]*)",\s*)?f?(["'])(.*?)\3""", kaynak):
            bicimler.append((yol.name, m.group(1).lstrip("."), m.group(2) or "{}",
                             re.sub(r"\{[^{}]*\}", "{}", m.group(4))))
    return bicimler


def _log_satirlari(tur, kim, bicim):
    """Bir çağrının log'a gerçekte yazdığı satırlar (içerik yerine GIZLIICERIK)."""
    ornek = bicim.replace("\\n", "\n").replace("{}", "GIZLIICERIK")
    if tur == "bilgi":
        ornek = f"  [{ornek}]"
    elif tur == "mesaj":
        ornek = f"{kim if kim != '{}' else 'Lotus'}: {ornek}"
    return [x for x in ornek.split("\n") if x.strip()]


def test_kaynaktaki_her_cikti_bicimi_ya_guvenli_ya_gizleniyor():
    """Yeni bir print/mesaj/bilgi eklenip kişisel içerik taşırsa bu test yakalar: biçim ya güvenli listede ya da
    temizleyici satırı gizliyor."""
    t = sr.Temizleyici()
    acik = []
    for dosya, tur, kim, bicim in _kaynak_bicimleri():
        if bicim in _KAYNAK_GUVENLI or "{}" not in bicim:
            continue
        satirlar = _log_satirlari(tur, kim, bicim)
        if any("GIZLIICERIK" in c for c in t.satirlar(satirlar)):
            acik.append((dosya, tur, bicim))
    assert acik == [], "kişisel içerik taşıyabilecek, raporda gizlenmeyen çıktı biçimleri: " + repr(acik)


# ---- logging çağrıları (logging.warning/error/... ve log/groq_log gibi adlandırılmış kaydediciler)

# İçerik taşımayan argüman ifadeleri: hata nesnesi (mesajı raporda ayrıca temizlenir: yol, şehir, adres, kimlik),
# hata türü, sayılar.
_GUVENLI_ARGUMAN = re.compile(
    r"^(e|hata|maskele\(e\)|str\(e\)(\[:\d+\])?|type\(e\)\.__name__|len\(.*\)|sum\(.*\)|kod|tahmin|"
    r"deneme \+ 1|DENEME_SURESI|kapanan|__import__\('threading'\)\.current_thread\(\)\.name)$")
# Gözden geçirilmiş, içerik taşımayan (dosya, biçim) çiftleri ve nedenleri
_LOG_GUVENLI = {
    ("canli.py", "Araç hatası: %s"): "araç adı",
    ("deneme_modu.py", "deneme modu %s: %s: %s"): "niyet adı + hata",
    ("gpu.py", "Ekran kartı denemesi: %s"): "ölçüm sonucu (ms, cihaz)",
    ("kartlar.py", "Kart gösterilemedi: %s"): "kart türü",
    ("kulak.py", "Whisper cihazı: %s"): "model=cihaz (neden)",
    ("model_koruma.py", "Model kullanılamıyor (%s: %s): %s"): "tür, model adı, hata",
    ("model_koruma.py", "Yeni %s modeli adayları: %s"): "model adları",
    ("model_koruma.py", "%s (eski: %s)"): "model değişikliği mesajı",
    ("model_koruma.py", "%s Neden: %s"): "model değişikliği mesajı",
    ("model_koruma.py", "Kayıtlı model kullanılıyor (%s): %s -> %s"): "model adları",
    ("model_koruma.py", "Yeni model aranırken hata (%s)"): "tür",
    ("model_koruma.py", "Model listesi alınamadı (%s): %s"): "tür",
    ("model_koruma.py", "Kullanılan %s modeli (%s) listede yok, doğrulanıyor"): "tür, model adı",
    ("model_koruma.py", "Aday %s doğrulanamadı: %s: %s"): "model adı, hata",
    ("model_koruma.py", "Açılış model kontrolü atlandı (%s): %s"): "tür",
    ("model_koruma.py", "Doğrulama model hatası değil (%s), dokunulmadı"): "hata türü",
    ("yedek.py", "Gemini %s kotası doldu: %s dakika yedek beyin kullanılacak"): "tür, süre",
    ("yedek.py", "Bilinmeyen BEYIN ayarı %r, otomatik kullanılıyor"): "ayar değeri",
    ("yedek.py", "Araç hatası (Groq): %s"): "araç adı",
    ("yedek.py", "Araç tekrar çağrıldı, yeniden çalıştırılmadı: %s"): "araç adı",
    ("yedek.py", "Groq isteği başarısız (%d), tahmini %d jeton: %s"): "Groq hata metni (kimlik ve "
                                                                       "failed_generation maskelenir)",
    ("yedek.py", "Groq geçersiz araç çağrısı üretti, araçsız tekrar deneniyor: %s"): "aynı",
    ("deprem.py", "Deprem kaynağı (%s) okunamadı: %s"): "kaynak adı (AFAD/Kandilli)",
    ("yedek.py", "Groq isteği: tahmini %d jeton (araç: %d, çıktı sınırı: %d), gerçek girdi: %s"): "sayılar",
    ("yedek.py", "Groq dakikalık sınırda, %.1f sn bekleyip bir kez daha deneniyor"): "süre",
    ("zaman.py", "%s"): "tur zaman çizelgesi (kaynak, milisaniyeler, yol)",
    ("spotify.py", "[sekme] kapatma: yol=%s | neden=%s | hedef etkin sekmeydi=%s | önceki etkin sekme=%d"):
        "sabit yol/neden adları, var/yok, sayı",
    ("spotify.py", "[sekme] seçtikten sonra da düğmeye basılamadı: %s (sekme etkin=%s)"): "sabit neden adı, var/yok",
    ("spotify.py", "[sekme] video kapat: sekme=%d | 'YouTube' geçen=%d | tanınan YouTube=%d | yol=%s | "
                   "kayıtlı kimlik=%s"): "sayılar, sabit yol adı (kimlik/baslik/tek/belirsiz/yok), var/yok",
    ("spotify.py", "[sekme] pencere=%d (tam ekran=%s, büyük=%s) | sekme=%d | 'YouTube' geçen=%d | hedef=%d | "
                   "kapanan=%d | sonra kalan YouTube=%d | iş parçacığı=%s"): "sayılar ve evet/hayır listeleri",
}


def _log_cagrilari():
    """(dosya, satır, biçim, [argüman ifadeleri]) — f-string biçimlerinde {…} parçaları da argüman sayılır."""
    import ast
    cagrilar = []
    for yol in [KOK / "main.py", *sorted((KOK / "lotus").rglob("*.py"))]:
        for d in ast.walk(ast.parse(yol.read_text(encoding="utf-8"))):
            if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args
                    and d.func.attr in ("debug", "info", "warning", "error", "exception", "critical")
                    and isinstance(d.func.value, ast.Name) and re.search(r"log", d.func.value.id)):
                continue
            a0 = d.args[0]
            if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                bicim, argumanlar = a0.value, [ast.unparse(x) for x in d.args[1:]]
            elif isinstance(a0, ast.JoinedStr):
                bicim = "".join(v.value if isinstance(v, ast.Constant) else "%s" for v in a0.values)
                argumanlar = [ast.unparse(v.value) for v in a0.values if isinstance(v, ast.FormattedValue)]
            else:
                bicim, argumanlar = "%s", [ast.unparse(a0)]
            cagrilar.append((yol.name, d.lineno, bicim, argumanlar))
    return cagrilar


def test_log_taramasi_bilinen_cagrilari_buluyor():
    bulunan = {(dosya, bicim) for dosya, _, bicim, _ in _log_cagrilari()}
    assert ("spotify.py", "[sekme] eşleşmeyen YouTube adı sonu: %r") in bulunan
    assert ("yedek.py", "Groq isteği başarısız (%d), tahmini %d jeton: %s") in bulunan  # groq_log de taranır
    assert ("deprem.py", "Deprem uzaklığı için şehir konumu bulunamadı: %s") in bulunan
    assert len(bulunan) > 50


def test_logdaki_her_cagri_ya_guvenli_ya_gizleniyor():
    """logging.warning/error/... çağrıları: her argüman ya içeriksiz (hata, tür, sayı), ya biçim gözden geçirilmiş
    güvenli listede, ya da temizleyici o satırı gizliyor. Yeni bir log satırı kişisel içerik yazarsa test yakalar."""
    t = sr.Temizleyici()
    acik = []
    for dosya, satir, bicim, argumanlar in _log_cagrilari():
        if (dosya, bicim) in _LOG_GUVENLI:
            continue
        supheli = [a for a in argumanlar if not _GUVENLI_ARGUMAN.match(a)]
        if not supheli:
            continue
        ornek = re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[sdrfi]", "GIZLIICERIK", bicim)
        log_satiri = f"2026-12-12 09:00:00,000 WARNING {ornek}"
        if any("GIZLIICERIK" in c for c in t.satirlar([log_satiri])):
            acik.append(f"{dosya}:{satir} {bicim!r} {supheli}")
    assert acik == [], "kişisel içerik taşıyabilecek, raporda gizlenmeyen log satırları:\n" + "\n".join(acik)


@pytest.mark.parametrize("ham, kalmamali, beklenen", [
    ("Groq isteği başarısız (429): Rate limit reached for model `openai/gpt-oss-120b` in organization "
     "`org_01jabcdef1234567890xyz` service tier `on_demand` on tokens per minute",
     "org_01jabcdef1234567890xyz", "org_[gizli]"),
    ("error: user_2abcDEF345ghi not allowed", "user_2abcDEF345ghi", "user_[gizli]"),
    ("request req_abc123XYZ789 failed", "req_abc123XYZ789", "req_[gizli]"),
    ("429 RESOURCE_EXHAUSTED quota metric for consumer 'projects/123456789012'", "123456789012",
     "projects/[gizli]"),
    ('{"project_number": "987654321098", "reason": "RATE_LIMIT"}', "987654321098", "[gizli]"),
    ("request id 3f2b8c1e-9a7d-4e5f-b6c2-1d0e9f8a7b6c", "3f2b8c1e-9a7d-4e5f-b6c2-1d0e9f8a7b6c", "[kimlik]"),
    ("""400 {"error":{"code":"tool_use_failed","failed_generation":"not_al(metin='annemi ara ilacını sor')"}}""",
     "annemi", "failed_generation\":[gizlendi]"),
])
def test_servis_kimlikleri_maskelenir(ham, kalmamali, beklenen):
    temiz = sr.Temizleyici().satir(f"2026-12-12 09:00:00,000 WARNING {ham}")
    assert kalmamali not in temiz and beklenen in temiz


def test_raporda_groq_kimligi_kalmaz(ortam):
    veri, sahte_ortam = ortam
    with open(veri / "lotus.log", "a", encoding="utf-8") as f:
        f.write("2026-12-12 09:05:00,000 WARNING Groq da başarısız: 429 Rate limit reached in organization "
                "`org_01jzzzzzzzzzzzzzzzzzzzzzzz` on tokens per minute\n")
    rapor = sr.olustur(log_yolu=veri / "lotus.log", veri=veri, ortam=sahte_ortam)
    assert "org_01jzzz" not in rapor and "org_[gizli]" in rapor


def test_kaynak_taramasi_bilinen_konusma_ciktilarini_buluyor():
    bicimler = {b for *_, b in _kaynak_bicimleri()}
    for beklenen in ("{}: {}", "  (duyuldu, uyandırma yok: {})", "  [hafızaya eklendi] {}", "Duyuldu: {}"):
        assert beklenen in bicimler, beklenen


def test_mesaj_log_satiri_tek_satir():
    from lotus.arayuz import tek_satir
    assert tek_satir("bir\nüç\r\ndört") == "bir ⏎ üç ⏎ dört"
    assert tek_satir("tek") == "tek"


# ---------------------------------------------------------------- masaüstüne yazma, Gezgin


def test_rapor_dosyasi_ve_gezgin(tmp_path, ortam):
    yol = sr.kaydet("rapor", klasor=tmp_path, simdi=datetime(2026, 12, 13, 14, 5))
    assert yol.name == "Lotus_sorun_raporu_2026-12-13_1405.txt" and yol.read_text(encoding="utf-8-sig") == "rapor"
    komutlar = []
    sr.gezginde_goster(yol, calistir=komutlar.append)
    assert komutlar == [f'explorer /select,"{yol}"']


def test_raporla_masaustune_yazar_ve_gosterir(tmp_path, ortam, monkeypatch):
    monkeypatch.setattr(sr, "masaustu", lambda: tmp_path / "Masaüstü")
    monkeypatch.setattr(sr, "_son_satirlar", lambda yol, adet: ([], []))
    komutlar = []
    yol = sr.raporla(calistir=komutlar.append)
    assert yol.parent == tmp_path / "Masaüstü" and yol.exists() and "select" in komutlar[0]


def test_api_dugmeleri(tmp_path, monkeypatch):
    from lotus import arayuz
    api = arayuz.Api()
    monkeypatch.setattr(sr, "raporla", lambda: tmp_path / "Lotus_sorun_raporu_x.txt")
    r = api.sorun_raporu()
    assert r["ok"] and r["dosya"] == "Lotus_sorun_raporu_x.txt"
    acilan = []
    monkeypatch.setattr(arayuz.os, "startfile", acilan.append)
    assert api.kayit_klasoru() is True and acilan == [str(config.VERI)]
    monkeypatch.setattr(sr, "raporla", lambda: (_ for _ in ()).throw(PermissionError("x")))
    assert api.sorun_raporu()["ok"] is False


def test_sorun_adresi_surumden():
    assert surum.SORUN_ADRESI == surum.DEPO + "/issues" and surum.SORUN_ADRESI.startswith("https://github.com/")
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="kRapor"' in html and 'id="kKlasor"' in html and "api().sorun_sitesi()" in html
    assert "m.textContent = r.mesaj" in html


# ---------------------------------------------------------------- log döndürme


def test_log_sinir_asilinca_doner_en_fazla_uc_eski(tmp_path):
    yol = tmp_path / "lotus.log"
    akis = log_dosyasi.DonenAkis(yol, sinir=1000, yedek=3)
    for i in range(200):
        akis.write(f"satır {i:04d} " + "x" * 40 + "\n")
    akis.close()
    dosyalar = sorted(p.name for p in tmp_path.iterdir())
    assert dosyalar == ["lotus.log", "lotus.log.1", "lotus.log.2", "lotus.log.3"]
    assert all(p.stat().st_size <= 1000 + 60 for p in tmp_path.iterdir())
    assert "satır 0199" in yol.read_text(encoding="utf-8")  # en yeni kayıt güncel dosyada
    assert "satır 0000" not in "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())  # en eski silindi
    assert [p.name for p in log_dosyasi.dosyalar(yol)] == ["lotus.log.3", "lotus.log.2", "lotus.log.1", "lotus.log"]


def test_satir_ortasinda_donmez(tmp_path):
    akis = log_dosyasi.DonenAkis(tmp_path / "lotus.log", sinir=10)
    akis.write("yarım ")
    akis.write("satır\n")
    akis.close()
    assert (tmp_path / "lotus.log.1").read_text(encoding="utf-8") == "yarım satır\n"


def test_maskeleme_doner_akista_suruyor(tmp_path, monkeypatch):
    """stdout (MaskeliAkis) ve logging (MaskeliBicim) dönen akışın üstünde: anahtar dosyaya hiç yazılmaz."""
    monkeypatch.setattr(anahtarlar, "_bilinen", {GEMINI}, raising=False)
    akis = log_dosyasi.DonenAkis(tmp_path / "lotus.log", sinir=300, yedek=3)
    stdout = anahtarlar.MaskeliAkis(akis)
    isleyici = logging.StreamHandler(stdout)
    isleyici.setFormatter(anahtarlar.MaskeliBicim("%(levelname)s %(message)s"))
    lg = logging.getLogger("test.maskeleme")
    lg.addHandler(isleyici)
    lg.propagate = False
    try:
        for i in range(30):
            print(f"print {i} anahtar={GEMINI}", file=stdout)
            lg.warning("log %d anahtar=%s", i, GEMINI)
    finally:
        lg.removeHandler(isleyici)
        akis.close()
    tum = "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    assert len(list(tmp_path.iterdir())) == 4  # döndü
    assert GEMINI not in tum and tum.count(anahtarlar.GIZLI) >= 1


def test_ayni_yol_tek_akis(tmp_path):
    assert log_dosyasi.ac(tmp_path / "a.log") is log_dosyasi.ac(tmp_path / "a.log")


def test_zaman_isleyicisi_ayni_doner_akisi_kullanir():
    kaynak = (KOK / "lotus" / "zaman.py").read_text(encoding="utf-8")
    assert "log_dosyasi.isleyici(yol" in kaynak and "FileHandler" not in kaynak
    main = (KOK / "main.py").read_text(encoding="utf-8")
    assert "sys.stdout = sys.stderr = log_dosyasi.ac(LOG)" in main and 'open(LOG, "a"' not in main
    assert "anahtarlar.MaskeliAkis(sys.stdout)" in main and "anahtarlar.MaskeliBicim(" in main


def test_varsayilan_sinirlar():
    assert log_dosyasi.SINIR == 2 * 1024 * 1024 and log_dosyasi.YEDEK == 3
