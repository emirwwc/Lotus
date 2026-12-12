"""Çalışma anı durumu (modüller arası paylaşılan küçük bayraklar)."""

oyun_modu = False         # tam ekran oyun/uygulama öndeyken ya da kullanıcı açınca
oyun_modu_elle = None     # kullanıcı elle açtı/kapattıysa True/False; otomatik algılama bunu ezmez
dil = "tr"                # ses tanıma dili; İngilizce pratik modunda "en"

# Sistem talimatına eklenecek metinleri üreten fonksiyonlar (kişilik, İngilizce modu...).
# Her Gemini oturumu başlarken çağrılır, böylece değişiklikler hemen etkili olur.
ek_talimatlar: list = []
