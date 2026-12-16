# Değişiklikler

## Yayımlanmamış

### Yeni
- **Yeni sürüm bildirimi:** Lotus günde en fazla bir kez GitHub'daki son sürüme bakar. Yeni bir sürüm çıktıysa ekranda küçük bir kart gösterir ve bir kez kısaca söyler (oyun modunda ve deprem bildirimi varken yalnız kart). Kartta "Sayfayı aç", "Daha sonra" (3 gün sonra yeniden) ve "Bu sürümü atla" var. "Lotus, güncelleme var mı?" diye de sorabilirsin. Hiçbir şey kendiliğinden indirilmez ya da kurulmaz; istekte kimlik ya da istatistik gönderilmez. Ayarlardaki "Yeni sürümleri kontrol et" ile kapatabilirsin.
- **Ekran kartı hızlandırması (NVIDIA):** NVIDIA ekran kartın varsa ⚙ Ayarlar'dan ses tanımayı hızlandıran NVIDIA dosyalarını (~1,3 GB indirme, diskte ~1,9 GB) indirebilirsin. NVIDIA dosyaları NVIDIA lisansıyla PyPI'dan indirilir; her dosya Lotus'ta yazılı SHA-256 özetiyle doğrulanır. İndirme arka planda sürer, iptal edilebilir ve kaldığı yerden devam eder. Ardından ekran kartı denenir; çalışırsa Lotus'u yeniden başlatınca ses tanıma ekran kartında çalışır, çalışmazsa Lotus işlemciyle devam eder ve nedenini söyler. "Kaldır" ile istediğin an silebilirsin.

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
