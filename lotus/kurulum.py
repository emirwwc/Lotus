"""İlk kurulum ve ayarlar: Gemini (ve isteğe bağlı yedek beyin Groq) API anahtarını deneme/kaydetme, şehir,
Lotus'u yeniden başlatma.

Anahtar sadece kullanıcının kendi ayar dosyasına (config.AYAR_DOSYASI) yazılır; hiçbir yerde gösterilmez
ve log'a yazılmaz.
"""
import os
import re
import subprocess
import sys

from dotenv import set_key

from . import config

ANAHTAR_SAYFASI = "https://aistudio.google.com/apikey"
GROQ_ANAHTAR_SAYFASI = "https://console.groq.com/keys"
GROQ_MODELLER = "https://api.groq.com/openai/v1/models"


def anahtar_dene(anahtar: str) -> tuple:
    """(geçerli_mi, açıklama). Anahtarla küçük bir istek yapar."""
    anahtar = anahtar.strip()
    if not anahtar:
        return False, "Önce anahtarı kutuya yapıştır."
    if len(anahtar) < 30 or not re.fullmatch(r"[\w.\-]+", anahtar):
        return False, "Bu bir Gemini API anahtarına benzemiyor. Kopyalarken eksik ya da fazla bir şey kalmış olabilir."
    from google import genai
    istemci = genai.Client(api_key=anahtar)  # değişkende tut: geçici nesne istekten önce kapanıyor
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
    """Ayar dosyasında ilgili satırları günceller (diğer satırlara dokunmaz)."""
    if not config.AYAR_DOSYASI.exists():
        config.AYAR_DOSYASI.write_text(config.AYAR_SABLONU, encoding="utf-8")
    if anahtar:
        set_key(config.AYAR_DOSYASI, "GEMINI_API_KEY", anahtar.strip(), quote_mode="never", encoding="utf-8")
        os.environ["GEMINI_API_KEY"] = anahtar.strip()
        config.GEMINI_API_KEY = anahtar.strip()
    if groq_anahtar:
        set_key(config.AYAR_DOSYASI, "GROQ_API_KEY", groq_anahtar.strip(), quote_mode="never", encoding="utf-8")
        os.environ["GROQ_API_KEY"] = groq_anahtar.strip()
        config.GROQ_API_KEY = groq_anahtar.strip()
    if sehir and sehir.strip():
        set_key(config.AYAR_DOSYASI, "VARSAYILAN_SEHIR", sehir.strip(), quote_mode="never", encoding="utf-8")
        os.environ["VARSAYILAN_SEHIR"] = sehir.strip()
        config.VARSAYILAN_SEHIR = sehir.strip()


def bilgi() -> dict:
    return {"anahtar_var": bool(config.GEMINI_API_KEY), "groq_var": bool(config.GROQ_API_KEY),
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
