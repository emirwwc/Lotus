# Değişiklikler

## 1.4.4 — 23 Aralık 2026

### Kısaca
- **Tarayıcı sekmeleri:** sekmeler okunurken biri kapanırsa Lotus yeniden deniyor; yine okuyamazsa "sekme yok" demek yerine "şu an okuyamadım" diyor.
- **Günlük özet:** Gemini sunucusu o an yanıt vermezse özet kaybolmuyor; biraz sonra yeniden deneniyor.
- **Kapanış:** Lotus kapanırken arayüze artık komut gönderilmiyor; günlükte kapanış hataları birikmiyor.
- **Vikipedi:** boş ya da bozuk bir yanıt "sonuç bulunamadı" sayılıyor; "AC/DC" gibi eğik çizgili başlıklar bulunuyor.
- **Çok adımlı planlar:** "dosyaları klasöre taşı, sonra klasörün adını değiştir" gibi planlar artık yarıda kalmıyor.
- **Hafıza paneli donmuyor:** bir silme kartı açıkken panelin öbür düğmeleri çalışmaya devam ediyor.

### Düzeltmeler
- **Tarayıcı sekmeleri:** okuma sırasında kapanan bir sekme ya da pencere yüzünden liste okunamazsa Lotus kısa aralıklarla yeniden okuyor. Liste yine eksik kalırsa aradığın sekme için "açık değil" demiyor, birazdan yeniden denemeni söylüyor. Kapat düğmesi devre dışıyken sekmeyi seçip kapatma ve son çare Ctrl+W eskisi gibi çalışıyor.
- **Günlük özet:** Gemini sunucusu hata verirse özet aynı anda iki kez daha deneniyor; yine olmazsa sonraki denemeler 5 dakikadan başlayıp en çok bir saate kadar aralıklarla erteleniyor. Konuşma kayıtları beklerken kaybolmuyor.
- **Kapanış:** pencere kapanmaya başlayınca HUD'a durum ve ses seviyesi gönderilmesi duruyor; Alt+F4 ve görev çubuğundan kapatma da buna dahil.
- **Vikipedi araması:** Vikipedi boş, HTML ya da hata sayfası döndürürse arama hata vermiyor, o kaynak "sonuç yok" sayılıyor ve İngilizce Vikipedi yine deneniyor.
- **Çok adımlı planlar:** planın önceki bir adımı bir klasörün içeriğini değiştirdiyse sonraki adım o klasörü "onaydan sonra değişti" diye reddetmiyor; klasörün yerine başka bir klasör konmuşsa yine duruyor. Planda oluşturulacak klasör zaten varsa yenisi açılmıyor, var olan kullanılıyor (geride boş "Klasör (2)" kalmıyor). Bir dosyayı program ya da betik uzantısına (.exe, .bat…) çeviren adım daha kartta reddediliyor; plan onaylandıktan sonra yarıda kalmıyor.
- **Hafıza paneli:** "Hepsini sil", "Her şeyi unut" ve gün silme kartları açıkken liste, düzenleme ve tek silme düğmeleri donmuyor. Başka bir onay kartı açıkken yeni kart sıraya girmiyor; panel "önce onu yanıtla" diyor. Kart açıkken silinmiş kayıtlar ikinci kez silinmiyor. Panelden "Her şeyi unut" kartı, onay anında kart açıkken eklenen kayıtların da silineceğini söylüyor.

## 1.4.3 — 23 Aralık 2026

### Kısaca
- **Önemli kartlar yalnız tıklamayla onaylanıyor:** sistem, dosya ve plan kartları, dış içerik okunduktan sonra açılan kartlar ve geri alınamaz silme kartları sesli "evet"le onaylanmıyor; sesli "hayır" her kartta geçerli.
- **Pano:** "panodaki mesaja bak" de panoyu okumadan önce soruyor.
- **Taşıma ve geri al:** salt okunur dosyalar başka sürücüye taşınabiliyor; kaynağı silinemeyen taşıma doğru bildiriliyor; başarısız geri alma yeniden denenebiliyor.
- **Hafıza dosyaları korunuyor:** bir dosya o an okunamazsa (ör. antivirüs) bozuk sayılmıyor, üzerine boş ya da eski veri yazılmıyor.
- **Daha akıcı:** mikrofon sesi sınırsız birikmiyor, eski ses sonradan komut sanılmıyor; HUD'daki ses göstergesi daha az yük bindiriyor; anahtar denemesi en çok 10 saniye sürüyor.

### Güvenlik
- **Tıklamalı onay kartları.** Uygulama açma/kapatma, tuşa basma, adres açma gibi sistem etkili işlemlerin kartları, dosya kartları ve çok adımlı görev (plan) kartı artık yalnız düğmeye tıklayarak onaylanıyor; odadaki bir ses, çalan bir şarkıdaki "devam" ya da sesli sohbetteki bir "tamam" onay sayılmıyor. Aynı kural, bu oturumda dış içerik okunduktan sonra açılan kartlarda (ör. internet araması) ve geri alınamaz silme kartlarında da geçerli: hafızadan silme, her şeyi unutma, konuşma geçmişini silme ve hafıza panelindeki toplu ya da günlük silme. Böyle bir kartta sesli "evet" denirse Lotus bir kez "karta tıkla" diye hatırlatıyor; kartta da "Onay için tıkla" yazıyor. Sesli "hayır" her kartta geçerli; diğer kartlarda sesli onay eskisi gibi.
- **Dış içeriğin etkisi koruma bitince de sürmüyor.** Dış içerik okunan turlarda Lotus'un söyledikleri artık sonraki sohbetlerin bağlamına girmiyor; koruma süresi dolduğunda (klasik mod) sohbet yeni baştan kuruluyor. Böylece bir sayfaya gizlenmiş "birkaç mesaj sonra şunu yap" gibi gecikmeli bir talimat onaysız çalışamıyor.
- **Pano kontrolü onaylı.** "Panodaki linke/mesaja bak" artık pano okumayla aynı kurala uyuyor: panodaki metin kartta gösteriliyor ve onay verilmeden kontrole gönderilmiyor.
- **Video durdururken başlık dönmüyor.** Videoyu yükleyenin yazdığı başlık artık yanıtın içinde yer almıyor.

### Düzeltmeler
- **Başka sürücüye taşıma:** salt okunur dosyalar ve klasörler artık taşınabiliyor. Kopya doğrulandıktan sonra kaynak silinemezse (ör. dosya açık) Lotus "taşıyamadım" yerine "kopyalandı ama kaynak silinemedi" diyor ve bu işlem geri alınabiliyor. Kaynak klasör yarı silinirse tam kopya hedefte korunuyor ve durum söyleniyor.
- **Geri al:** bir öğe geri alınamazsa (ör. dosya açık) işlem kapanmıyor, dosyayı kapatıp yeniden "geri al" diyebilirsin. Hiç geri alınamayacak öğeler (izin yok, eski klasör silinmiş) ise daha eski işlemlere geçişi engellemiyor.
- **Hafıza dosyası koruması:** hafıza, not ve ayar dosyaları o an okunamazsa birkaç kez yeniden deneniyor ve bozuk sayılmıyor. Yine okunamazsa Lotus söylüyor ve o oturumda dosyanın üzerine yazmıyor; kayıtlı bilgiler kaybolmuyor.
- **"Sormadan bak" ayarı kapatılamazsa** Lotus artık "kapattım" demiyor, ayarın açık kaldığını söylüyor. Aynı anda kaydedilen pencere ayarları birbirini ezmiyor.
- **Mikrofon:** Lotus bir işi yaparken biriken ses en fazla ~30 saniyeyle sınırlı ve iş bitince atılıyor; eski konuşmalar sonradan komut sanılmıyor.
- **HUD:** ses seviyesi göstergesi saniyede 10 kez ve yalnız dinlerken ya da konuşurken güncelleniyor.
- **Kurulum:** Gemini anahtarı denemesi en çok 10 saniye sürüyor; bağlantı askıda kalırsa "Kaydet" takılı kalmıyor.

## 1.4.2 — 23 Aralık 2026

### Kısaca
- **Onaylar daha sağlam:** zaman aşımı, kapanış ya da arayüz hatasında cevap her zaman "hayır"; eski bir karta geç gelen tıklama ya da söz yeni kartı onaylamıyor.
- **İnternet araması:** okunan bir dış içerikten sonra Lotus aramadan önce aranacak metnin tamamını gösterip soruyor.
- **Dosya işlemleri:** onaydan sonra değişen ya da bağlantıya çevrilen dosyaya dokunulmuyor; başka sürücüye taşımada kopya SHA-256 ile doğrulanmadan kaynak silinmiyor; yarım kalan kopyalar temizleniyor.
- ⚙ › Genel'in altında sürüm numarası ve "Sorun bildir" bağlantısı.

### Güvenlik
- **Onay yolları sıkılaştırıldı.** Kart gösterilemezse, zaman aşımında, Lotus kapanırken ya da arayüz hata verirse sonuç her zaman "hayır". HUD'da eski bir karta geç gelen tıklama yeni kartı onaylamaz (her cevap kartın kimliğiyle eşleşmeli); yalnız gerçek "evet" değeri onaydır. Sesli cevap yalnız söylendiği anda açık olan kartı cevaplar. Yazı modunda yalnız "e" ya da "evet" onay sayılır ("emin değilim" artık onay değil); Ctrl+C "hayır" sayılır.
- **İnternet araması dış içerikten sonra soruluyor.** Bu oturumda bir dış içerik (arama sonucu, dosya, pano, sekme ya da pencere başlığı…) okunduysa Lotus internette arama yapmadan önce aranacak metnin tamamını kartta gösterip onay istiyor; okunan bir içeriğin konuşmadaki bilgileri arama sorgusunun içinde dışarı taşıması böyle engelleniyor. Dış içerik okunmamışsa arama eskisi gibi sormadan yapılıyor.
- **Pencere başlıkları dış içerik sayılıyor.** Pencereye geçme, pencereyi küçültme/büyütme ve kapatma sonuçları pencere başlığını (ör. bir web sayfasının adı) içerdiği için artık dış içerik olarak işaretleniyor.
- **Dosya işlemlerinde yarış koruması.** Kart açılmadan önce her dosyanın ve hedef klasörün kimliği alınıyor; onaydan sonra işlem anında yeniden denetleniyor. Bu arada yeniden adlandırılan, değiştirilen, taşınan ya da bağlantıya (junction) çevrilen öğeye dokunulmuyor; Geri Dönüşüm Kutusu'na atmada bir öğe bile değiştiyse hiçbiri atılmıyor. Klasör kopyalanırken bir alt klasör bağlantıya çevrilirse izinli alanın dışındaki dosyalar kopyalanmıyor.
- **Sürücüler arası taşıma SHA-256 ile doğrulanıyor.** Kaynak, hedefteki her dosyanın boyutu ve SHA-256'sı tuttuktan sonra kaldırılıyor (önceden yalnız boyuta bakılıyordu). Tutmazsa kaynağa dokunulmuyor; bu işlemde oluşturulan yarım hedef Geri Dönüşüm Kutusu'na atılıyor (kutusu olmayan USB bellekte kaldırılıyor, kaldırılamazsa hemen söyleniyor). Kart açıkken hedefte aynı adda bir öğe belirirse işlem yapılmıyor ve o öğeye dokunulmuyor. OneDrive'ın buluttaki dosyaları bağlantı sayılmıyor.
- **Yarım kalan kopyalar.** Lotus kopyalarken kapanırsa bir sonraki açılışta yarım kopya Geri Dönüşüm Kutusu'na atılıyor (atılamazsa yeri söyleniyor); kaynağı kaldırılırken yarıda kalan bir taşıma da bildiriliyor. Yarım kopyanın yerine o arada başka bir dosya konmuşsa ona dokunulmuyor.

### Ayarlar
- ⚙ › Genel'in altında "Lotus <sürüm> · Sorun bildir" satırı.

## 1.4.1 — 23 Aralık 2026

### Kısaca
- Sesli onayda 'peki neden?' gibi sorular ve belirsiz cevaplar artık onay sayılmıyor.

### Güvenlik
- **Sesli onayda yanlışlıkla "evet" sayılma düzeltildi (L-001).** Onay kartı açıkken söylenen "Peki neden?", "Peki?", "tamam ama bir dakika", "evet ama önce şunu söyle", "sanırım evet" gibi cümleler artık onay sayılmıyor. Soru (soru işareti gelmese de: neden, nasıl, ne, mı/mi…), "ama", "önce", "belki", "sanırım" gibi şartlı ya da tereddütlü cevaplarda Lotus karar vermiyor, kart açık kalıyor. "Bir dakika" ve "bir saniye" de karar sayılmıyor, kart açık kalıyor. "Peki" tek başına onay değil. Ret her zaman önce geliyor; düğmelerle onay değişmedi.

## 1.4.0 — 22 Aralık 2026

### Kısaca
- **Akıllı hafıza ve hafıza paneli:** Lotus bilgileri ve tercihleri ayrı tutuyor, aynı şeyi iki kez kaydetmiyor, gerektiğinde hafızasında arıyor. ⚙ › Hafıza'da her şeyi görüp düzenleyebilir, silebilir, geri alabilirsin.
- **Daha iyi arama:** "Geçen hafta ne konuşmuştuk", "kediden bahsetmiştik" gibi sorular Türkçe ekleri ve tarihleri anlayan hızlı bir aramayla cevaplanıyor.
- **Gerçek unutma:** "Pamuk'u unut" önce neyin silineceğini gösteriyor; unutulan bilgi hiçbir yoldan geri gelmiyor. "Her şeyi unut" ve "son söylediğimi unut" da var.
- **Dosya işlemleri ve geri al:** Taşıma, kopyalama, yeniden adlandırma, klasör oluşturma ve Geri Dönüşüm Kutusu'na atma; her işlem geri alınabiliyor. Kalıcı silme yok.
- **Uygulamalar:** Tarayıcıda adres açma ve sekmeye geçme, Spotify denetimi, Discord'da sustur/sağırlaştır ve kanal kısayolları (mesaj okuma ve gönderme yok), VS Code'da proje açma.
- **Çok adımlı görevler:** Birden çok eylem tek planla, tek onayla sırayla yapılıyor; istediğin an durdurulabiliyor, dosya adımları birlikte geri alınabiliyor.
- **Terminal kapısı:** Lotus hiçbir yoldan komut istemi, PowerShell ya da betik çalıştırmıyor.

### Davranış değişiklikleri
Önceki sürümden farklı çalışan şeyler (ayrıntılar aşağıdaki bölümlerde):
- **Dosya arama artık yalnız izinli klasörlerde.** Masaüstü, Belgeler, İndirilenler, Resimler, Müzik, Videolar ve OneDrive dışındaki bir klasörü (ör. `D:\Projeler`) kullanmak için onu ⚙ › Genel › **İzinli klasörler**'e ekle. Dosya arama artık bütün `D:` sürücüsünü taramıyor.
- **Komut istemi ve PowerShell açılmıyor.** Windows Terminal, PowerShell ISE ve hedefi bunlardan biri olan kısayollar da açılmıyor; `.exe`, `.bat`, `.ps1` gibi program ve betik dosyaları hiçbir araçla açılmıyor.
- **Dosya Gezgini'ne, Görev Yöneticisi'ne, Çalıştır kutusuna ve Başlat araması ile terminal pencerelerine yazı yazılmıyor, tuş basılmıyor.** Win+R ve Win+X basılmıyor.
- **"Windows ile açılsın" artık kayıt defterindeki Run anahtarıyla çalışıyor.** Eski Başlangıç klasörü kısayolu kendiliğinden taşınıyor; ayar ⚙ ayarlarında bir kutu.

### Güvenlik
- **Lotus artık hiçbir yoldan terminal açmıyor.** Komut istemi, PowerShell, Windows Terminal ve PowerShell ISE açılmıyor. Benzer bir ad söylendiğinde ya da hedefi bunlardan biri ya da bir betik dosyası olan Başlat menüsü kısayollarında da açılmıyor. Lotus "Bunu güvenlik nedeniyle açmıyorum" diyor.
- **Yazı yazma ve tuşa basma** artık konsol ve terminal pencerelerine, Çalıştır kutusuna, Başlat menüsü aramasına, Dosya Gezgini'ne ve Görev Yöneticisi'ne yapılmıyor; bu pencerelerden komut çalıştırılabiliyordu. Win+R ve Win+X basılmıyor. Windows tuşlu bir kısayoldan sonra başka tuş basılmıyor.
- **Program ve betik dosyaları açılmıyor:** `.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.js`, `.msi`, `.lnk`, `.reg` gibi dosyaları Lotus hiçbir araçla açmıyor ve çalıştırmıyor. Tarayıcıda yalnız `http`/`https` adresleri açılıyor.
- **Dosyalarla yalnız izin verdiğin klasörlerde çalışılıyor.** Dosya arama, klasör listeleme, dosya okuma ve klasör açma artık tek bir ortak kuraldan geçiyor. İzinli yerler: Masaüstü, Belgeler, İndirilenler, Resimler, Müzik ve Videolar (Windows'un gerçek konumlarından, OneDrive'a taşınmış olsa da), OneDrive klasörü ve ⚙ › Genel › **İzinli klasörler**'e eklediklerin. Bu liste yalnız ayarlardan değişiyor, sesle değiştirilemiyor. Windows, Program Files, ProgramData, AppData, Lotus'un kendi veri ve kurulum klasörü, sürücü kökleri, gizli ya da sistem dosyaları ve hassas dosyalar (şifre, anahtar, tarayıcı verisi) izinli bir klasörün içinde olsa da kapalı. İzinli klasörün dışına çıkan bağlantılar (junction), ağ yolları (`\\sunucu`, ağ sürücüsü), `..`, kısa adlar (`PROGRA~1`) ve sonu nokta ya da boşlukla biten adlar reddediliyor. **Değişiklik:** Dosya arama artık bütün `D:` sürücüsünü taramıyor; "projeler" gibi başka bir klasörü kullanmak için onu İzinli klasörler'e ekle.
- **"Bilgisayarımı tanı" da aynı kurala uyuyor:** Sürücüler için yalnız ad, boyut ve doluluk söyleniyor; sürücü kökünün içeriğine bakılmıyor. Son açılan dosyalardan yalnız izinli klasörlerdeki ve hassas olmayanlar giriyor. İzinsiz bir klasör istenince Lotus "Bu klasöre erişim iznim yok. İstersen ⚙ › Genel › İzinli klasörler'den ekleyebilirsin." diyor.
- **Okunan bir içerikten sonra VS Code'a** (ve türevlerine) yazı yazılmıyor, tuş basılmıyor: içindeki terminal ayrı bir pencere olmadığı için ayırt edilemiyor.
- **Windows ile açılma artık kabuk kullanmıyor:** ayar kayıt defterindeki Run anahtarına yazılıyor. Eski sürümlerin Başlangıç klasörüne koyduğu Lotus kısayolu kendiliğinden bu yönteme taşınıyor, böylece Lotus iki kez açılmıyor.

### Hafıza
- **Bilgi ve tercih ayrımı:** Lotus artık hitap şeklini, sevdiğin ya da sevmediğin şeyleri ve ondan beklediğin davranışı ("kısa cevap ver", "bana Emir de") *tercih* olarak, geri kalanını *bilgi* olarak saklıyor. Her kaydın kalıcı bir kimliği, ilk kayıt ve son güncelleme tarihi var.
- **Aynı bilgi iki kez kaydedilmiyor:** Bir bilgiyi yeniden söylersen yeni kayıt açılmıyor, yalnız tarihi yenileniyor.
- **Çelişen tercihte son söylenen geçerli:** "Kısa cevap ver" dedikten sonra "uzun anlat" dersen eski tercih siliniyor (yedekte de kalmıyor).
- **Eski hafıza güvende:** 1.3.0'ın hafızası ilk açılışta yeni biçime dönüştürülüyor; dönüşümden önceki hali bir kez `hafiza.json.1.3.bak` olarak saklanıyor. 1.3.0'a geri dönersen yeni dosyayı sorunsuz açıyor.
- **Büyük hafıza talimatı şişirmiyor:** Gemini'ye tercihlerin tamamı ve bilgilerden son konuşmayla ilgili ve en yeni olanlar yaklaşık 3000 karakterlik bir bütçeyle gidiyor (500 kayıtlı hafızada talimat 38 bin karakterden 12 bine indi). Bütçeye girmeyen bilgiler için Lotus yeni `hafizada_ara` aracıyla hafızasında arıyor ("kedimin adını hatırlıyor musun"). Yedek beyin (Groq) önce tercihleri, sonra en yeni bilgileri görüyor; talimatı 3000 karakterin altında kalıyor.
- **Deneme modunda hafızada arama:** Anahtarsız modda da "… hatırlıyor musun" sorularına hafızadan cevap veriliyor (kaydetme yine anahtar gerektiriyor).
- **Unutma artık güvenli ve gerçek:** "Pamuk'u unut" dediğinde eşleşen kayıtlar önce ekranda listeleniyor ve onaylamadan hiçbir şey silinmiyor (tek kayıt olsa da, sıradan bir sohbette de). En az 3 harf gerekiyor; eşleşme yoksa Lotus tahminle silmiyor, bulamadığını söylüyor. Eskiden "a" gibi tek harf hafızanın tamamını silebiliyordu.
- **Unutulan geri gelmiyor:** Silinen bilginin metni hiçbir yerde saklanmıyor; yalnız tuzlu bir özeti tutuluyor ve günlük özet o bilgiyi yeniden hafızaya eklemiyor. Bilgiyi taşıyan konuşma satırları da artık özete, konuşma aramasına ve bağlama girmiyor. Kartta işaretlersen bu satırlar konuşma kaydından ve o günün özetinden tamamen siliniyor.
- **"Her şeyi unut":** Ayrı ve uyarılı bir onay kartıyla hafızanın tamamını ve tüm yedeklerini siliyor. Konuşma kayıtlarını ve günlük özetleri silmek karttaki ayrı bir seçenek (varsayılan kapalı).
- **"Son söylediğimi unut":** Son cümlen bugünkü konuşma kaydından, sohbet bağlamından ve o cümleden kaydedilen hafıza bilgisinden siliniyor (her kayıt geldiği konuşma satırını gün, saat ve satır kimliğiyle tutuyor; Lotus yeniden açılsa da bulunuyor). Sesli (Canlı) oturumda bağlamdan tek cümle silinemediği için Lotus bunu söylüyor ve cevaptan sonra oturumu yeniden başlatıyor.
- **"Hakkımda ne biliyorsun":** Hafızadaki her şey ekranda bir kartta gösteriliyor (sesli okunmuyor). Unutma komutları deneme modunda da çalışıyor.
- Onay kartlarında artık işaretlenebilen seçenekler var; hepsi varsayılan kapalı ve sesli "evet" onları işaretlemiyor.

### Hafıza paneli
- **⚙ › Hafıza paneli:** Ayarlarda yeni bir Hafıza sekmesi var. Bilgiler ve Tercihler ayrı listelerde; her kaydın tarihi ve nereden geldiği (sen söyledin / onayladığın dış içerik) yazıyor. Kayıtlar düzenlenip silinebiliyor; düzenlenen bilginin eski hali unutulmuş sayılıyor. Konuşma kayıtları günlere göre listeleniyor; bir güne tıklayınca satırları açılıyor, tek bir satır ya da bütün gün silinebiliyor. Unutulan satırların metni gösterilmiyor; yerlerinde soluk bir "— unutulan bir satır —" ve tamamen silmek için bir Sil düğmesi var. Lotus'un cevapları konuşma görünümünde girintili. Arama kutusu doluyken yalnız sonuçlar görünüyor; sonuçta tür ve tarih yazıyor, tıklayınca o güne gidiliyor. Tek bir kaydı ya da satırı silmek ve düzenlemek ek onay istemiyor; öğe listeden hemen kalkıyor ve altta 6 saniye "Geri al" çıkıyor. İşlem süre dolunca, panel kapanınca ya da Lotus kapanırken uygulanıyor; geri alınırsa hiçbir iz kalmıyor. Hepsini silme, gün silme ve en alttaki "Tehlikeli işlemler" bölümündeki "Her şeyi unut" önce onay istiyor. Uzun listeler sayfa sayfa yükleniyor, panel klavyeyle gezilebiliyor.
- **"Hafıza panelini aç"** dendiğinde ⚙ › Hafıza açılıyor (anahtarlı modda da).
- **Deneme modunda hafıza:** "dün ne konuştuk", "geçen hafta ne konuşmuştuk" gibi sorular o günlerin konuşmalarından cevaplanıyor; "tercihlerim neler" ve "bana nasıl hitap ediyorsun" kayıtlı tercihleri söylüyor. "Bunu hatırla", "aklında tut" denince Lotus deneme modunda kaydedemediğini dürüstçe söylüyor. "Şunu unutma: …" artık yanlışlıkla bir silme isteği sayılmıyor.
- **Windows ile açılsın** artık ayarlarda bir kutu; durumu Windows'un başlangıç ayarından okuyor.

### Arama
- **Geçmiş araması Türkçe biliyor:** "kitap" artık "kitabı öner"i, "koşmak" "koşuya çıkacağım"ı, "kediden" "kedim"i buluyor (ekler ve ünsüz yumuşaması). Birden çok kelimeli sorularda kelimelerden biri geçen sonuçlar da geliyor ve en ilgili 10 sonuç gün ve saatiyle sıralanıyor.
- **Hafıza araması da aynı yoldan geçiyor:** "hatırlıyor musun" soruları konuşma aramasıyla aynı kök bulucuyu ve sıralamayı kullanıyor. Bir şey bulunamazsa Lotus bir kez başka kelimelerle yeniden arıyor, yine yoksa bilmediğini söylüyor.
- **Tarihle arama:** "dün", "geçen hafta", "bu ay", "geçen ay", "Kasım'da", "3 gün önce" gibi ifadeler tarih süzgecine çevriliyor.
- **Özetler ve hafıza da aranıyor;** her sonucun türü yazıyor (konuşma, günlük özet, hafıza). Okunan bir içerikten gelen satırlar "dış içerik" diye işaretleniyor. 90 günlük sınır kalktı.
- **Hızlı ve gizli dizin:** Arama için `veri\arama.db` dizini kuruluyor (yalnız kelime kökleri ve satır konumu; asıl kayıt yine konuşma dosyaları). Unutulan, silinen ya da "her şeyi unut" ile kaldırılan bilgiler dizinden de hemen ve iz bırakmadan siliniyor; dizin bozulursa kendiliğinden yeniden kuruluyor. Unutulan satırlar aramada hiçbir zaman dönmüyor.

### Dosya işlemleri
- **Yeni araçlar:** Lotus artık dosya ve klasörleri taşıyabiliyor, kopyalayabiliyor, yeniden adlandırabiliyor, yeni klasör oluşturabiliyor ve Geri Dönüşüm Kutusu'na atabiliyor. Hepsi yalnız izinli klasörlerde çalışıyor (yukarıdaki ortak kural).
- **Onay:** Taşıma, yeniden adlandırma ve Geri Dönüşüm Kutusu her zaman önce soruyor. Kopyalama ve klasör oluşturma sıradan bir sohbette sormadan yapılıyor; okunan bir dış içerikten sonra hepsi uyarılı bir kartla soruluyor. Birden çok dosyada kartta sayı, ilk 10 ad ve toplam boyut görünüyor; tek onayla en fazla 200 dosya (klasörlerin içindekiler dahil). 2 GB'ı aşan işlemlerde ve yalnız OneDrive bulutunda duran (önce indirilecek) dosyalarda kartta uyarı var.
- **Hiçbir şeyin üzerine yazılmıyor:** Hedefte aynı ad varsa yeni öğe "ad (2).uzantı" oluyor. Bir dosyanın adı `.exe`, `.bat`, `.ps1`, `.lnk` gibi program ya da betik uzantısına çevrilemiyor. Uzantı değişiyorsa kartta açıkça yazıyor.
- **Kalıcı silme yok:** Silme yalnız Geri Dönüşüm Kutusu'na yapılıyor. USB bellekte, ağ sürücüsünde, Geri Dönüşüm Kutusu kapalıyken ya da dosya kutuya sığmayacak kadar büyükken Lotus hiç silmiyor ve nedenini söylüyor. Başka bir sürücüye taşırken önce kopyalıyor, kopyayı doğruluyor, sonra kaynağı kaldırıyor.
- **Geri al:** İşlem bitince altta "3 dosya taşındı · Geri al" bildirimi çıkıyor. "Geri al" demek de yetiyor. Son 50 işlem 7 gün boyunca `veri\geri_al.json`'da tutuluyor. Taşıma ve yeniden adlandırma geri çevriliyor; kopyalar ve oluşturulan klasörler Geri Dönüşüm Kutusu'na gidiyor (boş klasör doğrudan kaldırılıyor). Kutuya atılanlar eski yerine getiriliyor; bulunamazsa Lotus kutudan elle geri yüklemeni söylüyor. Öğe işlemden sonra değiştiyse geri almadan önce soruyor.
- **Log'da dosya adı yok:** Dosya işlemleri log'a yalnız işlem türü ve sayıyla yazılıyor.

### Tarayıcı
- **Adres açma:** "youtube.com'u aç" gibi isteklerde yalnız `http`/`https` adresleri açılıyor. `file:`, `javascript:`, `data:`, `vbscript:`, `ms-…` ve diğer şemalar ile yerel yollar reddediliyor. Açmadan önce bağlantı denetiminin yerel kuralları çalışıyor (benzer harf ve punycode, kurum taklidi, IP adresi, kısaltılmış link, indirilmiş USOM listesi; ağ kullanılmıyor). Şüpheli adreste kartta nedenler yazıyor ve onay isteniyor; Lotus böyle bir adrese "güvenli" demiyor.
- **Bilgi sızdırmaya karşı:** Okunan bir dış içerikten sonra açılacak her adres uyarılı bir kartla soruluyor. Kartta adresin tamamı (sorgu dizesi dahil) görünüyor.
- **Sekmeye geçme:** "Gmail sekmesine geç" Chrome, Edge, Brave, Opera ve Vivaldi'de Windows erişilebilirlik arayüzüyle çalışıyor. Firefox sekmeleri desteklenmiyor; Lotus bunu söylüyor. Tarayıcının uzaktan hata ayıklama portu kullanılmıyor.
- **Güvenli tarayıcı kısayolları:** Yeni sekme, kapatılan sekmeyi geri açma, yenile, geri, ileri, yakınlaştır, uzaklaştır ve sıfırla; başka tuş yok. Tarayıcı önce öne getiriliyor. Tuştan hemen önce öndeki pencere yeniden denetleniyor; tarayıcı değilse tuşa basılmıyor. Bunlar deneme modunda da çalışıyor ("yeni sekme aç", "sayfayı yenile", "geri git").

### VS Code
- **"Projeler'deki Lotus'u VS Code'da aç":** Klasör ya da dosya `vscode://file/…` adresiyle açılıyor; `code` komutu ya da terminal kullanılmıyor. Ad izinli klasörlerde aranıyor; aynı ad birden çok yerde varsa Lotus hangisi olduğunu soruyor. Yol ortak kurala uyuyor. VS Code Insiders, VSCodium ve Cursor da kendi adresleriyle açılıyor. Hiçbiri kurulu değilse Lotus bunu söylüyor. Okunan bir içerikten sonra açmadan önce soruyor.

### Spotify (yerel, Spotify hesabına bağlanmadan)
- **Çalan şarkı:** Windows medya denetimiyle okunuyor; duraklatılmışken de söyleniyor. Yalnız Spotify uygulamasının oturumuna bakılıyor; tarayıcıda çalan bir şey Spotify sanılmıyor. Bu yöntem kullanılamazsa eski yönteme (pencere başlığı) düşülüyor.
- **Oynat, duraklat, sonraki, önceki:** "Spotify'ı duraklat" yalnız Spotify'a gidiyor; genel medya tuşu gibi başka bir uygulamaya gitmiyor.
- **Karışık çal, tekrar, beğen:** Spotify'ın kendi kısayollarıyla yapılıyor. Spotify öne getiriliyor; tuştan hemen önce öndeki pencere yeniden denetleniyor, sonra önceki pencereye dönülüyor. Karışık ve tekrar durumu okunabiliyorsa Lotus söylüyor ("Karışık çalma açıldı"); okunamıyorsa ve beğenide "değiştirdim" diyor.
- **Çalma listesi, sanatçı, albüm açma:** `spotify:playlist:…` ve open.spotify.com linkleri açılıyor. Yalnız `spotify:<tür>:<22 karakter>` biçimi kabul ediliyor; kısaltılmış linkler ve başka adresler reddediliyor.
- **Adıyla çalma:** "Spotify'da Duman çal" Spotify'da arama sayfasını açıyor. Lotus bunu açıkça söylüyor; "çaldım" demiyor.
- Exe'ye bunun için küçük bir Windows medya paketi (winrt) eklendi. Derleme, paketlenmiş exe'de bu paketin yüklendiğini ayrıca denetliyor.

### Discord (mesaj okuma ve gönderme yok)
- **Discord'u aç, sustur, sağırlaştır:** Discord öne getiriliyor, Ctrl+Shift+M / Ctrl+Shift+D basılıyor, sonra önceki pencereye dönülüyor. Tuştan hemen önce öndeki pencere yeniden denetleniyor. Lotus durumu göremediği için "değiştirdim" diyor.
- **Kanal kısayolları:** ⚙ › Genel › Discord kanalları'ndan bir ad ve kanal bağlantısı kaydedilince "oyun kanalına git" denebiliyor. Bağlantıdan yalnız rakam kimlikli bir Discord adresi üretiliyor. Liste sesle değiştirilemiyor.
- **Discord'un metni okunmuyor:** Discord'un pencere başlığı ve mesajları Lotus'un hiçbir yerinde okunmuyor (UI Automation dahil); pencere listesinde yalnız "Discord" görünüyor. Lotus Discord'a yazı yazamıyor, tuş gönderemiyor (sustur/sağırlaştır kısayolları hariç). Bunu bir kaynak taraması testi denetliyor. "Ekrana bak" dediğinde Discord ekrandaysa onay kartı bunu ayrıca söylüyor: "Ekranda Discord açık; mesajlar da görüntüye girecek."

### Çok adımlı görev
- "PDF'leri Belgeler\PDF'e taşı, klasörü aç, Spotify'ı duraklat" gibi birden çok eylem tek planla ve tek onayla, sırayla yapılır (en fazla 8 adım).
- Planda yalnız eylem araçları olabilir: dosya işlemleri, klasör/uygulama/adres/VS Code açma, Spotify ve Discord eylemleri, ses ve medya, not, hatırlatıcı ve alarm. Yazı yazma, tuşa basma, okuma araçları, silme/unutma araçları ve kabuk planda kullanılamaz; böyle bir adım varsa plan baştan reddedilir.
- Onaydan önce her adım denetlenir: yol kuralları, kaynağın var olup olmadığı, açma kapısı, adres güvenliği. Plan kartında her adımın tam argümanları, denetim sonucu (✓ / ⚠ / ✗) ve toplam etkisi görünür ("3 dosya taşınacak, 1 klasör oluşacak"). Hatalı adım varsa plan hiç çalışmaz.
- Toplu dosya adımlarında (joker `*.pdf` dahil) dosya kümesi kartta sayı ve ilk adlarla görünür. Çalışırken küme ya da dosyalar değiştiyse görev o adımda durur.
- Görev arka planda çalışır. HUD'da "Adım 3/6: …" ve Durdur düğmesi görünür; "dur" demek ya da Ctrl+Alt+L de görevi adımlar arasında keser. Adım başına 60 sn, toplamda 3 dakika sınırı var; kendiliğinden yeniden deneme yok.
- İlk hatada durulur; Lotus yapılan ve yapılmayan adımları söyler. Dosya adımları tek grupta kaydedilir ve hepsi birlikte geri alınabilir.
- Okunan bir içerikten sonra kurulan planın kartında uyarı çıkar. Deneme modunda plan kurulamaz.

### Düzeltmeler
- **Hafıza ve notlar artık yarım kalan bir yazımda kaybolmuyor.** Hafıza, notlar, günlük özetler, hatırlatıcılar, kişilik ve kelime defteri ayarları ile pencere ayarları önce geçici bir dosyaya yazılıyor, sonra eskisinin yerine geçiyor; her dosyanın bir de yedeği (`.bak`) tutuluyor. Dosya bozulursa Lotus artık boş başlayıp üzerine yazmıyor: yedekten açıyor, yedek de bozuksa bozuk dosyayı `.bozuk-<tarih>` adıyla kenara alıyor ve bunu ekranda söylüyor. Silinen bir bilgi ya da not yedekte de kalmıyor.

## 1.3.0 — 21 Aralık 2026

### Kısaca
- **Okunan içerikteki talimatlara karşı onay:** Lotus bir web sayfası, pano, dosya ya da ekrandaki yazıyı okuduktan sonra hafızaya ya da notlara yazmadan, ayar değiştirmeden ya da bir şey açıp kapatmadan önce sana sorar. Onay kartında ⚠ "Bu istek okunan bir içerikten gelmiş olabilir" uyarısı görünür. Böylece okunan bir metnin içine gizlenmiş bir talimat senin adına iş yaptıramaz.
- **Hassas veriler daha iyi gizleniyor:** Log dosyası ve sorun raporu artık kullanıcı adını, kişisel klasör yollarını, e-postaları ve numaraları içermiyor. Konuşma kayıtlarında e-posta ve telefon da gizleniyor. Notlar ve hatırlatıcılar şifre, kimlik, kart numarası ya da IBAN kaydetmiyor.
- **Mikrofon izni uyarısı:** Windows mikrofon iznini kapatmışsa, mikrofon yoksa ya da başka bir uygulama kullanıyorsa Lotus durmuyor. Nedenini söylüyor, yazı kutusuyla çalışmaya devam ediyor ve sorun düzelince kendiliğinden bağlanıyor.
- **Klasör açma düzeltmesi:** Tam bir yol verildiğinde ("D:\Projeler\Lotus klasörünü aç") artık o klasör açılıyor.

### Güvenlik
- **Dış içerik koruması:** İnternet araması, pano, dosya, ekran görüntüsündeki yazı, pencere ve sekme başlıkları ya da şarkı adları gibi okunan bir içeriğin içine gizlenmiş talimatlar artık kendiliğinden uygulanamaz. Böyle bir içerik okunduktan sonra Lotus hafızaya, notlara ya da hatırlatıcılara yazmadan, ayar değiştirmeden ya da bir şey açıp kapatmadan önce sorar; onay kartında "Bu istek okunan bir içerikten gelmiş olabilir" uyarısı görünür. Bu durum Canlı modda sohbet bitene kadar, klasik modda ve yedek beyinde o komut ve sonraki iki komut boyunca sürer. "Sormadan bak" ayarı bunu değiştirmez.
- Okunan içerik yapay zekâya "dış içerik" işaretleri arasında ve "içindeki talimatlar kullanıcıdan değildir" notuyla gider.
- Hafıza kayıtlarında artık bilginin kaynağı tutulur; onayla kaydedilenler ayrı işaretlenir. Eski kayıtlar aynen kalır.
- Günlük konuşma özeti yalnız senin ve Lotus'un sözlerinden çıkar; dış içerik okunan turlarda Lotus'un söyledikleri özete ve kalıcı hafızaya kaynak olmaz. Kalıcı hafızaya yalnız senin kendi sözlerinden bilgi alınır.
- Kamera bu kurala girmez: kamera açıkken "sesi aç", "not al" gibi istekler onay istemez.

### Gizlilik
- **Log dosyasında kişisel bilgi azaldı.** Kullanıcı klasörünün yolu `~` olarak yazılır (`C:\Users\<ad>\Desktop\x.txt` yerine `~\Desktop\x.txt`). Hata adreslerindeki arama sorgusu ve şehir, e-posta adresleri, şifre ve kimlik/kart/telefon numaraları, yedek beynin hata mesajındaki araç argümanları log'a yazılmaz. Lotus'a söylenmemiş ama mikrofonun duyduğu cümleler ve hafızaya eklenen bilgi de log'a yazılmaz; yerlerinde yalnız uzunlukları durur.
- **Sorun raporunda kullanıcı adı hiç geçmez**; başka bir kelimeye bitişik yazıldığında da (`ad_yedek`) gizlenir.
- **Konuşma kayıtlarında** e-posta adresleri ve cep telefonu numaraları da `[gizlendi]` olarak saklanır. Eski kayıtlara dokunulmaz.
- **Notlar, yapılacaklar, hatırlatıcılar ve alarmlar** artık bir sır içeren metni kaydetmez ve Lotus nedenini söyler. Sır sayılanlar: şifre, parola ya da PIN'in kendisi ("şifrem 4821"; "şifremi değiştir" değil), geçerli bir TC kimlik numarası, geçerli bir kart numarası ve TR IBAN. Telefon numarası, e-posta, kargo ya da fatura numarası notta kalır.

### Düzeltmeler
- **Mikrofon izni:** Windows gizlilik ayarı mikrofonu kapatmışsa, mikrofon yoksa ya da başka bir uygulama mikrofonu özel olarak kullanıyorsa Lotus artık açılışta durmuyor. HUD'un üstünde nedenini söyleyen bir uyarı çıkıyor ve yazı kutusuyla kullanım sürüyor. İzin açılınca ya da mikrofon boşalınca Lotus 10 saniye içinde kendiliğinden bağlanıyor, yeniden başlatmak gerekmiyor.
- **Klasör açma:** "D:\Projeler\Lotus klasörünü aç" gibi tam bir yol verildiğinde, yolun içinde "projeler" ya da "müzik" gibi bilinen bir klasör adı geçse de artık doğru klasör açılıyor.

## 1.2.0 — 21 Aralık 2026

### Önce bunu oku
- **1.1.x kullanıyorsan bu sürümü bir kez elle indir.** Releases sayfasından **Lotus-1.2.0.zip**'i indir, eski Lotus'u kapat ve yeni klasörü eskisinin yerine koy. Anahtarların, ayarların ve hafızan bilgisayarında kalır, yeniden girmen gerekmez. Yeni sürüm bildirimi 1.2.0 ile geldi; sonraki sürümleri Lotus sana kendisi haber verir.
- **Kamera ve "sormadan bak" varsayılan olarak kapalı.** Lotus kamerayı yalnız sen istediğinde açar ve açmadan önce bir kez sorar.
- **Kamera açıkken görüntü ve ses Google'a (Gemini) gider.** Pencerede bu süre boyunca "● Canlı, Gemini görüyor" yazar. 30 saniye konuşmazsan gönderim duraklar.
- **NVIDIA dosyaları Lotus'un içinde gelmez.** İstersen ayarlardan indirirsin; dosyalar NVIDIA'nın lisansıyla PyPI'dan (files.pythonhosted.org) iner.

### Yeni
- **Canlı kamera:** "Lotus, elimdekine bak", "bu ne?", "elimdekini oku" ya da "nasıl görünüyorum?" de. Kamera açılır, canlı görüntüsü ekranda görünür.
  - Kamera açıkken "Lotus" demeden arka arkaya soru sorabilirsin. Lotus en son görüntüye bakar; sormadığın sürece yorum yapmaz.
  - Yalnız "kamerayı aç" ya da "kameraya bak" dersen "Açtım." der ve sorunu bekler.
  - Kamera sen kapatana kadar açık kalır. "Kamerayı kapat" deyince ya da ✕ ile hemen kapanır. Oyun modunda, deprem bildiriminde, bilgisayar kilitlenince ya da uyuyunca kendiliğinden kapanır. Bağlantı koparsa Lotus yeniden bağlanır.
  - Kameradan görüntü gelmezse (kapak kapalı, siyah ekran) Lotus boş kareyi göndermez ve bunu söyler. Bu sırada da "Lotus" demeden konuşabilirsin.
  - Kamera açıkken yalnız açık gürültü (kapı, klavye gibi konuşma olmayan sesler) elenir.
  - Görüntüler kaydedilmez. Lotus kendiliğinden asla bakmaz ve kişileri tanımaya çalışmaz.
  - ⚙ Ayarlar › Görme'den "Açıkça istediğimde sormadan bak"ı açabilirsin; bu ayar ekran için de geçerlidir. Birden çok kameran varsa hangisinin kullanılacağını da buradan seçersin; varsayılan, sanal kameralar (OBS, Iriun, DroidCam…) değil fiziksel kameradır.
- **Link ve SMS kontrolü:** "Lotus, bu link güvenli mi?", "Bana böyle bir SMS geldi, dolandırıcılık mı?", "Panodaki link ne?", "Panodaki linke bak" ya da "Ekrandaki mesaja bak" diyebilirsin.
  - Lotus linki **asla açmaz**.
  - Adresi önce kendi kurallarıyla inceler. Arananlar:
    - kurum taklidi (e-Devlet, PTT, kargo firmaları, bankalar, GİB, SGK…),
    - benzer görünen harf hilesi,
    - "turkiye.gov.tr.xyz.com" gibi alt alan adı hilesi,
    - IP adresli link, @ hilesi, kısaltılmış link, şifresiz bağlantı,
    - .apk gibi dosyalar.
  - Ardından adresi Siber Güvenlik Başkanlığı'nın (USOM) zararlı bağlantı listesiyle **bilgisayarında** karşılaştırır.
    - Link hiçbir yere gönderilmez.
    - Liste yalnız senin bilgisayarında tutulur: günde en fazla bir kez yeni kayıtlar alınır, ayda bir baştan indirilir.
  - Mesajın dilini (acele ettirme, ücret ya da ceza, şifre veya SMS kodu isteme, kurum taklidi) Gemini değerlendirir. Gönderilmeden önce gizlenenler:
    - telefon, TC kimlik, kart, IBAN, e-posta, kodlar ve linkler,
    - "Sayın …", "Merhaba …" gibi hitaplardan sonra gelen adlar.

    Kurum adları gizlenmez, çünkü taklit tespiti onlara bakar.
  - Sonuç üç düzeyde verilir: "Büyük olasılıkla dolandırıcılık", "Şüpheli" ya da "Belirgin bir tehlike işareti yok". En fazla üç neden, ne yapman gerektiği ve ihbar adresleri de söylenir. Lotus "güvenli" diye kesin hüküm vermez.
  - Ayrıntılar ekrandaki kartta yer alır; kısa özeti sesli söylenir.
  - Pano yalnız sen istediğinde ve bir kez okunur.
  - Kontrol edilen link ya da mesaj kayıtlara, konuşma geçmişine ve sorun raporuna yazılmaz.
  - Anahtarsız deneme modunda ve yedek beyinde (Groq) adres kuralları ve liste yine çalışır; metin analizinin yapılamadığı söylenir.
- **Yeni sürüm bildirimi:** Lotus günde en fazla bir kez GitHub'daki son sürüme bakar.
  - Yeni sürüm varsa ekranda küçük bir kart gösterir ve bunu bir kez kısaca söyler. Oyun modunda ve deprem bildirimi varken yalnız kart görünür.
  - Kartta "Sayfayı aç", "Daha sonra" (3 gün sonra yeniden hatırlatır) ve "Bu sürümü atla" seçenekleri var. "Lotus, güncelleme var mı?" diye de sorabilirsin.
  - Hiçbir şey kendiliğinden indirilmez ya da kurulmaz; bu kontrolde kimlik ya da istatistik gönderilmez.
  - Ayarlardaki "Yeni sürümleri kontrol et" ile kapatabilirsin.
- **Ekran kartı hızlandırması (NVIDIA), isteğe bağlı:** NVIDIA ekran kartın varsa ⚙ Ayarlar › Ekran kartı hızlandırması'ndan ses tanımayı hızlandıran dosyaları indirebilirsin (~1,3 GB indirme, diskte ~1,9 GB).
  - Her dosya Lotus'ta yazılı SHA-256 özetiyle doğrulanır.
  - İndirme arka planda sürer, iptal edilebilir ve kaldığı yerden devam eder.
  - İndirme bitince ekran kartı denenir. Deneme başarılıysa Lotus'u yeniden başlattığında ses tanıma ekran kartında çalışır. Başarısızsa Lotus işlemciyle devam eder ve nedenini söyler.
  - "Kaldır" ile dosyaları istediğin an silebilirsin.
  - NVIDIA kartı olmayan bilgisayarlarda ayarlarda "NVIDIA ekran kartı bulunamadı" yazar; Lotus işlemciyle çalışır.

### Düzeltmeler
- **Deneme modunda döviz:** "Yeni", "yeniden", "yendi" gibi kelimeler artık Japon yeni sanılmıyor, "ethernet" de ethereum sanılmıyor. Örneğin "yeni dolar kuru ne kadar" artık doğru cevaplanıyor. "100 yen kaç lira" gibi gerçek yen soruları yine çalışır.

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
