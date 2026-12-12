"""Ayarlar: .env dosyasından okunur. API anahtarları ise Windows Credential Manager'dadır (lotus/anahtarlar.py);
.env'de anahtar bulunursa ilk açılışta oraya taşınır.

Klasörler:
- KAYNAK: programla birlikte gelen salt okunur dosyalar (ui/). .exe'de PyInstaller'ın açtığı geçici klasör.
- KULLANICI: o kişiye ait ayarlar (.env, API anahtarı) ve veriler (veri/: hafıza, konuşmalar, notlar...).
  Geliştirirken proje klasörü; .exe olarak çalışınca %APPDATA%\\Lotus. Böylece .exe'yi alan her kişi
  kendi boş hafızasıyla ve kendi API anahtarıyla başlar; senin verilerin ve anahtarın pakete girmez.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from . import anahtarlar

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

KOK = Path(__file__).resolve().parent.parent           # kaynak kod klasörü
PAKET = bool(getattr(sys, "frozen", False)) or os.getenv("LOTUS_PAKET_TEST") == "1"  # .exe olarak mı çalışıyor
KAYNAK = Path(getattr(sys, "_MEIPASS", KOK))
if PAKET:
    KULLANICI = Path(os.getenv("LOTUS_KULLANICI_DIZINI") or Path(os.environ.get("APPDATA", Path.home())) / "Lotus")
else:
    KULLANICI = KOK
KULLANICI.mkdir(parents=True, exist_ok=True)
AYAR_DOSYASI = KULLANICI / ".env"

AYAR_SABLONU = """# Lotus ayarları. Değiştirdikten sonra Lotus'u kapatıp yeniden aç.
# API anahtarları (Gemini, isteğe bağlı Groq) bu dosyada DEĞİL, Windows Credential Manager'da saklanır.
# Lotus'taki ⚙ Ayarlar ekranından gir, değiştir ya da sil. Ücretsiz Gemini anahtarı: https://aistudio.google.com/apikey
# (Buraya GEMINI_API_KEY=... satırı yazarsan Lotus ilk açılışta onu Credential Manager'a taşır ve satırı siler.)

# Klasik moddaki ses (Edge): tr-TR-EmelNeural (kadın) ya da tr-TR-AhmetNeural (erkek)
LOTUS_SES=tr-TR-EmelNeural
# Hava durumu için varsayılan şehir
VARSAYILAN_SEHIR=İstanbul
# İsteğe bağlı: tam web araması için ücretsiz Tavily anahtarı (https://tavily.com). Buraya TAVILY_API_KEY=...
# yazarsan Lotus ilk açılışta onu da Credential Manager'a taşır.
"""
if PAKET and not AYAR_DOSYASI.exists():
    AYAR_DOSYASI.write_text(AYAR_SABLONU, encoding="utf-8")  # ilk açılış: boş ayar dosyası
_ORTAMDAKI_ANAHTARLAR = {ad for ad in anahtarlar.ADLAR if os.environ.get(ad, "").strip()}
load_dotenv(AYAR_DOSYASI)
for _ad in anahtarlar.ADLAR:  # .env'den gelen anahtarlar ortam değişkeninde durmasın (alt süreçlere de geçmesin)
    if _ad not in _ORTAMDAKI_ANAHTARLAR:
        os.environ.pop(_ad, None)
ANAHTAR_TASIMA = anahtarlar.baslat(AYAR_DOSYASI)  # {ad: "tasindi" | "basarisiz"}

GEMINI_API_KEY = anahtarlar.oku("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
# İnternet araması (Google Arama bağlantısı) için kullanılan model
ARAMA_MODEL = os.getenv("ARAMA_MODEL", GEMINI_MODEL).strip()

# Yedek beyin (Groq): Gemini kotası dolunca kullanılır. Anahtar yoksa hiç devreye girmez.
GROQ_API_KEY = anahtarlar.oku("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()  # araç çağırmayı destekleyen üretim modeli
# Deneme ve sorun giderme: otomatik (Gemini, olmazsa Groq), groq (Gemini hiç denenmez), gemini (Groq kullanılmaz)
BEYIN = os.getenv("BEYIN", "otomatik").strip().lower() or "otomatik"

# İsteğe bağlı: tam web araması (Tavily)
TAVILY_API_KEY = anahtarlar.oku("TAVILY_API_KEY")

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small").strip()
# otomatik: NVIDIA ekran kartı + kütüphaneler (requirements-gpu.txt) varsa alt süreçte denenir (lotus/gpu.py);
# cuda: zorla ekran kartı; cpu: her zaman işlemci. .exe her zaman işlemci kullanır.
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "otomatik").strip().lower() or "otomatik"


def _sayi(ad: str, varsayilan: int) -> int:
    try:
        return max(1, int(os.getenv(ad, "").strip()))
    except ValueError:
        return varsayilan


# Ses tanıma modellerinin kullanabileceği işlemci çekirdeği (asıl model / uyandırma + canlı altyazı modeli)
WHISPER_CEKIRDEK = _sayi("WHISPER_CEKIRDEK", 4)

SES = os.getenv("LOTUS_SES", "tr-TR-EmelNeural").strip()
SES_HIZI = os.getenv("LOTUS_SES_HIZI", "+5%").strip()

# Mod: "live" (Gemini Live, gerçek zamanlı) veya "klasik" (yazıya dök -> Gemini -> Edge sesi)
MOD = os.getenv("LOTUS_MOD", "live").strip().lower()
LIVE_MODEL = os.getenv("LIVE_MODEL", "gemini-3.8-live").strip()
LIVE_SES = os.getenv("LIVE_SES", "Zephyr").strip()
# Kulaklık kullanıyorsan 1 yap: Lotus konuşurken de mikrofonu tam dinler (söz kesme daha rahat olur)
KULAKLIK = os.getenv("KULAKLIK", "0").strip() == "1"
# Hoparlörle kullanımda Lotus konuşurken sözünü kesmek için gereken ses şiddeti (yüksek = daha zor)
SOZ_KESME_ESIGI = float(os.getenv("SOZ_KESME_ESIGI", "0.12"))

def _liste(ad: str, varsayilan: str) -> set:
    return {x.strip() for x in os.getenv(ad, varsayilan).split(",") if x.strip()}


# Sonucu Google'a gitmeden önce onay isteyen araçlar (virgülle ayır; boş bırakırsan hiç sormaz)
ONAY_GEREKEN = _liste("ONAY_GEREKEN", "bilgisayari_tani,dosya_oku,pano_oku")
# Yapılmadan ÖNCE onay isteyen araçlar (ekran görüntüsü gönderme, yazı yazma, tuşa basma, kapatma...)
ONAY_ONCE = _liste("ONAY_ONCE", "ekrana_bak,yazi_yaz,tus_bas,pencere_kapat,uygulama_kapat")

# Kısayol tuşu: Lotus konuşuyorsa susturur, değilse "Lotus" demeden dinlemeye başlar
KISAYOL = os.getenv("KISAYOL", "ctrl+alt+l").strip()
# Uyandırma kelimesini önce bu küçük modelle ara (hızlı); bulursa asıl modelle yazıya dök
UYANDIRMA_MODELI = os.getenv("UYANDIRMA_MODELI", "tiny").strip()
UYANDIRMA_CEKIRDEK = _sayi("UYANDIRMA_CEKIRDEK", 2)
# Tam ekran bir uygulama (oyun) öndeyken oyun modunu kendiliğinden aç
OTOMATIK_OYUN_MODU = os.getenv("OTOMATIK_OYUN_MODU", "1").strip() == "1"

VARSAYILAN_SEHIR = os.getenv("VARSAYILAN_SEHIR", "İstanbul").strip()


def _ondalik(ad: str, varsayilan: float) -> float:
    try:
        return float(os.getenv(ad, "").strip().replace(",", "."))
    except ValueError:
        return varsayilan


# Bu kadar sessizlik olunca cümle bitti sayılır (sn). Cümlelerin bölünüyorsa artır.
SESSIZLIK_SN = min(3.0, max(0.3, _ondalik("SESSIZLIK_SN", 0.7)))

# Gemini kotası dolunca bu kadar dakika Gemini hiç denenmez, doğrudan yedek beyin (Groq) kullanılır
YEDEK_BEKLEME_DK = max(0.5, _ondalik("YEDEK_BEKLEME_DK", 10))

# Deprem bildirimi (AFAD, ulaşılamazsa Kandilli). Erken uyarı DEĞİLDİR: bilgi deprem olduktan dakikalar sonra gelir.
DEPREM_BILDIRIM = os.getenv("DEPREM_BILDIRIM", "1").strip() != "0"
DEPREM_ESIK = _ondalik("DEPREM_ESIK", 4.5)            # Türkiye'nin herhangi bir yerinde bu büyüklük ve üstü
DEPREM_YAKIN_ESIK = _ondalik("DEPREM_YAKIN_ESIK", 3.5)  # VARSAYILAN_SEHIR'e DEPREM_YAKIN_KM içinde bu ve üstü
DEPREM_YAKIN_KM = _ondalik("DEPREM_YAKIN_KM", 100)

# 1: Lotus sadece adı geçen cümlelere cevap verir (istisnalar: sadece "Lotus" deyince ya da Lotus soru
#    sorunca bir sonraki cümle; onay kartı açıkken evet/hayır). 0: adından sonra TAKIP_SURESI boyunca sohbet.
SADECE_ISIMLE = os.getenv("SADECE_ISIMLE", "1").strip() == "1"
ISTISNA_SURESI = float(os.getenv("ISTISNA_SURESI", "8"))  # istisnada cevabını vermek için süre (sn)

# SADECE_ISIMLE=0 iken: uyandırma kelimesinden sonra bu kadar saniye "Lotus" demeden konuşmaya devam edebilirsin
TAKIP_SURESI = float(os.getenv("TAKIP_SURESI", "10"))

VERI = KULLANICI / "veri"  # hafıza, konuşmalar, notlar, hatırlatıcılar, kişilik, kelimeler, log
VERI.mkdir(exist_ok=True)
