"""Çalışma anı durumu (modüller arası paylaşılan küçük bayraklar)."""

oyun_modu = False         # tam ekran oyun/uygulama öndeyken ya da kullanıcı açınca
oyun_modu_elle = None     # kullanıcı elle açtı/kapattıysa True/False; otomatik algılama bunu ezmez
dil = "tr"                # ses tanıma dili; İngilizce pratik modunda "en"
ciddi_an_bitis = 0.0      # time.monotonic(): bu ana kadar şakacı anlık duygu yok (deprem bildirimi)
# İşlenen turun kullanıcı sözü (görme araçları için). None: tur Lotus'un kendi başlattığı bir tur (takılma, deprem
# bildirimi, hatırlatma) ya da henüz bir istek yok: kamera/ekran araçları o zaman bakmaz (lotus/yetenekler/gorme.py).
kullanici_sozu = None

# Sürmekte olan Gemini Live sohbeti (lotus/canli.py: her sohbette yeni bir nesne); yoksa None. Kamera bununla kareyi
# hangi yoldan göndereceğini bilir ve isteği yapan sohbet kapandıysa açılmaz.
live_oturumu = None

# Sistem talimatına eklenecek metinleri üreten fonksiyonlar (kişilik, İngilizce modu...).
# Her Gemini oturumu başlarken çağrılır, böylece değişiklikler hemen etkili olur.
ek_talimatlar: list = []

# Yedek beyin (Groq): şu an cevabı Groq mu yazıyor? Araçlar buna göre davranır (ör. onay başlığında "Groq'a",
# internet aramasında Gemini'siz yol). Gemini kota beklemesindeyse arka plan işleri (günlük özet) Gemini'yi denemez.
yedek_aktif = False
# Unutma (lotus/unutma.py) her silmede artırır: klasik sohbet bir sonraki soruda, Canlı oturum cevaptan sonra yeniden
# kurulur; unutulan şey eski sohbet bağlamında kalmasın.
baglam_nesli = 0
gemini_beklemede = lambda: False  # noqa: E731  (yedek.Yonlendirici kurulunca kendi bekleme durumunu bağlar)


def gonderilecek_yer() -> str:
    """Onay kartlarında verinin gideceği yer: "Google'a" ya da yedek modda "Groq'a"."""
    return "Groq'a" if yedek_aktif else "Google'a"
