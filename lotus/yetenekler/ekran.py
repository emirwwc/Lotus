"""Ekranı görme: ekran görüntüsünü Gemini'ye gösterip soruyu cevaplatır.

Ortak görme kuralları lotus/yetenekler/gorme.py'de: Lotus kendiliğinden bakmaz; "sormadan bak" ayarı kapalıyken
(varsayılan) görüntü önizlemeli onayla gönderilir; bakılırken HUD'da "bakıyorum" göstergesi yanar.
"""
from google import genai
from PIL import ImageGrab

from .. import config, dis_icerik, durum
from ..onay import RED_MESAJI, Hata
from . import gorme


def araclar(onay, arayuz=None) -> list:
    istemci_ = []  # Gemini istemcisi ilk kullanımda kurulur: anahtarsız deneme modunda hiç kurulmaz

    def istemci():
        if not istemci_:
            istemci_.append(genai.Client(api_key=config.GEMINI_API_KEY))
        return istemci_[0]

    def ekrana_bak(soru: str) -> str:
        """Ekranın görüntüsünü alıp inceler ve kullanıcının ekranla ilgili sorusunu cevaplar
        ('ekranda ne var', 'bu hatayı açıkla', 'bu oyunda ne yapmalıyım', 'şu yazıyı oku' gibi).
        YALNIZ kullanıcı bu cümlede açıkça ekranla ilgili bir şey istediğinde çağır; kendiliğinden bakma.
        soru: kullanıcının ekranla ilgili sorusu."""
        if gorme.kendiliginden_mi():
            return gorme.KENDILIGINDEN
        if not config.GEMINI_API_KEY:
            return Hata("Ekrana bakmak için Gemini anahtarı gerekiyor; ⚙ ayarlarından ekleyebilirsin.")
        try:
            with gorme.gosterge(arayuz, "ekran"):
                goruntu = ImageGrab.grab()  # ana ekran
        except OSError as e:
            return Hata(f"Ekran görüntüsü alınamadı: {e}")
        veri = gorme.jpeg(goruntu, 1600, 80)

        # ONAY_ONCE'den çıkarılmışsa (gelişmiş ayar) eskisi gibi sorulmaz; "sormadan bak" ayarı ayrıca, yalnız
        # açık istekte onayı atlar.
        if onay is not None and (("ekrana_bak" in config.ONAY_ONCE and not gorme.sormadan_bakilabilir())
                                 or dis_icerik.kirli()):
            from . import discord
            ayrinti = f"Soru: {soru}" + (f"\n\n⚠ {discord.EKRAN_NOTU}" if discord.ekranda_mi() else "")
            if not onay.iste(f"Bu ekran görüntüsü {durum.gonderilecek_yer()} gönderilsin mi?", ayrinti,
                             resim=gorme.onizleme(goruntu)):
                return RED_MESAJI
        else:  # sorulmadan gönderiliyor: gönderilen görüntünün küçük hali önizleme kutusunda (geri sayım yok)
            gorme.kutu(arayuz, "donmus", resim=gorme.onizleme(goruntu), metin="Ekrana bakıyorum…", kaynak="ekran")
        try:
            with gorme.gosterge(arayuz, "ekran"):
                return gorme.gemini_sor(istemci(), veri, soru, "ekran görüntüsü")
        except Exception as e:
            return Hata(f"Görüntü incelenemedi: {e}")
        finally:
            gorme.kutu(arayuz, "kapat", kaynak="ekran")

    ekrana_bak.kendi_onayi = True
    return [ekrana_bak]
