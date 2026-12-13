"""Ekranı görme: ekran görüntüsünü Gemini'ye gösterip soruyu cevaplatır."""
import base64
import io

from google import genai
from google.genai import types
from PIL import ImageGrab

from .. import config
from ..onay import RED_MESAJI, Hata


def araclar(onay) -> list:
    istemci_ = []  # Gemini istemcisi ilk kullanımda kurulur: anahtarsız deneme modunda hiç kurulmaz

    def istemci():
        if not istemci_:
            istemci_.append(genai.Client(api_key=config.GEMINI_API_KEY))
        return istemci_[0]

    def ekrana_bak(soru: str) -> str:
        """Ekranın görüntüsünü alıp inceler ve kullanıcının ekranla ilgili sorusunu cevaplar
        ('ekranda ne var', 'bu hatayı açıkla', 'bu oyunda ne yapmalıyım', 'şu yazıyı oku' gibi).
        soru: kullanıcının ekranla ilgili sorusu."""
        if not config.GEMINI_API_KEY:
            return Hata("Ekrana bakmak için Gemini anahtarı gerekiyor; ⚙ ayarlarından ekleyebilirsin.")
        try:
            goruntu = ImageGrab.grab()  # ana ekran
        except OSError as e:
            return Hata(f"Ekran görüntüsü alınamadı: {e}")
        goruntu.thumbnail((1600, 1600))
        tampon = io.BytesIO()
        goruntu.convert("RGB").save(tampon, "JPEG", quality=80)

        if onay is not None and "ekrana_bak" in config.ONAY_ONCE:
            kucuk = goruntu.copy()
            kucuk.thumbnail((480, 480))
            on = io.BytesIO()
            kucuk.convert("RGB").save(on, "JPEG", quality=70)
            resim = "data:image/jpeg;base64," + base64.b64encode(on.getvalue()).decode()
            if not onay.iste("Bu ekran görüntüsü Google'a gönderilsin mi?", f"Soru: {soru}", resim=resim):
                return RED_MESAJI
        try:
            yanit = istemci().models.generate_content(
                model=config.GEMINI_MODEL,
                contents=[types.Part.from_bytes(data=tampon.getvalue(), mime_type="image/jpeg"),
                          f"Kullanıcının sorusu: {soru}\nBu ekran görüntüsüne bakarak Türkçe, kısa ve net cevap ver "
                          "(cevap sesli okunacak: markdown, madde işareti, kod bloğu kullanma). "
                          "Gerekirse ekrandaki önemli yazıları aynen aktar."],
            )
            return yanit.text or Hata("Görüntüden bir şey çıkaramadım.")
        except Exception as e:
            return Hata(f"Görüntü incelenemedi: {e}")

    ekrana_bak.kendi_onayi = True
    return [ekrana_bak]
