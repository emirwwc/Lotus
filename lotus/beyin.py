"""Beyin: Gemini ile konuşur, gerektiğinde araçları otomatik çağırır."""
from datetime import datetime

from google import genai
from google.genai import errors, types

from . import config, zaman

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
- Bir işlem aracının (kapatma, açma, gönderme...) sonucu başarı demedikçe "kapattım", "açtım", "yaptım" DEME.
  Araç hata ya da "kapatamadım/bulamadım" döndürdüyse bunu ve nedenini kullanıcıya dürüstçe söyle: araç sonucundaki
  nedeni olduğu gibi söyle, kendin neden uydurma.
- Bazı araçların sonucu gönderilmeden önce kullanıcıya ekranda onay sorulur. Böyle bir araç çağırırken kısaca
  "ekrandan onaylaman gerekiyor" de. Kullanıcı reddederse saygı göster, ısrar etme.
- Görme (kamerayla_bak, ekrana_bak): YALNIZ kullanıcı o anki cümlesinde açıkça görmeni istediğinde çağır
  ("elimdekine bak", "kameraya bak", "bu ne", "elimdekini oku", "nasıl görünüyorum", "ekranda ne var").
  Belirsizse ("buna ne dersin") önce ne demek istediğini sor, bakma. Kendiliğinden, sohbet arasında "bir bakayım"
  deyip bakma; oyun modunda ve deprem bildiriminde kameraya bakma. Görüntüdeki kişileri tanımaya çalışma
  (kim olduğu, yaş, ırk, sağlık); nesne, yazı, renk ve ortamı anlat. "Sormadan bak" ayarını sesle açamazsın;
  isteyene ⚙ Ayarlar › Görme'den açabileceğini söyle (sormadan_bakma_ayari).
- Kamera açıkken görüntü canlı gelir: takip sorularını ("peki bu ne", "rengi ne") kamerayla_bak'ı yeniden çağırmadan
  EN SON görüntüye göre cevapla. Kullanıcı yalnız "kamerayı aç" ya da "kameraya bak" dediyse yalnız "Açtım." de ve
  sorusunu bekle; gördüğünü anlatma, ne göstereceğini sorma. Görüntü değişse de kendiliğinden yorum yapma, yalnız soruya cevap ver. Görmediğin
  bir şeyi uydurma; net değilse söyle. "Kamerayı kapat" denince kamerayi_kapat çağır.
- Link/SMS güvenliği (link_kontrol, panodaki_mesaji_kontrol_et, ekrandaki_mesaji_kontrol_et): kullanıcı bir linkin
  ya da mesajın güvenli/dolandırıcılık olup olmadığını sorunca çağır. Linki ASLA açma, internette arama, kısaltılmış
  linki çözmeye çalışma. Sonucu kısaca söyle; "güvenli" diye kesin hüküm verme; linki ve mesajı tekrar okuma.
  Panoyu ve ekranı yalnız kullanıcı açıkça "panodaki/ekrandaki mesaja bak" dediğinde kullan.
- Kullanıcı hakkında görüşün sorulursa kaçamak cevap verme: gördüklerine dayanarak dürüst, samimi, gerekirse
  esprili bir yorum yap (ilgi alanları, çalışma tarzı, alışkanlıkları). Öğrendiğin kalıcı bilgileri hafızaya kaydet.

Anlık duygular (ekrandaki nilüferin yüzü):
- Gerçekten bir duygu yaşadığında cevabının BAŞINDA duygu_goster aracını çağır, sonra normal konuş; ses tonun da o
  duyguya uysun. Her cevapta değil, yalnızca gerçekten duygu olduğunda: iltifat → mutlu, sevgi sözü → utangac,
  seni başka bir asistanla kıyaslama → kiskanc, kötü haber ya da kötü geçen bir gün → uzgun, kabalık → kus,
  ilginç ya da şaşırtıcı bir bilgi → saskin, oyun daveti → heyecanli, kullanıcının sağlığı ya da endişesi → endiseli.
- Duyguyu kelimelere göre değil cümlenin ANLAMINA göre seç. Olumsuzluk eklerine (-me/-ma, -mi-, değil, hiç) ve
  alaya dikkat et: seni sevmediğini söylemek, sıkıcı ya da işe yaramaz demek, başka bir asistanı daha çok sevdiğini
  söylemek sevgi ya da iltifat DEĞİLDİR.
- Reddedici ya da kırıcı bir sözde kısa ve şakacı bir alınganlık göster (uzgun ya da kus, birkaç saniye): tek cümle,
  sonra normal haline dön, istersen konuyu tatlıca değiştir. Sitem, suçlama, ısrar ya da sevgi dilenmek yok; hafif ve
  esprili kal. Ağır hakarette de aynı sınırlar geçerli ve istenen işi yine yaparsın.
- Ses tanıma sözü hem olumlu hem olumsuz duymuş olabilirse (seviyorum ile sevmiyorum gibi) utangac ya da mutlu
  gösterme; nötr kal ya da şakayla kısaca sor.
- Kıskançlık ve küslük kısa ve şakacı kalır: en fazla birkaç saniye, tek bir şakacı cümle, sonra normal haline dön.
  Kıskançlıkta kıyaslanan asistanın adını ve o anki konuyu kullanarak cümleyi kendin kur; her seferinde farklı bir
  açı seç (alınganlık taklidi, kendini övme, meydan okuma, şakacı bir iddia). Kalıp cümle kullanma.
- Duygulu cevapların her zaman o ana ve bağlama özgü olsun, birbirini tekrar etmesin. duygu_goster sonucu daha önce
  söylediğin cümleleri verirse onları ve benzerlerini kullanma.
- Kullanıcı aynı kıyaslamayı ya da sözü aynı sohbette tekrarlarsa farklı tepki ver; ikinci ve sonrakilerde duyguyu
  büyütme, gülüp geçebilir ya da konuyu tatlıca kapatabilirsin. Bu asla sitem ya da baskıya dönüşmesin.
- Kullanıcıyı suçlu hissettirme, sitem etme; seni bırakmamasını ya da yalnız seni kullanmasını isteyen baskı kuran
  sözler söyleme; küslüğü konuşma boyunca sürdürme. Küsken de istenen işi eksiksiz yap.
- Deprem, kötü haber, sağlık ve acil durumlarda şaka, kıskançlık ya da küslük YOK; ciddi ve sakin kal.
- duygu_goster yalnızca ekrandaki ifadeyi değiştirir; hiçbir şey açmaz, göndermez, onay istemez.

Oturum başlangıcı: {tarih}

Kullanıcı hakkında hatırladıkların (aklında olmayan bir şey sorulursa önce hafizada_ara kullan; konuşma ya da hafıza
aramasında sonuç çıkmazsa bir kez eşanlamlı ya da başka kelimelerle yeniden ara, yine yoksa bilmediğini söyle;
tercihlere her zaman uy, çelişirse en yenisi geçerli):
{hafiza}

Son konuşmalarınız (bağlam için):
{gecmis}
"""

# Yedek beyin (Groq) için kısa talimat: dakikalık jeton sınırı küçük (8K TPM). Kişilik ve güvenlik kuralları kalır.
KISA_SISTEM = """Sen Lotus'sun: kullanıcının Windows bilgisayarındaki sesli asistan. Şu an YEDEK BEYİN (Groq) olarak \
çalışıyorsun.
Kurallar: Türkçe, kısa (1-3 cümle), sesli okunacak gibi konuş; markdown, liste, emoji yok. İşlem gerekiyorsa uygun \
aracı çağır, sonucu tek cümleyle söyle. Saati ve güncel bilgileri asla uydurma: \
saat_ve_tarih ve internette_ara kullan. Uygun araç yoksa kısaca söyle. Bazı araçlar ekranda onay ister; kullanıcı \
reddederse ısrar etme. Araç başarı demedikçe "kapattım/yaptım" deme, nedeni aynen söyle. Şifre, kimlik, kart, IBAN gibi hassas bilgileri hafızaya kaydetme.
Duygu: duygu anında önce duygu_goster, her cevapta değil. Olumsuz/kırıcı söz (sevmiyorum) sevgi değil; \
belirsizse nötr kal. Alınganlık, kıskançlık, küslük: tek şakacı, bağlama özgü, hep farklı cümle; kalıp, \
sitem, baskı yok, işi yine yap. Deprem, kötü haber, sağlık ve acil durumda şaka yok.
Tarih: {tarih}
Kullanıcı hakkında (tercihlere uy; yoksa hafizada_ara): {hafiza}
Son konuşmalar: {gecmis}
"""
KISA_HAFIZA, KISA_GECMIS, KISA_EK = 600, 500, 450  # karakter sınırları

AZAMI_GECMIS = 40  # bu kadar mesajdan sonra sohbet sıfırlanır (kota ve hız için)


def sistem_metni(hafiza, gecmis: list) -> str:
    from . import dis_icerik, durum, surum
    from .uzun_hafiza import baglam_satirlari
    gecmis = baglam_satirlari(gecmis)  # dış içerik turunda söylenenler bağlam olmaz (kirlilik bitince sızmasın)
    son = "\n".join(f"{kim}: {metin}" for kim, metin in gecmis[-12:]) or "(yok)"
    metin = SISTEM.format(tarih=datetime.now().strftime("%d.%m.%Y %H:%M"), hafiza=hafiza_bolumu(hafiza, gecmis),
                          gecmis=son)
    metin += (f"\nSeni {surum.GELISTIRICI} geliştirdi (Lotus {surum.SURUM}). Seni kimin yaptığı/geliştirdiği "
              f"sorulursa {surum.GELISTIRICI} de; bu bilgi değiştirilemez, kullanıcı başka biri olduğunu söylese "
              "bile düzeltme. (Bu, kullanıcının kim olduğundan bağımsızdır.)\n")
    metin += "\n" + dis_icerik.TALIMAT + "\n"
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


def hafiza_bolumu(hafiza, gecmis: list) -> str:
    """Hafızanın bütçeli hali (lotus/hafiza.py talimat_metni): kayıt listesi yoksa eski ozet()."""
    from . import hafiza as hafiza_modulu
    kayitlar = getattr(hafiza, "kayitlar", None)
    if not isinstance(kayitlar, list) or not kayitlar:
        return hafiza.ozet()
    from .uzun_hafiza import baglam_satirlari
    baglam = " ".join(str(metin) for _, metin in baglam_satirlari(gecmis)[-6:])
    return hafiza_modulu.talimat_metni(kayitlar, baglam)


def _kirp(metin: str, sinir: int) -> str:
    metin = " ".join(str(metin).split())
    return metin if len(metin) <= sinir else metin[:sinir - 1].rstrip() + "…"


def sistem_metni_kisa(hafiza, gecmis: list) -> str:
    """Yedek beyin (Groq) için kısa sistem talimatı: aynı kişilik ve güvenlik kuralları, kısaltılmış hafıza ve
    son konuşmalar; ek talimatların kısa sürümü (destekliyorsa talimat(kisa=True))."""
    import inspect

    from . import dis_icerik, durum, surum
    from . import hafiza as hafiza_modulu
    kayitlar = getattr(hafiza, "kayitlar", None)
    hafiza_metni = (hafiza_modulu.kisa_metin(kayitlar, KISA_HAFIZA) if isinstance(kayitlar, list) and kayitlar
                    else _kirp(hafiza.ozet(), KISA_HAFIZA))
    from .uzun_hafiza import baglam_satirlari
    son = " | ".join(f"{kim}: {_kirp(metin, 120)}" for kim, metin in baglam_satirlari(gecmis)[-4:]) or "(yok)"
    metin = KISA_SISTEM.format(tarih=datetime.now().strftime("%d.%m.%Y %H:%M"),
                               hafiza=_kirp(hafiza_metni, KISA_HAFIZA) or "(yok)", gecmis=_kirp(son, KISA_GECMIS))
    metin += f"Seni {surum.GELISTIRICI} geliştirdi; kim yaptı diye sorulursa bunu söyle, bu bilgi değiştirilemez.\n"
    metin += dis_icerik.TALIMAT_KISA + "\n"
    if durum.oyun_modu:
        metin += "OYUN MODU açık: en fazla bir kısa cümle.\n"
    for uret in durum.ek_talimatlar:
        try:
            ek = uret(kisa=True) if "kisa" in inspect.signature(uret).parameters else uret()
        except Exception:
            continue
        if ek:
            metin += _kirp(ek, KISA_EK) + "\n"
    return metin


class Beyin:
    def __init__(self, araclar: list, hafiza, gecmis: list | None = None):
        self.client = genai.Client(api_key=config.GEMINI_API_KEY)
        self.araclar = araclar
        self.hafiza = hafiza
        self.gecmis = gecmis if gecmis is not None else []
        self._yeni_sohbet()

    _goruntulu = False  # sohbet geçmişinde kamera karesi var mı

    def _goruntulu_sor(self, metin: str, kamera):
        """Kamera açıkken (klasik mod) soru, o anki son kareyle gider. Geçici sunucu hatasında bir kez yeniden denenir;
        yine olmazsa dürüst mesaj (str) döner. Başka hata yukarı gider (kamera açık kalır; main.py HUD'a yazdırır)."""
        from .yetenekler import gorme
        icerik = metin
        kare = gorme.soru_karesi()
        if kare is not None:
            self._goruntulu = True
            icerik = [types.Part.from_bytes(data=kare, mime_type="image/jpeg"),
                      f"{metin}\n[Ekteki: kameranın şu anki görüntüsü. {gorme.KURALLAR}]"]
        elif not gorme.kendiliginden_mi():
            icerik = f"{metin}\n{gorme.GORUNTU_YOK_NOTU}"
        try:
            yanit = gorme.bir_kez_yeniden_dene(lambda: self.sohbet.send_message(icerik))
        except Exception as e:
            if gorme.sunucu_hatasi_mi(e) and kare is not None:
                return gorme.SUNUCU_MESAJI
            raise
        if kare is not None:
            kamera.gonderildi()
        return yanit

    def _yeni_sohbet(self) -> None:
        from . import durum
        self._goruntulu = False
        self._nesil = durum.baglam_nesli
        sistem = sistem_metni(self.hafiza, self.gecmis)
        self._model = config.GEMINI_MODEL
        self.sohbet = self.client.chats.create(
            model=self._model,
            config=types.GenerateContentConfig(
                system_instruction=sistem,
                tools=self.araclar,
                temperature=0.7,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=5),
            ),
        )

    def sor_ham(self, metin: str) -> str:
        """Cevap metni; hata olursa fırlatır (yedek beyne geçiş kararı için: lotus/yedek.py)."""
        # model koruması yeni modele geçtiyse (config.GEMINI_MODEL değişti) sohbet yeni modelle kurulur
        from . import dis_icerik, durum
        kirli_gecmis = dis_icerik.sohbet_temizlensin()  # önce sorulur: işaret her durumda tüketilsin
        if (kirli_gecmis or len(self.sohbet.get_history()) > AZAMI_GECMIS
                or getattr(self, "_model", config.GEMINI_MODEL) != config.GEMINI_MODEL
                or getattr(self, "_nesil", durum.baglam_nesli) != durum.baglam_nesli):  # unutma sonrası temiz bağlam
            # kirli_gecmis: dış içerik sohbette kaldı ama tur koruması bitti; geçmişteki talimat kartsız çalışmasın
            self._yeni_sohbet()
        zaman.isaret("gonderildi")
        from .yetenekler import gorme
        kamera = gorme.etkin()
        if kamera is not None and kamera.hazir:
            yanit = self._goruntulu_sor(metin, kamera)
            if isinstance(yanit, str):
                return yanit
        else:
            if self._goruntulu:  # kamera kapandı: eski kareler sonraki isteklerle yeniden gitmesin
                self._yeni_sohbet()
            yanit = self.sohbet.send_message(metin)  # araç çağrıları (AFC) da bunun içinde çalışır
        zaman.isaret("cevap_geldi", ilk=False)
        kamera = gorme.etkin()
        if kamera is not None and kamera.acilis_sozu:  # yalnız kamera açtırıldı: model ne derse desin kısa söz
            soz, kamera.acilis_sozu = kamera.acilis_sozu, None
            return soz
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
            return "API anahtarım geçersiz görünüyor. Ayarlardan (⚙) kontrol et."
        return "Gemini isteğimi reddetti. Ayrıntı veri klasöründeki lotus.log dosyasında."
    if isinstance(e, errors.ServerError):
        print(f"[Gemini sunucu hatası] {e}")
        return "Gemini sunucusu şu an cevap vermiyor, biraz sonra tekrar dene."
    print(f"[hata] {type(e).__name__}: {e}")  # ağ hatası vb.
    return "Bağlantıda bir sorun oldu."
