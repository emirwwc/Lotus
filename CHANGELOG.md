# Değişiklikler

## Yayımlanmamış

### Yeni
- **Yeni sürüm bildirimi:** Lotus günde en fazla bir kez GitHub'daki son sürüme bakar. Yeni bir sürüm çıktıysa ekranda küçük bir kart gösterir ve bir kez kısaca söyler (oyun modunda ve deprem bildirimi varken yalnız kart). Kartta "Sayfayı aç", "Daha sonra" (3 gün sonra yeniden) ve "Bu sürümü atla" var. "Lotus, güncelleme var mı?" diye de sorabilirsin. Hiçbir şey kendiliğinden indirilmez ya da kurulmaz; istekte kimlik ya da istatistik gönderilmez. Ayarlardaki "Yeni sürümleri kontrol et" ile kapatabilirsin.
- **Ekran kartı hızlandırması (NVIDIA):** NVIDIA ekran kartın varsa ⚙ Ayarlar'dan ses tanımayı hızlandıran NVIDIA dosyalarını (~1,3 GB indirme, diskte ~1,9 GB) indirebilirsin. NVIDIA dosyaları NVIDIA lisansıyla PyPI'dan indirilir; her dosya Lotus'ta yazılı SHA-256 özetiyle doğrulanır. İndirme arka planda sürer, iptal edilebilir ve kaldığı yerden devam eder. Ardından ekran kartı denenir; çalışırsa Lotus'u yeniden başlatınca ses tanıma ekran kartında çalışır, çalışmazsa Lotus işlemciyle devam eder ve nedenini söyler. "Kaldır" ile istediğin an silebilirsin.
- **Canlı kamera:** "Lotus, elimdekine bak", "bu ne?", "elimdekini oku" ya da "nasıl görünüyorum?" dediğinde kamera açılır ve ekranda canlı görüntüsü görünür. Kamera açıkken "Lotus" demeden arka arkaya soru sorabilirsin; Lotus en son görüntüye bakar, sormadığın sürece yorum yapmaz. Yalnız "kamerayı aç" ya da "kameraya bak" dersen "Açtım." deyip sorunu bekler. Pencerede sürekli "● Canlı, Gemini görüyor" yazar. Kamera sen kapatana kadar açık kalır; 30 saniye konuşma olmazsa Google'a görüntü ve ses gönderimi duraklar, konuşunca kendiliğinden sürer. Bağlantı koparsa Lotus yeniden bağlanır. "Kamerayı kapat" deyince ya da ✕ ile hemen kapanır; oyun modunda, deprem bildiriminde, bilgisayar kilitlenince ya da uyuyunca da kapanır. Görüntüler kaydedilmez; Lotus kendiliğinden asla bakmaz ve kişileri tanımaz. Varsayılan olarak kamerayı açmadan önce bir kez sorar; ⚙ Ayarlar › Görme'deki "Açıkça istediğimde sormadan bak" ile açık isteklerde sormaz (ekran için de geçerli). Birden çok kameran varsa ayarlardan seçebilirsin; varsayılan olarak sanal kameralar (OBS, Iriun, DroidCam…) değil fiziksel kamera kullanılır. Kameradan görüntü gelmezse (kapak kapalı, siyah ekran) Lotus boş kareyi göndermez, söyler. Görüntü yokken de "Lotus" demeden konuşabilirsin. Kamera açıkken yalnız açık gürültü (konuşma olmayan ses) ve yazıya dökülemeyen ses elenir.
- **Link ve SMS kontrolü:** "Lotus, bu link güvenli mi?", "Bana böyle bir SMS geldi, dolandırıcılık mı?", "Panodaki link ne?", "Panodaki linke bak" ya da "Ekrandaki mesaja bak" diyebilirsin. Lotus linki **asla açmaz**. Önce adresi kendi kurallarıyla inceler: kurum taklidi (e-Devlet, PTT, kargo firmaları, bankalar, GİB, SGK…), benzer görünen harf hilesi, "turkiye.gov.tr.xyz.com" gibi alt alan adı hilesi, IP adresli link, @ hilesi, kısaltılmış link, şifresiz bağlantı ve .apk gibi dosyalar. Sonra adresi USOM'un (Siber Güvenlik Başkanlığı) zararlı bağlantı listesiyle bilgisayarında karşılaştırır. Link listeye ya da başka bir yere gönderilmez. Liste yalnız senin bilgisayarında tutulur; günde en fazla bir kez yeni kayıtlar alınır, ayda bir baştan indirilir. Mesajın dilini (acele ettirme, ücret/ceza, şifre ya da SMS kodu isteme, kurum taklidi) Gemini değerlendirir; telefon, TC kimlik, kart, IBAN, linkler ve "Sayın …", "Merhaba …" gibi hitaplardan sonraki adlar gönderilmeden önce gizlenir (kurum adları kalır). Sonuç "Büyük olasılıkla dolandırıcılık", "Şüpheli" ya da "Belirgin bir tehlike işareti yok" olarak verilir, en fazla üç nedenle ve ne yapman gerektiğiyle birlikte. Lotus "güvenli" diye kesin hüküm vermez. Ayrıntılar ekrandaki kartta, kısa özeti sesli. Pano yalnız istediğinde ve bir kez okunur. Kontrol edilen link ya da mesaj kayıtlara, konuşma geçmişine ve sorun raporuna yazılmaz. Anahtarsız deneme modunda ve yedek beyinde (Groq) adres kuralları ve liste yine çalışır; metin analizi yapılamadığı söylenir.

## 1.1.1

### Yeni
- **Anlık duygular ve gözler:** Nilüferin ortasında artık küçük gözler var; göz kırpar, etrafa bakar. Lotus konuşmanın gidişine göre birkaç saniyeliğine sevinir, utanır, şaşırır, üzülür, heyecanlanır ya da endişelenir. Başka bir asistanla kıyaslarsan şakacı bir kıskançlık, kaba bir sözde kısa bir küslük gösterir, ama istediğin işi yine yapar. Deprem ve kötü haberlerde şaka yapmaz, ciddi kalır.
- **Her seferinde farklı:** Lotus duygulu cevaplarında hazır cümleleri tekrarlamaz; daha önce söylediklerini hatırlar ve her seferinde o ana özgü yeni bir şey söyler.

### Düzeltmeler
- **Olumsuz sözler doğru anlaşılır:** "Seni sevmiyorum" ya da "sıkıcısın" gibi sözler artık sevgi sözü sanılmaz; Lotus kısa ve şakacı bir alınganlık gösterir, sonra işine devam eder.
- **YouTube videosunu kapatma:** "Videoyu kapat" dediğinde Lotus açtığı videoyu, başlığı değişmiş olsa da tam ekranda ya da çok sekme açıkken de bulup kapatır. Senin açtığın diğer YouTube sekmelerine dokunmaz. Kapatamazsa "kapattım" demez, nedenini söyler.

## 1.1.0

### Yeni
- **Anahtarsız deneme:** Lotus'u anahtar almadan deneyebilirsin. Kurulum ekranında "Şimdilik anahtarsız dene"ye bas. Saat, hava durumu, döviz kuru, son depremler, hatırlatıcı ve alarm, not, hesap, ses ve müzik kontrolü gibi komutlar yapay zekâ olmadan çalışır. Anahtarı sonra ekleyince Lotus yeniden başlamadan tam güce geçer.
- **Yalnız Groq ile kullanım:** Gemini anahtarın yoksa yalnız bir Groq anahtarıyla da Lotus'u kullanabilirsin.
- **Yedek beyin (Groq):** Gemini'nin günlük kullanım hakkı dolunca, istersen Groq'la konuşmaya devam edebilirsin.
- **Deprem bildirimi:** Türkiye'de büyük bir deprem olunca ya da şehrinin yakınında bir deprem olunca Lotus haber verir. "Son depremler" diye de sorabilirsin.
- **Sorun bildirme:** Ayarlarda "Sorun raporu oluştur" düğmesi. Rapor masaüstüne kaydedilir; içinde konuşmaların, hafızan, şehrin, adın ve anahtarların olmaz.
- **Bilgi kartları ve canlı altyazı:** Hava, kur, hatırlatıcı, deprem gibi cevaplar ekranda kart olarak da görünür. "Lotus" dediğinde söylediklerin ekranda yazıya dökülür.
- **Video ve sekmeler:** "Şu videoyu aç" dediğinde videonun kendisi açılır. Tarayıcı sekmelerini listeleyip kapatabilirsin.

### İyileştirmeler
- **Daha hızlı cevap:** Lotus seni duyar duymaz bağlantıyı hazırlar. Cümlen bittikten sonra daha az bekler.
- **Döviz kurları Merkez Bankası'ndan:** TL kurları artık Türkiye Cumhuriyet Merkez Bankası'ndan gelir. "Alış" ya da "efektif" diyerek istediğin kuru sorabilirsin.
- **Kendiliğinden model değişimi:** Google ya da Groq bir yapay zekâ modelini kapatırsa Lotus susmaz, kendiliğinden yenisine geçer.
- **Anahtarlar daha güvende:** API anahtarların artık Windows'un şifreli Kimlik Bilgileri Yöneticisi'nde saklanır.
- **Daha az işlemci kullanımı:** Oyun oynarken bilgisayarı daha az yorar.
- **Daha doğru ses komutları:** "Sesi aç" dediğinde ses gerçekten açılır.
- **Kayıt dosyası büyümez:** Lotus'un kayıt dosyası diskte yer kaplayacak kadar büyümez.

### Gizlilik ve düzeltmeler
- Şifre, PIN, kimlik, kart ve IBAN numaraları hafızaya ve özetlere alınmaz.
- Sesli onayda karışık ya da kararsız cevaplar "hayır" sayılır.
- Hesap makinesi çok büyük ya da hatalı hesaplarda çökmez.
- Türkçe "İ/ı" harfleriyle ilgili tanıma hataları düzeltildi.
- Kompakt moda geçerken pencerenin donması düzeltildi.

## 1.0.0
- İlk sürüm: Türkçe sesli Windows asistanı.
