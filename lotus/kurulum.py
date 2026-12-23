"""İlk kurulum ve ayarlar: Gemini (ve isteğe bağlı yedek beyin Groq) API anahtarını deneme/kaydetme, şehir,
Lotus'u yeniden başlatma.

Anahtarlar Windows Credential Manager'a yazılır (lotus/anahtarlar.py), .env'ye hiç yazılmaz; hiçbir yerde
gösterilmez (ayarlarda sadece son 4 hanesi) ve log'a yazılmaz. .env'ye sadece şehir gibi diğer ayarlar yazılır.
"""
import os
import re
import subprocess
import sys

from dotenv import set_key

from . import anahtarlar, config

# HUD'daki anahtar türü -> (ad, config alanı)
TURLER = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "tavily": "TAVILY_API_KEY"}

ANAHTAR_SAYFASI = "https://aistudio.google.com/apikey"
GROQ_ANAHTAR_SAYFASI = "https://console.groq.com/keys"
GROQ_MODELLER = "https://api.groq.com/openai/v1/models"
DOGRULAMA_SURESI_MS = 10_000  # anahtar denemesi en çok bu kadar sürer (ağ askıdaysa "Kaydet" takılı kalmasın)


def anahtar_dene(anahtar: str) -> tuple:
    """(geçerli_mi, açıklama). Anahtarla küçük bir istek yapar."""
    anahtar = anahtar.strip()
    if not anahtar:
        return False, "Önce anahtarı kutuya yapıştır."
    if len(anahtar) < 30 or not re.fullmatch(r"[\w.\-]+", anahtar):
        return False, "Bu bir Gemini API anahtarına benzemiyor. Kopyalarken eksik ya da fazla bir şey kalmış olabilir."
    from google import genai
    from google.genai import types
    istemci = genai.Client(api_key=anahtar,  # değişkende tut: geçici nesne istekten önce kapanıyor
                           http_options=types.HttpOptions(timeout=DOGRULAMA_SURESI_MS))
    try:
        istemci.models.get(model=config.GEMINI_MODEL)
        return True, "Anahtar çalışıyor."
    except Exception as e:
        hata = str(e)
        if "API_KEY_INVALID" in hata or "API key not valid" in hata or "400" in hata[:5]:
            return False, "Bu anahtar geçersiz. AI Studio'dan yeni bir anahtar oluşturup tekrar dene."
        if "PERMISSION" in hata or "403" in hata[:5]:
            return False, "Bu anahtarın Gemini'ye erişim izni yok (bölge ya da hesap kısıtlaması olabilir)."
        if "429" in hata[:5]:
            return True, "Anahtar geçerli (şu an kota dolu, biraz sonra düzelir)."
        return False, f"Anahtar denenemedi, internet bağlantını kontrol et. ({type(e).__name__})"


def groq_anahtar_dene(anahtar: str, get=None) -> tuple:
    """(geçerli_mi, açıklama). Groq'un model listesini isteyerek anahtarı dener (jeton harcamaz).
    get: httpx.get yerine (testlerde)."""
    import httpx
    anahtar = anahtar.strip()
    if not re.fullmatch(r"gsk_[A-Za-z0-9]{20,}", anahtar):
        return False, "Bu bir Groq anahtarına benzemiyor (gsk_ ile başlamalı). Kopyalarken eksik kalmış olabilir."
    try:
        r = (get or httpx.get)(GROQ_MODELLER, headers={"Authorization": f"Bearer {anahtar}"}, timeout=10)
    except httpx.HTTPError as e:
        return False, f"Groq anahtarı denenemedi, internet bağlantını kontrol et. ({type(e).__name__})"
    if r.status_code == 200:
        return True, "Yedek beyin anahtarı çalışıyor."
    if r.status_code == 429:
        return True, "Yedek beyin anahtarı geçerli (şu an kota dolu, biraz sonra düzelir)."
    if r.status_code in (401, 403):
        return False, "Bu Groq anahtarı geçersiz. console.groq.com'dan yeni bir anahtar oluşturup tekrar dene."
    return False, f"Groq anahtarı denenemedi (sunucu {r.status_code} döndürdü)."


def kaydet(anahtar: str | None = None, sehir: str | None = None, groq_anahtar: str | None = None) -> None:
    """Anahtarları Credential Manager'a (doğrulayarak), şehri ayar dosyasına yazar. Anahtar yazılamazsa
    anahtarlar.AnahtarHatasi (mesajında anahtar yok); o durumda hiçbir şey değişmez."""
    for ad, deger in (("GEMINI_API_KEY", anahtar), ("GROQ_API_KEY", groq_anahtar)):
        if deger and deger.strip():
            anahtarlar.yaz(ad, deger.strip())
            setattr(config, ad, deger.strip())
    if not config.AYAR_DOSYASI.exists():
        config.AYAR_DOSYASI.write_text(config.AYAR_SABLONU, encoding="utf-8")
    if sehir and sehir.strip():
        set_key(config.AYAR_DOSYASI, "VARSAYILAN_SEHIR", sehir.strip(), quote_mode="never", encoding="utf-8")
        os.environ["VARSAYILAN_SEHIR"] = sehir.strip()
        config.VARSAYILAN_SEHIR = sehir.strip()


def anahtar_sil(tur: str) -> dict:
    """Ayarlardaki 'Anahtarı sil': Credential Manager'dan (ve kalmışsa .env'den) siler."""
    ad = TURLER.get(str(tur))
    if ad is None:
        return {"ok": False, "mesaj": "Bilinmeyen anahtar.", "yeniden": False}
    kaynak = anahtarlar.kaynakli_oku(ad)[1]
    try:
        silindi = anahtarlar.sil(ad)
    except anahtarlar.AnahtarHatasi as e:
        return {"ok": False, "mesaj": f"Anahtar silinemedi: {anahtarlar.maskele(e)}", "yeniden": False}
    if kaynak == "ortam":
        return {"ok": False, "yeniden": False,
                "mesaj": f"Bu anahtar {ad} ortam değişkeninden geliyor; Windows ortam değişkenlerinden kaldır."}
    setattr(config, ad, "")
    if not silindi:
        return {"ok": True, "mesaj": "Kayıtlı bir anahtar yoktu.", "yeniden": False}
    return {"ok": True, "mesaj": "Anahtar silindi.", "yeniden": True}


def _durum(ad: str) -> dict:
    deger, kaynak = anahtarlar.kaynakli_oku(ad)
    return {"var": bool(deger), "son4": deger[-4:] if len(deger) >= 12 else "", "kaynak": kaynak}


def bilgi() -> dict:
    """HUD ayarları için: anahtarların kendisi DEĞİL, sadece kayıtlı olup olmadıkları ve son 4 haneleri."""
    gemini, groq = _durum("GEMINI_API_KEY"), _durum("GROQ_API_KEY")
    return {"anahtar_var": gemini["var"], "groq_var": groq["var"], "gemini": gemini, "groq": groq,
            "sehir": config.VARSAYILAN_SEHIR,
            "ayar_dosyasi": str(config.AYAR_DOSYASI)}


def yeniden_baslat_komutu() -> tuple:
    """(komut, çalışma klasörü): aynı Lotus'u yeniden açmak için."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--yeniden"], os.path.dirname(sys.executable)
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [pythonw if os.path.exists(pythonw) else sys.executable,
            str(config.KOK / "main.py"), "--yeniden"], str(config.KOK)


def yeniden_baslat() -> None:
    komut, klasor = yeniden_baslat_komutu()
    subprocess.Popen(komut, cwd=klasor, creationflags=subprocess.DETACHED_PROCESS)
