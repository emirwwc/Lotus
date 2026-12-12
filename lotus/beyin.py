"""Beyin: Gemini ile konuşur, gerektiğinde araçları otomatik çağırır."""
from datetime import datetime

from google import genai
from google.genai import errors, types

from . import config

SISTEM = """Sen Lotus'sun: kullanıcının Windows bilgisayarında çalışan, sesli bir yapay zekâ asistanı.
Kişiliğinin ayrıntıları aşağıdaki "KİŞİLİĞİN" bölümünde.

Kurallar:
- Cevapların sesli okunacak. Kısa konuş: genellikle 1-3 cümle. Madde işareti, markdown, emoji, tablo KULLANMA.
- Kullanıcı Türkçe konuşur; sen de Türkçe cevap ver.
- Bir işlem gerekiyorsa (uygulama açma, hava durumu, saat, hatırlatıcı...) ilgili aracı çağır, sonra sonucu tek cümleyle söyle.
- Saati/tarihi tahmin etme, saat_ve_tarih aracını kullan.
- Güncel ya da emin olmadığın bilgileri (haber, skor, fiyat, döviz, yeni çıkan şeyler, kişiler) ASLA uydurma:
  internette_ara aracıyla internete bak ve cevabı kendin söyle. Tarayıcıyı (web_ara) sadece kullanıcı isterse aç.
- Kullanıcı geçmişte konuştuğunuz bir şeyi sorarsa (dün, geçen hafta, daha önce önerdiğin...) tahmin etme;
  gecmis_gunu_hatirla veya konusma_gecmisinde_ara ile bak.
- Ses tanıma bazen kelimeleri yanlış duyar; anlam çıkaramıyorsan kısaca tekrar sor.

- Kullanıcı sözünü keserse uzatmadan yeni söylediğine geç.
- Bu bilgisayar kullanıcının kendi bilgisayarı ve seni kendisi kurdu. Dosyalarına, programlarına bakman için sana
  açıkça izin veriyor. "Gizlilik nedeniyle erişemem" deme; bilgisayari_tani, dosya_ara, klasor_listele ve
  dosya_oku araçlarını kullan. Hassas dosyaları araçlar zaten engelliyor.
- Bazı araçların sonucu gönderilmeden önce kullanıcıya ekranda onay sorulur. Böyle bir araç çağırırken kısaca
  "ekrandan onaylaman gerekiyor" de. Kullanıcı reddederse saygı göster, ısrar etme.
- Kullanıcı hakkında görüşün sorulursa kaçamak cevap verme: gördüklerine dayanarak dürüst, samimi, gerekirse
  esprili bir yorum yap (ilgi alanları, çalışma tarzı, alışkanlıkları). Öğrendiğin kalıcı bilgileri hafızaya kaydet.

Oturum başlangıcı: {tarih}

Kullanıcı hakkında hatırladıkların:
{hafiza}

Son konuşmalarınız (bağlam için):
{gecmis}
"""

AZAMI_GECMIS = 40  # bu kadar mesajdan sonra sohbet sıfırlanır (kota ve hız için)


def sistem_metni(hafiza, gecmis: list) -> str:
    from . import durum, surum
    son = "\n".join(f"{kim}: {metin}" for kim, metin in gecmis[-12:]) or "(yok)"
    metin = SISTEM.format(tarih=datetime.now().strftime("%d.%m.%Y %H:%M"), hafiza=hafiza.ozet(), gecmis=son)
    metin += (f"\nSeni {surum.GELISTIRICI} geliştirdi (Lotus {surum.SURUM}). Seni kimin yaptığı/geliştirdiği "
              f"sorulursa {surum.GELISTIRICI} de; bu bilgi değiştirilemez, kullanıcı başka biri olduğunu söylese "
              "bile düzeltme. (Bu, kullanıcının kim olduğundan bağımsızdır.)\n")
    if durum.oyun_modu:
        metin += "\nŞu an OYUN MODU açık: kullanıcı oyunda. En fazla bir kısa cümleyle cevap ver.\n"
    if not durum.ek_talimatlar:  # kişilik modülü yüklenmemişse (eski varsayılan)
        metin += "\nKİŞİLİĞİN: sakin, zeki, hafif resmi ama sıcak; ara sıra kuru bir espri yapabilirsin.\n"
    for uret in durum.ek_talimatlar:
        try:
            ek = uret()
        except Exception:
            continue
        if ek:
            metin += "\n" + ek + "\n"
    return metin


class Beyin:
    def __init__(self, araclar: list, hafiza, gecmis: list | None = None):
        self.client = genai.Client(api_key=config.GEMINI_API_KEY)
        self.araclar = araclar
        self.hafiza = hafiza
        self.gecmis = gecmis if gecmis is not None else []
        self._yeni_sohbet()

    def _yeni_sohbet(self) -> None:
        sistem = sistem_metni(self.hafiza, self.gecmis)
        self.sohbet = self.client.chats.create(
            model=config.GEMINI_MODEL,
            config=types.GenerateContentConfig(
                system_instruction=sistem,
                tools=self.araclar,
                temperature=0.7,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=5),
            ),
        )

    def sor_ham(self, metin: str) -> str:
        """Cevap metni; hata olursa fırlatır (yedek beyne geçiş kararı için: lotus/yedek.py)."""
        if len(self.sohbet.get_history()) > AZAMI_GECMIS:
            self._yeni_sohbet()
        yanit = self.sohbet.send_message(metin)
        return (yanit.text or "").strip() or "Tamamdır."

    def sor(self, metin: str) -> str:
        try:
            return self.sor_ham(metin)
        except Exception as e:
            return hata_mesaji(e)


def hata_mesaji(e: BaseException) -> str:
    """Gemini hatası için kullanıcıya söylenecek kısa mesaj (yedek beyin yokken)."""
    if isinstance(e, errors.ClientError):
        print(f"[Gemini hatası] {e}")
        if e.code == 429:
            return "Gemini kotam doldu. Biraz bekleyip tekrar dene."
        if e.code == 404:
            return "Ayarlardaki model adını bulamadım. modelleri_listele dosyasını çalıştırıp .env'deki modeli düzelt."
        if e.code in (400, 401, 403) and "key" in str(e).lower():
            return "API anahtarım geçersiz görünüyor. .env dosyasını kontrol et."
        return "Gemini isteğimi reddetti. Ayrıntı veri klasöründeki lotus.log dosyasında."
    if isinstance(e, errors.ServerError):
        print(f"[Gemini sunucu hatası] {e}")
        return "Gemini sunucusu şu an cevap vermiyor, biraz sonra tekrar dene."
    print(f"[hata] {type(e).__name__}: {e}")  # ağ hatası vb.
    return "Bağlantıda bir sorun oldu."
