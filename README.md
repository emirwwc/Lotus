<div align="center">

# 🪷 Lotus

**Türkçe konuşan, sesli bir Windows asistanı.**
Adını söyle, konuş, gerisini o halletsin.

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)
![Gemini](https://img.shields.io/badge/beyin-Gemini%20Live-8E75B2?logo=googlegemini&logoColor=white)
![Dil](https://img.shields.io/badge/dil-T%C3%BCrk%C3%A7e-E30A17)
[![Testler](https://github.com/emirwwc/Lotus/actions/workflows/test.yml/badge.svg)](https://github.com/emirwwc/Lotus/actions/workflows/test.yml)
[![Sürüm](https://img.shields.io/badge/s%C3%BCr%C3%BCm-1.2.0-5eead4)](https://github.com/emirwwc/Lotus/releases)
![Lisans](https://img.shields.io/badge/lisans-t%C3%BCm%20haklar%C4%B1%20sakl%C4%B1-lightgrey)

<img src="docs/hud.png" alt="Lotus HUD" width="340">

*Lotus'un masaüstü penceresi (HUD): canlı sistem göstergeleri, ruh haline göre ifade değiştiren nilüfer ve yazı kutusu.*

</div>

---

## İçindekiler
- [Lotus nedir?](#lotus-nedir)
- [Neler yeni?](#neler-yeni)
- [Neler yapabilir?](#neler-yapabilir)
- [Kurulum](#kurulum)
- [Kullanım](#kullanım)
- [Nasıl çalışır?](#nasıl-çalışır)
- [Gizlilik ve güvenlik](#gizlilik-ve-güvenlik)
- [Ayarlar](#ayarlar)
- [Geliştiriciler için](#geliştiriciler-için)
- [Sık sorulan sorular](#sık-sorulan-sorular)
- [Lisans](#lisans)

## Lotus nedir?
Lotus, bilgisayarında arka planda bekleyen ve **"Lotus"** diye seslendiğinde uyanan bir sesli asistan. Türkçe konuşur, sohbet eder, şaka yapar, bilgisayarını yönetir, internetten güncel bilgi bulur ve konuştuklarınızı hatırlar.

Öne çıkanlar:
- 🎙️ **Gerçek zamanlı sesli sohbet:** Google Gemini Live ile doğal, akıcı konuşma. Lafını bölebilir, "sus" diyebilirsin.
- 🔒 **Mikrofonun bilgisayarında kalır:** "Lotus" kelimesi bilgisayarında, yerel bir modelle yakalanır. Adını söylemediğin sürece hiçbir şey dışarı gitmez.
- 🧠 **Uzun süreli hafıza:** Günlük konuşma özetleri çıkarır, seni zamanla tanır. "Dün ne konuşmuştuk?" sorusuna cevap verir.
- 🎭 **Kişilik:** Esprili, alaycı, dramatik ya da ciddi olabilir. Her gün başka bir ruh halinde uyanır, bazen de sana kendiliğinden takılır.
- 📷 **Canlı kamera ve link kontrolü:** Elindekine bakar, şüpheli link ve SMS'leri linki açmadan inceler.
- 🛡️ **Onay kapısı:** Ekranına bakmak, dosya okumak ya da klavyeni kullanmak gibi riskli her işten önce izin ister.
- 💸 **Ücretsiz:** Gemini'nin ücretsiz API anahtarıyla çalışır.

## Neler yeni?
**1.2.0** ([tüm değişiklikler](CHANGELOG.md)):
- **Canlı kamera:** "Elimdekine bak", "bu ne?", "elimdekini oku". Kamera açıkken "Lotus" demeden arka arkaya soru sorabilirsin. Kamera varsayılan olarak kapalıdır, yalnız istediğinde açılır; açıkken görüntü ve ses Google'a (Gemini) gider.
- **Link ve SMS kontrolü:** "Bu link güvenli mi?", "Bana böyle bir SMS geldi, dolandırıcılık mı?", "Panodaki link ne?". Link hiç açılmaz; USOM listesiyle karşılaştırma bilgisayarında yapılır.
- **Yeni sürüm bildirimi:** Yeni sürüm çıkınca küçük bir kartla haber verir; hiçbir şeyi kendiliğinden indirmez.
- **İsteğe bağlı NVIDIA hızlandırması:** NVIDIA ekran kartın varsa ayarlardan ses tanımayı hızlandıran dosyaları indirebilirsin (NVIDIA lisansıyla, PyPI'dan).
- **1.1.x kullanıyorsan** bu sürümü bir kez elle indir. Yeni sürüm bildirimi 1.2.0 ile geldi; sonraki sürümleri Lotus kendisi haber verir.

**1.1.1:** Anlık duygular ve gözler: nilüferin ortasında küçük gözler var; Lotus konuşmaya göre birkaç saniyeliğine sevinir, utanır, şaşırır, üzülür ya da heyecanlanır (kıskançlık ve küslük kısa ve şakacı; deprem ve kötü haberde ciddi).

**1.1.0** ([tüm değişiklikler](CHANGELOG.md)):
- Anahtarsız deneme: kurulumda "Şimdilik anahtarsız dene" ile saat, hava, kur, deprem, hatırlatıcı, not ve hesap gibi komutlar anahtar olmadan çalışır.
- Yalnız Groq anahtarıyla kullanım, Gemini'nin hakkı dolunca yedek beyin (Groq).
- Deprem bildirimi, bilgi kartları ve canlı altyazı.
- Ayarlarda "Sorun raporu oluştur": konuşmaların ve kişisel bilgilerin rapora girmez.
- Daha hızlı cevap, Merkez Bankası kurları, kapanan modelin yerine kendiliğinden yenisi, anahtarlar Windows Kimlik Bilgileri Yöneticisi'nde.

## Neler yapabilir?
| Alan | Örnek komutlar |
|---|---|
| 💬 **Sohbet ve bilgi** | "Günaydın" (günün özeti), "Saat kaç?", "Yarın hava nasıl?" |
| 🌐 **İnternet** | "Galatasaray'ın son maçı kaç kaç bitti?", "Dune'un yazarı kim?", "Dolar kaç?", "Bitcoin ne kadar?" |
| 🧠 **Hafıza** | "Benim hakkımda ne biliyorsun?", "Geçen hafta önerdiğin kitap neydi?", "Dünkü konuşmaları sil" |
| 🔔 **Güncelleme** | "Güncelleme var mı?" Yeni sürüm çıkınca ekranda kart: "Sayfayı aç", "Daha sonra", "Bu sürümü atla" |
| 🖥️ **Ekran** | "Ekranda ne var?", "Bu hatayı açıkla" |
| 🛡️ **Link ve SMS kontrolü** | "Bu link güvenli mi?", "Bana böyle bir SMS geldi, dolandırıcılık mı?", "Panodaki link ne?", "Panodaki linke bak", "Ekrandaki mesaja bak". Link **hiç açılmaz**. Sonuç "Büyük olasılıkla dolandırıcılık / Şüpheli / Belirgin bir tehlike işareti yok", en fazla 3 neden ve ne yapman gerektiğiyle ekranda kart olarak gelir. Lotus "güvenli" diye kesin hüküm vermez ([ayrıntılar](#gizlilik-ve-güvenlik)) |
| 📷 **Canlı kamera** | "Kamerayı aç", "Elimdekine bak", "Bu ne?", "Elimdekini oku", "Nasıl görünüyorum?", "Kamerayı kapat". Kamera açılır, HUD'da canlı görüntüsü görünür ve "Lotus" demeden takip soruları sorabilirsin ("peki bu ne?"). ✕ ile hemen kapanır. Görüntü diske kaydedilmez. Kişileri tanımaz; nesneyi, yazıyı, rengi ve ortamı anlatır |
| ⌨️ **Bilgisayar** | Uygulama ve klasör açma/kapatma, pencere yönetimi, pano, yazı yazma, tuşa basma |
| 🎵 **Medya** | "Tarkan'dan Şımarık'ı aç", ses seviyesi, oynat/duraklat/sonraki, Spotify'da çalan şarkı |
| 📺 **Video** | "Bana rastgele komik kedi videosu aç, tam ekran olsun", "Rastgele güzel bir video aç" (konuyu ilgi alanlarına göre Lotus seçer). Arama sayfası değil, videonun kendisi açılır. Yeni video açılırken önceki YouTube sekmeleri arka planda kapatılır (diğer sekmelere dokunulmaz); "videoyu durdur / kapat" |
| 🗂️ **Sekmeler** | "Hangi sekmeler açık?", "Instagram sekmesini kapat", "Bütün sekmeleri kapat" (Chrome, Edge, Brave, Opera, Vivaldi; çok sekme kapatılacaksa önce onay ister) |
| ⏰ **Zaman** | "10 dakika sonra hatırlat", "Hafta içi her sabah 07:30'a alarm kur" |
| 📝 **Notlar** | Not alma, notları okuma, yapılacaklar listesi |
| 〰️ **Deprem** | "Son depremler", "Az önce deprem mi oldu?". Türkiye'de 4,5 ve üstü ya da şehrine 100 km içinde 3,5 ve üstü bir deprem olursa kendiliğinden haber verir (AFAD, ulaşılamazsa Kandilli). Kartta büyüklük, yer, saat, derinlik ve şehrine uzaklık görünür. Oyun oynarken, Lotus meşgulken ya da bilgisayar başında değilken 5'in altındaki depremler sadece kart olarak gösterilir. Bilgi AFAD'a ulaşılamadığı için Kandilli'den geldiyse bu belirtilir. **Bu bir erken uyarı sistemi değildir. Bilgiler deprem olduktan birkaç dakika sonra gelir.** |
| 🧮 **Hesap** | "2350'nin yüzde 18'i kaç?", "72 Fahrenheit kaç derece?", "Yılbaşına kaç gün var?" |
| 🇬🇧 **İngilizce** | "İngilizce pratik yapalım, seviyem B1": hatalarını düzeltir, kelime öğretir, aralıklı tekrarla test eder |
| 🧹 **Bakım** | "Bilgisayarıma bakım yap": disk, geçici dosyalar, geri dönüşüm kutusu, başlangıç programları, büyük dosyalar |
| 🪷 **HUD** | Canlı altyazı (ne duyduğu ve ne söylediği), sen konuşurken mor, Lotus konuşurken turkuaz dalgalanan ses halkası, köşede yüzen kompakt mod |
| 🃏 **Bilgi kartları** | Hava durumu, kur (7 günlük grafikle), internet araması (tıklanabilir kaynaklar), çalan şarkı (oynat/duraklat düğmeleri), geri sayan hatırlatıcı ve alarm, deprem, link/SMS kontrolü (adresler tıklanamaz) |
| 🎮 **Oyun modu** | Tam ekran bir oyun açılınca kendiliğinden devreye girer. Lotus küçülür ve tek cümleyle cevap verir |
| 🎭 **Kişilik** | "Şaka yap", "Ciddi ol", "Dramatik ol", "Bana daha az takıl" |

<details>
<summary><b>Ayrıntılar</b></summary>

- **İnternet araması:** Haberler, Vikipedi ve (anahtarı girilmişse) Tavily kullanılır. Lotus güncel bilgiyi uydurmaz, bulamazsa söyler.
- **Döviz kurları:** TL karşılıkları Türkiye Cumhuriyet Merkez Bankası'ndan (TCMB) gelir; varsayılan döviz satış kurudur, "alış", "efektif" ya da "banknot" dersen o verilir. TCMB'de olmayan para birimleri, TL'siz çiftler (ör. EUR/USD) ve TCMB'ye ulaşılamayan durumlar için Avrupa Merkez Bankası kullanılır. Kripto fiyatları CoinGecko'dan gelir.
  - TCMB kurları iş günlerinde günde bir kez yayımlanır, **anlık piyasa kuru değildir**. Hafta sonu, tatil ya da kurun yayımlanmadığı saatlerde son yayımlanan kur kullanılır ve Lotus bunu söyler ("cuma günkü Merkez Bankası kuruna göre…"). Kur kartında kaynak ve tarih yazar ("TCMB · 11.12.2026"), grafik son 7 iş gününü gösterir.
- **Hafıza:** Konuşmalar gün gün kaydedilir. Sohbet durulunca günün özeti çıkarılır ve öğrendiği kalıcı bilgiler hafızaya eklenir. Şifre/PIN, kimlik, kart ve IBAN numaraları kodla süzülür. Ayrıntılar için [Gizlilik ve güvenlik](#gizlilik-ve-güvenlik) bölümüne bak.
- **Takılma:** Uzun oyunda su içmeni hatırlatır, gece geç saatte uykuya gönderir, saatlerce mola vermezsen mola önerir, sabah ilk geldiğinde günaydın der. Sen meşgulken ya da bilgisayar başında değilken konuşmaz. Sıklığı 0 ile 3 arasında ayarlanabilir.
- **HUD ifadeleri:** Nilüfer, kişiliğe ve ruh haline göre renk ve hareket değiştirir: neşeli, alaycı, dramatik, uykulu, düşünceli, ciddi, sakin. Şaka yapınca pembeleşip hoplar.
- **Hesaplar:** Tahminle değil, kodla yapılır.

</details>

## Kurulum

> ⚠️ **Resmî sürümler yalnızca [github.com/emirwwc/Lotus](https://github.com/emirwwc/Lotus/releases) adresinde yayımlanır.** Başka sitelerden indirilen Lotus dosyaları değiştirilmiş ya da zararlı olabilir. İndirdiğin zip'in SHA-256 özetini sürüm notlarındakiyle karşılaştırabilirsin.

### Seçenek 1: Hazır sürüm (önerilen)
1. [Releases](../../releases) sayfasından son `Lotus-x.y.z.zip` dosyasını indir ve bir klasöre çıkar.
2. `Lotus.exe`'yi çalıştır.
   > Windows "Bilgisayarınız korundu" derse: **Ek bilgi › Yine de çalıştır**. Uygulama imzasız olduğu için bu uyarı normal.
3. Açılan kurulum ekranında **Anahtar al**'a bas, Google hesabınla ücretsiz bir Gemini API anahtarı oluştur, kutuya yapıştır ve **Kaydet**'e bas. Lotus anahtarı dener, çalışıyorsa hemen açılır. Gemini yerine yalnız bir **Groq** anahtarı da girebilirsin; o zaman Groq tek başına beyin olur.

#### Anahtarsız deneme modu
Anahtar almadan önce Lotus'u denemek istersen kurulum ekranında **Şimdilik anahtarsız dene**'ye bas. Deneme modunda yapay zekâ yoktur, hiçbir şey Gemini'ye ya da Groq'a gönderilmez. Ses tanıma ve "Lotus" diye uyandırma aynen çalışır (bilgisayarında çalışırlar). Komutları kural tabanlı, yerel bir anlayıcı karşılar ve kısa, sabit cümlelerle cevap verir:

| Yapabildikleri | Örnek |
|---|---|
| Saat ve tarih | "saat kaç", "saati söyler misin", "bugün ayın kaçı" |
| Hava durumu | "hava nasıl", "İzmir'de hava nasıl", "yarın yağmur yağacak mı" |
| Döviz kuru (TCMB) | "dolar ne kadar", "dolar kaç lira", "100 euro kaç lira" |
| Son depremler | "son depremler", "az önce deprem mi oldu" |
| Hatırlatıcı ve alarm | "10 dakika sonra çamaşırları hatırlat", "on dakika sonra hatırlat", "yarın sabah 7'de alarm kur", "hatırlatıcılarım neler" |
| Not | "not al süt alınacak", "notlarımı oku" |
| Hesap ve birim çevirme | "25 artı 17", "2350'nin yüzde 18'i", "5 km kaç mil" |
| Ses ve müzik | "sesi yüzde 40 yap", "sesi aç", "sesi yükselt", "sessize al", "müziği durdur", "sonraki şarkı" |
| Uygulama, görünüm | "chrome'u aç", "kompakt moda geç", "sus" |

- Yazıyla söylenen sayılar da anlaşılır ("yirmi beş dakika sonra", "yedi buçukta").
- Anlamadığı bir şey için oturum başına en fazla iki kez "Bunu anlamam için yapay zekâ anahtarı gerekiyor. ⚙ ayarlarından ücretsiz ekleyebilirsin." der, sonra kısaca "Bunu deneme modunda yapamıyorum" der.
- HUD'da **Deneme modu** yazar; tıklayınca ayarlar açılır. Bilgi kartları, onay kapısı, hatırlatmalar ve deprem bildirimi normal çalışır. Kendiliğinden takılmalar kapalıdır.
- ⚙ ayarlarından bir anahtar ekleyince Lotus yeniden başlatmadan normal moda geçer.

<div align="center">
<img src="docs/kurulum.png" alt="İlk kurulum ekranı" width="300">&nbsp;&nbsp;
<img src="docs/ayarlar.png" alt="Ayarlar ekranı" width="300">
</div>

> **İlk açılış:** Ses tanıma modeli internetten indirilir (yaklaşık 500 MB). Bağlantına göre birkaç dakika sürebilir. Sonraki açılışlar hızlıdır.

### Seçenek 2: Kaynak koddan
Gereken: Windows 10/11, [Python 3.11](https://www.python.org/downloads/), mikrofon.

```powershell
git clone https://github.com/emirwwc/Lotus.git
cd Lotus
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python main.py   # ilk açılışta kurulum ekranında Gemini anahtarını gir
```

Anahtarı `.env` içine `GEMINI_API_KEY=...` olarak da yazabilirsin; Lotus ilk açılışta onu Windows Credential Manager'a taşır ve `.env`'deki satırı siler (bkz. [Ayarlar](#ayarlar)). Geliştirirken anahtarı ortam değişkeni olarak da verebilirsin; ortam değişkeni her zaman önce gelir.

Konsolda yazarak denemek için: `.venv\Scripts\python main.py --yazi` (sessiz: `--yazi --sessiz`).

## Kullanım
| | |
|---|---|
| **Konuşmak** | "Lotus, …" diye başla. Lotus sadece adının geçtiği cümlelere cevap verir. |
| **Sadece "Lotus"** | Bip çalar ve 8 saniye boyunca "Lotus" demeden söyleyeceğin cümleyi dinler. |
| **Cevap vermek** | Lotus sana soru sorduysa "Lotus" demeden cevaplayabilirsin. |
| **Kısayol** | `Ctrl+Alt+L`: Lotus konuşuyorsa susturur, konuşmuyorsa dinlemeye başlar. |
| **Susturmak** | "Lotus, sus", HUD'daki **Sustur** düğmesi ya da kısayol. |
| **Yazmak** | HUD'un altındaki kutu. |
| **Ayarlar** | Başlıktaki ⚙ düğmesi: API anahtarı ve şehir. |
| **Kompakt mod** | Başlıktaki küçük pencere düğmesi ya da "Lotus, köşeye geç". Lotus ekranın sağ alt köşesinde, her zaman üstte duran küçük bir pencereye dönüşür. Tam görünüme dönmek için nilüfere çift tıkla ya da "Lotus, büyü" de. Tercih hatırlanır; onay gerektiğinde pencere kendiliğinden büyür. |
| **Otomatik başlatma** | "Lotus, Windows açılınca başla." |
| **Kapatmak** | ✕ düğmesi ya da "Lotus, kendini kapat". |

## Nasıl çalışır?
```mermaid
flowchart LR
    M[🎙️ Mikrofon] --> T["Whisper tiny<br/>(yerel)<br/>'Lotus' dendi mi?"]
    T -- hayır --> X[Yok sayılır]
    T -- evet --> S["Whisper small<br/>(yerel)<br/>yazıya dökme"]
    S --> G["Gemini Live<br/>sohbet + araç çağırma"]
    G -- olmazsa --> K["Gemini klasik"]
    K -- olmazsa / kota --> Q["Groq<br/>(yedek beyin, isteğe bağlı)"]
    G <--> A["Yetenekler<br/>internet, hafıza, bilgisayar,<br/>medya, hesap..."]
    K <--> A
    Q <--> A
    A -. riskli işlem .-> O{"Onay kapısı<br/>HUD / 'evet'"}
    G --> H[🔊 Ses + HUD]
    K --> H
    Q --> H
```

- **Kulak:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) bilgisayarında çalışır. Önce küçük `tiny` modelle cümlede "Lotus" var mı diye bakılır (yanlış duyulmalara toleranslı). Varsa cümle daha isabetli `small` modelle yazıya dökülür.
- **Beyin:** [Gemini Live](https://ai.google.dev/gemini-api/docs/live) (`gemini-3.8-live`, ses: Zephyr). Hangi aracın ne zaman kullanılacağına model karar verir.
- **Yedek mod:** Live'a bağlanılamazsa klasik moda geçer: `gemini-3.5-flash-lite` + Microsoft Edge sesi (Emel). Her komutta önce yine Live denenir.
- **Yedek beyin (Groq, isteğe bağlı):** `GROQ_API_KEY` girildiyse, Gemini klasik de cevap veremeyince komut [Groq](https://console.groq.com/docs/models)'a (`openai/gpt-oss-120b`) gider ve cevap Edge sesiyle okunur. HUD'da "Yedek beyin: Groq" yazar. Gemini anahtarı hiç yoksa Groq tek beyindir ve HUD'da "Beyin: Groq" yazar.
  - **Kota beklemesi:** Gemini kota/hız sınırı hatası (429) verirse `YEDEK_BEKLEME_DK` (10) dakika boyunca Gemini hiç denenmez, doğrudan Groq kullanılır. Süre dolunca Gemini yeniden denenir. Sadece Live'ın kotası dolduysa o süre boyunca yalnızca Live atlanır.
  - **Ağ hatası** gibi kota dışı hatalarda bekleme başlamaz. İnternet yoksa ikisi de denenip "bağlantını kontrol et" denir. İkisinin de kotası doluysa Lotus bunu kısaca söyler.
  - **Araçlar:** Groq aynı araçları ve aynı onay kapısını kullanır, sistem talimatı ve hafıza da aynıdır. Groq'un dakikalık jeton sınırı küçük olduğu için (gpt-oss-120b'de 8000) istekler küçük tutulur: kısa bir sistem talimatı (kişilik ve güvenlik kuralları aynı), kısaltılmış hafıza ve son konuşmalar, 2 çekirdek araç + komuta en uygun 6 araç (kısa açıklamalarla), kısaltılmış araç sonuçları. Hedef: araçsız istek ~1500, araçlı istek en fazla ~2500 jeton (tahmini). Her isteğin tahmini jetonu `lotus.log`'a yazılır.
  - **Dakikalık sınıra takılınca:** Groq "X saniye sonra dene" derse ve bu süre 15 saniyeden kısaysa Lotus bekleyip bir kez daha dener. Süre uzunsa, ikinci deneme de dolarsa ya da günlük sınır dolduysa beklemeden "kotası doldu" der.
  - **İki kez çalışma koruması:** Bir komut içinde (Gemini'den Groq'a geçiş dahil) aynı araç aynı argümanlarla ikinci kez çağrılırsa yeniden çalıştırılmaz, ilk sonuç döner. Bu kodla sağlanır. Groq'a geçerken o komutta zaten çalışmış araçlar ve sonuçları da "tekrar yapma" diye bildirilir. Farklı argümanlı çağrılar ve farklı komutlar etkilenmez.
  - **Groq'ta olmayanlar:** `ekrana_bak` ve `kamerayla_bak` (görüntü) çalışmaz, Lotus şu an bakamadığını söyler. İnternet araması Gemini'siz yolla (Tavily ya da Haberler + Vikipedi) yapılır. Günlük konuşma özeti Groq'a geçmez, Gemini'nin kotası açılınca çıkarılır. Kendiliğinden takılmalar yedek modda yapılmaz; hatırlatma ve deprem bildirimi söylenir.
  - `GROQ_API_KEY` yoksa Groq hiç devreye girmez, Lotus eskisi gibi çalışır.
- **HUD:** [pywebview](https://pywebview.flowrl.com/) ile tek bir HTML sayfası (`ui/index.html`). Araçlar `lotus/kartlar.py` üzerinden bilgi kartı gönderir; dış kaynaklı metinler kartlarda asla HTML olarak yorumlanmaz.
- **Canlı altyazı:** Sen konuşurken küçük Whisper modeli yaklaşık her saniye ara metin çıkarır. Odadaki her konuşma ekrana düşmesin diye altyazı sadece "Lotus" duyulduğunda ya da Lotus seni dinlerken görünür.
- **Model emekliliği koruması:** Google ya da Groq, Lotus'un kullandığı bir modeli (Live, klasik ya da Groq) kapatırsa Lotus susmaz, kendiliğinden yeni bir modele geçer. Senin bir şey yapman gerekmez.
  - **Nasıl anlar:** Model "bulunamadı / desteklenmiyor / kaldırıldı" hatası verirse, kota, ağ ve anahtar hatalarından ayrı ele alınır. O anki soru her zamanki yedek akışla cevaplanır (Live → klasik → Groq).
  - **Yeni modeli nasıl seçer:** Arka planda sağlayıcının model listesine bakılır. Sıra şöyle:
    1. Kapanan modelle aynı aileden en yeni sürüm (ör. flash-lite → daha yeni bir flash-lite).
    2. Yoksa aynı türden en yeni kararlı model.
    3. Deneme (preview, exp) modelleri en sonda.
  - **Doğrulama:** Her aday önce kısa bir deneme isteğiyle doğrulanır (araç çağırma dahil). Live'da ses (ör. Zephyr) yeni modelde yoksa varsayılan sese düşülür.
  - **Kayıt:** Seçim `veri\modeller.json`'a yazılır, `.env`'ye dokunulmaz. `.env`'de modeli kendin değiştirirsen her zaman senin seçimin geçerli olur.
  - **Bildirim:** HUD'da bir kez söylenir ("Eski modelim kapanmış, yeni modele geçtim: …"), `lotus.log`'a da yazılır.
  - **Uygun model bulunamazsa:** O model bir gün boyunca hiç denenmez, Lotus yedek akışla devam eder. Ertesi gün yeniden bakar.
  - **Açılışta:** Kullanılan model listede yoksa önce denenir. Gerçekten kapanmışsa ilk sorudan önce değiştirilir.

## Gizlilik ve güvenlik
- **Mikrofon (varsayılan, `SADECE_ISIMLE=1`):** Ses kaydı Google'a gönderilmez. Konuşma bilgisayarında yazıya dökülür ve Gemini'ye sadece şu metinler gider:
  - Cümlede "Lotus" geçiyorsa ondan **sonraki** kısım (cümlenin ortasında da olsa). Öncesi gönderilmez.
  - Sadece "Lotus" dediğinde, kısayol tuşuna bastığında ya da Lotus sana bir soru sorduğunda, söylediğin bir sonraki cümle ("Lotus" demeden).
- **⚠️ `SADECE_ISIMLE=0` iken:** Canlı modda "Lotus"tan sonraki sohbet boyunca **mikrofon sesi doğrudan Gemini'ye gönderilir.** Sohbet `TAKIP_SURESI` kadar sessizlikle biter.
- **Veriler yereldir:** Hafıza, konuşma geçmişi, notlar ve ayarlar sadece senin bilgisayarında tutulur. Hazır sürümde `%APPDATA%\Lotus`, kaynak koddan çalışırken proje içindeki `veri\` klasörü kullanılır.
- **Hassas bilgiler:** Şifre/parola/PIN, TC kimlik numarası (11+ haneli sayılar), kart numarası ve IBAN kodla süzülür:
  - Hafızaya ve günlük özetlere alınmaz.
  - Konuşma kayıtlarında `[gizlendi]` olarak saklanır.
  - Adres ve sağlık bilgileri ise sadece modele verilen talimatla korunur. Kod bunları ayırt edemez.
- **Onay kapısı:** Aşağıdaki işler kullanıcı izni olmadan yapılmaz. HUD'daki düğmelerle ya da sesle onaylanır. Sesli cevapta "hayır", "dur" gibi bir ret kelimesi geçerse ya da cevap karışıksa ret sayılır. Soru gibi söylenen cevapla karar verilmez. 90 saniye içinde cevap gelmezse reddedilmiş sayılır.
  - **Sonucu Gemini'ye gitmeden önce:** `bilgisayari_tani`, `dosya_oku`, `pano_oku`. Gönderilecek içerik HUD'da aynen gösterilir.
  - **Yapılmadan önce:** `ekrana_bak` (görüntü önizlemesiyle) ve `kamerayla_bak` (kamera açılmadan önce bir kez; [Görme](#gizlilik-ve-güvenlik) ayarı açıksa açık istekte sorulmaz), `yazi_yaz`, `tus_bas`, `pencere_kapat`, `uygulama_kapat`, geçici dosya temizliği, geri dönüşüm kutusunu boşaltma, konuşma geçmişini silme, sekme kapatma (3'ten fazla sekme ya da hepsi kapatılacaksa).
- **Kamera ve ekran (görme):** Lotus kameraya ya da ekrana **kendiliğinden asla bakmaz**: yalnız sen o an istediğinde ("elimdekine bak", "ekranda ne var"). Kendi başlattığı konuşmalarda (takılma, deprem bildirimi, hatırlatma) bakmaz; oyun modunda kamerayı kullanmaz.
  - **Varsayılan:** ekran görüntüsü her seferinde önizlemesiyle sorulur; kamera için açılmadan önce bir kez sorulur ("Kamera açıkken görüntü Google'a gönderilecek"). Onaylamadan kamera açılmaz, hiçbir kare gitmez. ⚙ › Görme › **"Açıkça istediğimde sormadan bak"** açıksa, cümlen açıkça bakmayı istediğinde sorulmaz; belirsiz isteklerde ("buna ne dersin") yine sorulur. Bu ayar sesle açılamaz, yalnız ayarlardan (sesle kapatılabilir).
  - **Kamera canlıdır:** Açıkken HUD'da canlı görüntü, "● Canlı, Gemini görüyor" yazısı ve ✕ düğmesi durur. Canlı modda Gemini'ye (Google) **saniyede en fazla bir küçük kare** ve **mikrofon sesin** gider; böylece takip sorularında "Lotus" demen gerekmez (`SADECE_ISIMLE=1` olsa da, yalnız kamera açıkken). Klasik modda her sorunla birlikte o anki tek kare gider, ses gitmez; pencerede "● Canlı, sorunca Gemini görüyor" yazar. Lotus görüntüyü kendiliğinden yorumlamaz, sorunu cevaplar.
  - **Yalnız açarsan bekler:** "Kamerayı aç" ya da "kameraya bak" dersen Lotus yalnız "Açtım." der ve sorunu bekler; sorduğunda o anki görüntüye bakar. Cümlende soru ya da iş varsa ("elimdekine bak", "şunu oku", "kamerayı aç, bu ne renk") doğrudan onu cevaplar. Emin olamazsa bekler.
  - **Duraklama:** Kamera sen kapatana kadar açık kalır. 30 saniye konuşma olmazsa önizleme sürer ama Google'a ne görüntü ne mikrofon sesi gider ve Live oturumu kapatılır; pencerede "Açık, gönderilmiyor; konuşunca devam eder" yazar. Konuşma bilgisayarda algılanır ve yazıya dökülür; sözün o anki kareyle birlikte gönderilir, ardından canlı akış sürer ("Lotus" demen gerekmez). ⚠️ Lotus sesin kime ait olduğunu bilmez: odadaki başka bir konuşma ya da televizyon da gönderimi yeniden başlatabilir.
  - **Bağlantı koparsa** kamera kapanmaz: Lotus birkaç kez yeniden bağlanır, olmazsa "Gemini'ye ulaşılamıyor" yazar ve sen konuşunca yeniden dener. **Görüntü siyah kalırsa** "Görüntü yok" yazar, kare gönderimi durur, görüntü gelince sürer; bu sırada da "Lotus" demeden konuşabilirsin. Kamera açıkken uyandırma ön kontrolü çalışmaz: yalnız açık gürültü (kapı, klavye, konuşma olmayan ses) ve yazıya dökülemeyen ses elenir.
  - **Kamera ne zaman kapanır:** "Kamerayı kapat" deyince, ✕ ile, oyun modunda, deprem kartı gelince, bilgisayar kilitlenince ya da uyuyunca, kamera aygıtı hata verince ve Lotus kapanırken. Her durumda gönderim anında durur, kamera bırakılır ve kendiliğinden yeniden açılmaz.
  - **Kayıt yok:** Kareler yalnız bellekte tutulur ve yalnız en sonuncusu saklanır; diske, loga ya da sorun raporuna girmez. Log'a yalnız "kamera: açıldı / kapandı (neden) / başarısız (neden)" yazılır.
  - **Görünürlük:** Bakılırken HUD'da göz simgesi ve "Kameraya/Ekrana bakıyorum" yazısı görünür (ayar açık ya da kapalı, kompakt görünümde de). Ekrana sormadan bakılınca gönderilen ekran görüntüsünün küçük hali de "Ekrana bakıyorum…" yazısıyla önizleme kutusunda görünür.
  - Gemini'ye görüntüdeki kişileri tanımaması (kim olduğu, yaş, ırk, sağlık) söylenir; bu kod değil talimatla korunur.
- **Link ve SMS kontrolü:** Yalnız sen istediğinde çalışır.
  - **Link açılmaz:** Kontrol edilen adrese hiçbir istek gönderilmez (sayfa açma, önizleme, kısaltılmış linki çözme yok). Kısaltılmış linkte gerçek adres bilinmediği için "bilmeden açma" denir.
  - **Yerel kurallar (internetsiz):** benzer görünen harf ve punycode (`xn--`), bilinen kurumların taklidi (e-Devlet `turkiye.gov.tr`, PTT, kargo firmaları, büyük bankalar, GİB, SGK; gerçek alan adları kodda sabit bir listede), kurum adresini alt alan adı gibi kullanma (`turkiye.gov.tr.xyz.com`), IP adresli link, @ hilesi, http, uzun ya da rastgele alan adı, link kısaltıcılar, `.apk`/`.exe` gibi dosyalar ve dolandırıcılıkta sık görülen uzantılar.
  - **USOM zararlı bağlantı listesi:** USOM'un `.txt` listesi 1 Haziran 2026'da kapandı; liste artık T.C. Siber Güvenlik Başkanlığı'nın herkese açık API'sinden (`siberguvenlik.gov.tr/api`) alınır. İlk kontrolde arka planda indirilir (~513 bin kayıt, sıkıştırılmış ~11 MB), sonra en fazla günde bir kez yalnız yeni kayıtlar alınır, ayda bir baştan indirilir (indirme başarısız olursa bir saat sonra yeniden denenir). Liste yalnız senin bilgisayarında tutulur; exe'de ve GitHub deposunda yoktur. Bilgisayarında `%LOCALAPPDATA%\Lotus\usom` altında adreslerin kendisi değil, kısa özetleri (~4 MB) saklanır. Karşılaştırma bilgisayarında yapılır: kontrol ettiğin link listeye ya da başka bir yere gönderilmez. Liste alınamazsa sonuçta bu söylenir. Listede olmamak güvenli olduğu anlamına gelmez. Listenin kullanım koşulları için [Yasal Uyarılar](https://siberguvenlik.gov.tr/yasal-uyarilar) sayfasına bak; Lotus listeyi yalnız bu karşılaştırma için kullanır, kimseyle paylaşmaz.
  - **Metin analizi (Gemini):** Mesajın dili (acele ettirme, ücret ya da ceza isteme, şifre/kart/SMS kodu isteme, kurum taklidi) değerlendirilir. Gemini'ye gitmeden önce telefon, TC kimlik, kart, IBAN, e-posta, kodlar, linkler ve "Sayın", "Sn.", "Değerli", "Merhaba" gibi hitaplardan sonra gelen adlar (en fazla 3 kelime) gizlenir. Kurum adları (PTT, e-Devlet, bankalar…) gizlenmez; taklit tespiti onlara bağlı. Anahtarsız deneme modunda ve yedek beyinde (Groq) yapılmaz; Lotus bunu söyler, adres kuralları ve liste yine çalışır.
  - **Girişler:** Sesle ya da yazıyla verdiğin metin bilgisayarında işlenir; Gemini'ye ya da Groq'a sohbet olarak gitmez. Pano **yalnız "panodaki linke/mesaja bak" dediğinde ve bir kez** okunur, metni kartta görünür; pano izlenmez. "Ekrandaki mesaja bak" ekran kurallarına uyar (önizlemeli onay ya da "sormadan bak" ayarı); ekran görüntüsünü Gemini okur. ⚠️ Canlı modda sohbet sürerken sesle okuduğun mesaj sesle Gemini'ye gider; kişisel bilgi içeren bir mesajı kopyalayıp "panodaki mesaja bak" demek daha iyidir.
  - **Kayıt yok:** Kontrol edilen link ya da mesaj log'a, konuşma geçmişine ve sorun raporuna yazılmaz; log'a yalnız "link kontrolü: <sonuç>" girer.
  - **İhbar:** Oltalama siteleri için [siberguvenlik.gov.tr/ihbar](https://siberguvenlik.gov.tr/ihbar) ya da `ihbar@siberguvenlik.gov.tr`; istenmeyen SMS için BTK [Tüketici Şikâyet](https://tuketicisikayet.btk.gov.tr/). Para gönderdiysen ya da bilgi girdiysen hemen bankanı ara.
- **Yeni sürüm kontrolü:** Açılıştan ~30 sn sonra, sonra en fazla günde bir kez GitHub'daki son yayına (`api.github.com/repos/emirwwc/Lotus/releases/latest`) bakılır. İstekte kimlik, istatistik ya da anahtar yok; tek başlık `User-Agent: Lotus/<sürüm>`. Hiçbir şey kendiliğinden indirilmez ya da kurulmaz. ⚙ ayarlarındaki "Yeni sürümleri kontrol et" kapalıysa hiç istek atılmaz.
- **NVIDIA dosyaları (isteğe bağlı):** Yalnız sen ⚙'den "İndir"e basınca, NVIDIA lisansıyla PyPI'dan (`files.pythonhosted.org`) iner; kimlik gönderilmez. Ayrıntı: [NVIDIA ekran kartı](#nvidia-ekran-kartı).
- **API anahtarları:** `.env`'de düz metin olarak değil, **Windows Kimlik Bilgileri Yöneticisi**'nde (Credential Manager) `Lotus/GEMINI_API_KEY`, `Lotus/GROQ_API_KEY`, `Lotus/TAVILY_API_KEY` adlarıyla saklanır.
  - **Koruma:** Windows bunları kullanıcı hesabına bağlı olarak şifreler. Başka bir Windows hesabından ya da başka bir bilgisayardan (dosyalar kopyalansa bile) okunamaz.
  - **Sınır:** Aynı Windows hesabında çalışan programlar okuyabilir. Bilgisayarına kötü amaçlı bir program girerse anahtarlarını koruyamaz. Böyle bir şüphede anahtarı Google AI Studio'dan / Groq konsolundan iptal edip yenisini al.
  - Anahtarlar hiçbir zaman loga, konsola, HUD'a ya da hata mesajlarına yazılmaz: bütün bu çıktılar yazılmadan önce maskelenir. Ayarlar ekranı sadece "Kayıtlı (son 4 hanesi …abcd)" gösterir.
- **Hiç okunmayanlar:** Dosya araçları salt okunurdur. `.env`, şifre/anahtar/sertifika dosyaları ve cüzdanlar okunmaz. Bağlantı (junction/kısayol klasör) üzerinden gidilse de gerçek konuma bakılır. AppData'nın (tarayıcı verileri) içeriği de okunmaz. Tek istisna: `bilgisayari_tani` onayla, Windows'un "Son açılanlar" listesindeki kısayolların **sadece adlarını** okur.
- **Gemini ücretsiz katmanı:** Google, ücretsiz kullanımda gönderilen metinleri modellerini geliştirmek için kullanabilir. Hassas bilgi paylaşma. Gemini API'yi kullanmak için 18 yaşından büyük olmak gerekir.
- **Yedek beyin (Groq):** `GROQ_API_KEY` girdiysen, yedek modda komut metinlerin, sistem talimatı (hafızadaki bilgiler ve son konuşmalar dahil) ve onayladığın araç sonuçları **Groq'a** gider. Onay kartlarında bu durumda "Groq'a gönderilsin mi?" yazar. Ses kaydı gönderilmez.
  - [Groq'un açıklamasına](https://console.groq.com/docs/your-data) göre çıkarım istekleri varsayılan olarak saklanmaz. Sadece hata ayıklama ya da kötüye kullanım incelemesi gerekirse girdiler ve çıktılar en fazla 30 gün tutulabilir. Veriler ABD'de tutulur.
  - [Hizmet sözleşmesine](https://console.groq.com/docs/legal/services-agreement) göre Groq, müşterinin izni olmadan girdileri ve çıktıları model eğitmek için kullanamaz.
  - Groq konsolunun Data Controls ayarından sıfır veri saklamayı (Zero Data Retention) açabilirsin.

## Ayarlar
Ayarlar `.env` dosyasında tutulur (örnek için: [`.env.example`](.env.example)). Hazır sürümde bu dosya `%APPDATA%\Lotus\.env` konumundadır. Şehir ⚙ düğmesinden de değiştirilebilir.

**API anahtarları** (`GEMINI_API_KEY`, `GROQ_API_KEY`, `TAVILY_API_KEY`) `.env`'de değil, Windows Credential Manager'da durur ([Gizlilik](#gizlilik-ve-güvenlik)):
- **Girmek / değiştirmek:** ⚙ → anahtarı yapıştır → **Kaydet** → **Lotus'u yeniden başlat**. Anahtar denenir, doğrudan Credential Manager'a yazılır; `.env`'ye hiç yazılmaz.
- **Silmek:** ⚙ → anahtarın altındaki **Anahtarı sil** (iki kez bas) → **Lotus'u yeniden başlat**.
- **Tavily:** ayarlar ekranında alanı yok; `.env`'ye `TAVILY_API_KEY=...` yaz, Lotus'u aç. Lotus onu da taşır.
- **Taşıma:** `.env`'de anahtar bulunursa Lotus açılırken onu Credential Manager'a yazar, geri okuyup aynı olduğunu doğrular ve ancak ondan sonra `.env`'deki satırı `# Anahtar Windows Credential Manager'da saklanıyor (Lotus/GEMINI_API_KEY)` yorumuyla değiştirir. Diğer satırlar aynen kalır. Yazma ya da doğrulama olmazsa `.env`'ye dokunulmaz, Lotus anahtarı eskisi gibi `.env`'den kullanır ve `lotus.log`'a (anahtarı yazmadan) uyarı bırakır.
- **Okuma sırası:** ortam değişkeni (geliştirme ve testler için) → Credential Manager → `.env`.
- **Deneme modundan çıkmak:** ⚙ → Gemini ya da Groq anahtarını yapıştır → **Kaydet**. Yeniden başlatmak gerekmez.

**Görme** (⚙ ayarlarında):
- **Açıkça istediğimde sormadan bak (kamera ve ekran):** varsayılan kapalı. Ayrıntılar: [Gizlilik ve güvenlik](#gizlilik-ve-güvenlik). Ayar `hud.json`'da (`sormadan_bak`) tutulur.
- **Kamera:** birden çok kamera varsa hangisinin kullanılacağı. Varsayılan fiziksel kameradır: adında OBS, Virtual, Iriun, DroidCam, ManyCam, Snap Camera ya da NVIDIA Broadcast geçen sanal kameralar listenin sonuna atılır (yine de seçilebilir). Kamera açılmıyorsa Lotus nedenini söyler: kamera yoksa, başka bir uygulama kullanıyorsa ya da Windows'ta **Ayarlar › Gizlilik ve güvenlik › Kamera** izni kapalıysa.
- **Boş kare:** kare neredeyse tamamen siyah ya da tek renkse (kapak kapalı, yayın yapmayan sanal kamera) Gemini'ye gönderilmez. Kamera açılırken böyleyse Lotus "kameradan görüntü gelmedi" deyip ⚙ › Görme'den kamerayı değiştirmeni önerir; açıkken böyle kalırsa kamera kapanmaz, "Görüntü yok" yazar ve gönderim görüntü gelene kadar durur.
- **Akıcılık:** HUD kameranın verdiği her kareyi gösterir. Çoğu dizüstü kamerası loş ışıkta kare hızını kendiliğinden düşürür (ör. saniyede 30 yerine 12); ortam aydınlanınca görüntü akıcılaşabilir.

**Ekran kartı hızlandırması (NVIDIA)** (⚙ ayarlarında, yalnız NVIDIA ekran kartı varsa):
- Ses tanıma NVIDIA ekran kartında birkaç kat hızlanır. Gereken NVIDIA dosyaları (cuBLAS, cuDNN, NVRTC) ~1,9 GB olduğu ve NVIDIA lisansına tabi olduğu için hazır sürüme gömülmez. **İndir** düğmesi bunları senin bilgisayarına indirir.
- **NVIDIA dosyaları NVIDIA lisansıyla PyPI'dan indirilir:** Yalnız `files.pythonhosted.org` adresinden, sabit sürümler. Dosya adları, boyutları ve SHA-256 özetleri Lotus'un kodunda yazılıdır; eşleşmeyen dosya silinir ve kurulum durur. pip çalıştırılmaz, yönetici izni istenmez, kimlik gönderilmez.
- İndirmeden önce boyut (~1,3 GB indirme, ~1,9 GB disk) ve boş yer gösterilir; yer yetmezse indirme başlamaz. İndirme arka planda, yüzdeyle sürer ve iptal edilebilir. Kesilirse **Devam et** kaldığı yerden sürdürür. Lotus bu sırada çalışmaya devam eder.
- Wheel'lerden yalnız gereken DLL'ler `%LOCALAPPDATA%\Lotus\gpu\bin` klasörüne açılır, ardından ekran kartı [aşağıdaki gibi](#nvidia-ekran-kartı) ayrı bir süreçte denenir. Başarılıysa Lotus'u yeniden başlatınca ses tanıma ekran kartında çalışır. Başarısızsa Lotus işlemcide kalır ve nedeni ayarlarda yazar.
- **Kaldır** klasörü siler ve işlemciye döner. Dosyalar o an kullanımdaysa Lotus yeniden başlayınca silinir.
- "Lotus, ekran kartı kullanıyor musun?" diye sorabilirsin. Lotus durumu söyler ama indirmeyi sesli komutla başlatmaz.

**Sorun bildirme** (⚙ ayarlarının altında):
- **Sorun raporu oluştur:** Masaüstüne `Lotus_sorun_raporu_<tarih>.txt` yazar ve dosyayı Gezgin'de seçili gösterir. Göndermeden önce açıp bakabilirsin. Raporda Lotus/Windows sürümü, mod, beyin, ses tanıma ayarı ve ekran kartı denemesinin sonucu, hangi anahtarların kayıtlı olduğu (sadece var/yok), son hatalar ve `lotus.log`'un son 500 satırı bulunur. Konuşmalar, hafıza, şehir, kullanıcı ve bilgisayar adı, e-posta adresleri, arama sorguları ve anahtarlar rapora **girmez**: konuşma satırlarının yerinde `[konuşma gizlendi]` yazar. Raporu [GitHub Issues](https://github.com/emirwwc/Lotus/issues) sayfasında yeni bir konuya ekleyebilirsin.
- **Kayıt klasörünü aç:** `lotus.log`, hafıza ve ayarların durduğu klasörü açar.
- **`lotus.log` büyümez:** 2 MB'ı geçince eskisi `lotus.log.1` olur; en fazla 3 eski dosya tutulur. Anahtarlar log'a hiç yazılmaz.

| Ayar | Varsayılan | Açıklama |
|---|---|---|
| `GEMINI_API_KEY` | (yok) | Önerilen. [Google AI Studio](https://aistudio.google.com/apikey)'dan ücretsiz alınır. ⚙'den girilir, Credential Manager'da saklanır. Yoksa ve `GROQ_API_KEY` varsa Groq tek beyin olur; hiçbiri yoksa [anahtarsız deneme modu](#anahtarsız-deneme-modu) |
| `LOTUS_MOD` | `live` | `klasik` yapılırsa Live kullanılmaz |
| `LIVE_SES` | `Zephyr` | Live sesi (Kore, Aoede, Leda, Despina, Sulafat…) |
| `LOTUS_SES` | `tr-TR-EmelNeural` | Klasik moddaki Edge sesi |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Klasik mod, özetler ve arama için model |
| `VARSAYILAN_SEHIR` | `İstanbul` | Hava durumu ve depremin şehrine uzaklığı |
| `DEPREM_BILDIRIM` | `1` | `0` yapılırsa deprem bildirimi tamamen kapanır (`son_depremler` sorusu yine çalışır) |
| `DEPREM_ESIK` | `4.5` | Türkiye'nin herhangi bir yerinde bu büyüklük ve üstü bildirilir |
| `DEPREM_YAKIN_ESIK` / `DEPREM_YAKIN_KM` | `3.5` / `100` | Şehrine bu mesafe içindeki bu büyüklük ve üstü depremler de bildirilir |
| `WHISPER_MODEL` / `UYANDIRMA_MODELI` | `small` / `tiny` | Ses tanıma modelleri |
| `WHISPER_DEVICE` | `otomatik` | `otomatik`: NVIDIA ekran kartı ve kütüphaneleri ([aşağıda](#nvidia-ekran-kartı)) varsa denenir, olmazsa işlemci. `cuda`: zorla ekran kartı. `cpu`: her zaman işlemci. Hazır sürüm (exe) ekran kartını yalnız ⚙'den NVIDIA dosyaları indirildiyse kullanır |
| `SESSIZLIK_SN` | `0.7` | Bu kadar saniye sessizlik olunca cümle bitti sayılır. Cümlelerin bölünüyorsa artır |
| `WHISPER_CEKIRDEK` / `UYANDIRMA_CEKIRDEK` | `4` / `2` | Ses tanıma modellerinin kullanabileceği işlemci çekirdeği. Düşürmek oyunlara yer açar, tanımayı biraz yavaşlatır |
| `KISAYOL` | `ctrl+alt+l` | Sustur / dinle kısayolu |
| `SADECE_ISIMLE` | `1` | `0` yapılırsa "Lotus"tan sonra `TAKIP_SURESI` saniye boyunca isimsiz konuşulabilir. ⚠️ Canlı modda bu sürede **mikrofon sesi Gemini'ye gider** |
| `KULAKLIK` / `SOZ_KESME_ESIGI` | `0` / `0.12` | Sesle susturma hassasiyeti (eşik düştükçe daha kolay) |
| `ONAY_GEREKEN` / `ONAY_ONCE` | yukarıdaki listeler | Onay isteyen araçlar (virgülle ayrılmış) |
| `OTOMATIK_OYUN_MODU` | `1` | Tam ekran oyunda oyun modu |
| `TAVILY_API_KEY` | (boş) | İsteğe bağlı, daha iyi internet araması için. Credential Manager'da saklanır |
| `GROQ_API_KEY` | (boş) | İsteğe bağlı yedek beyin. [console.groq.com](https://console.groq.com/keys)'dan alınır (`gsk_` ile başlar). ⚙'den girilir, Credential Manager'da saklanır. Gemini anahtarı yoksa tek beyin olur. Yoksa Groq hiç kullanılmaz |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Yedek beyin modeli. Araç çağırmayı desteklemeli ([liste](https://console.groq.com/docs/tool-use)) |
| `YEDEK_BEKLEME_DK` | `10` | Gemini kotası dolunca kaç dakika Gemini denenmeden doğrudan Groq kullanılsın |
| `BEYIN` | `otomatik` | Deneme ve sorun giderme için. `groq`: Gemini hiç denenmeden doğrudan Groq kullanılır (HUD'da "Yedek beyin: Groq" yazar, `GROQ_API_KEY` gerekir). `gemini`: Groq hiç kullanılmaz |

## Geliştiriciler için

### Proje yapısı
```
Lotus/
├── main.py                 # giriş noktası: HUD, uyandırma döngüsü, araçların toplanması
├── lotus/
│   ├── config.py           # ayarlar, dosya yolları (geliştirme / .exe)
│   ├── kulak.py            # mikrofon + Whisper + "Lotus" algılama
│   ├── canli.py            # Gemini Live oturumu
│   ├── beyin.py            # klasik mod + sistem talimatı
│   ├── yedek.py            # yedek beyin (Groq) ve Live → klasik → Groq yönlendirmesi
│   ├── model_koruma.py     # kapanan (emekliye ayrılan) Gemini/Groq modelinin yerine yenisini bulma
│   ├── agiz.py             # Edge TTS ile konuşma
│   ├── arayuz.py           # Python <-> HUD köprüsü
│   ├── onay.py             # onay kapısı
│   ├── hafiza.py           # kalıcı bilgiler
│   ├── uzun_hafiza.py      # konuşma kaydı, günlük özetler
│   ├── kurulum.py          # ilk kurulum / API anahtarı doğrulama
│   ├── anahtarlar.py       # API anahtarları: Windows Credential Manager, .env'den taşıma, maskeleme
│   ├── surum.py            # ürün ve geliştirici bilgisi
│   └── yetenekler/         # internet, hesap, kişilik, takılma, ingilizce, bakım, medya, link/SMS kontrolü…
├── ui/index.html           # HUD
├── tests/                  # otomatik testler (pytest)
├── scripts/                # tek seferlik bakım betikleri (eski kayıt temizliği)
├── paket/                  # .exe derleme (PyInstaller tarifi, sürüm bilgisi, derleme ve gizlilik betikleri)
└── docs/                   # README görselleri
```

### Yeni yetenek ekleme
Her yetenek, docstring'li fonksiyonlardan oluşan bir liste döndürür. Gemini, fonksiyonun adına, parametre türlerine ve docstring'ine bakarak onu ne zaman çağıracağına kendisi karar verir.

```python
# lotus/yetenekler/zar.py
import random

def araclar() -> list:
    def zar_at(adet: int = 1) -> str:
        """Kullanıcı zar atmak istediğinde kullan. adet: kaç zar atılacağı."""
        return ", ".join(str(random.randint(1, 6)) for _ in range(max(1, min(adet, 10))))
    return [zar_at]
```

Sonra `main.py` içindeki `tum_araclar` fonksiyonuna `zar.araclar()` ekle. Araç riskli bir iş yapıyorsa adını `ONAY_ONCE` listesine yaz.

### Testler
```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
Bütün takım 10 saniyenin altında biter. Mikrofon, internet, Gemini/Groq anahtarı ya da GPU gerekmez. Whisper modeli yüklenmez, ses çalınmaz, pencere açılmaz.

- **Gerçek veriye dokunmaz:** `tests/conftest.py`, Lotus içe aktarılmadan önce kullanıcı klasörünü geçici bir klasöre yönlendirir. `veri\` ya da `%APPDATA%\Lotus` kullanılıyorsa testler hiç başlamaz. İnternete bağlanma girişimleri de engellenir.
- **Kapsam:** "Lotus" algılama, hesap makinesi, hassas dosya koruması, onay kapısı, hatırlatıcılar, hafıza, deprem bildirimi, yedek beyin (Groq) ve paket gizlilik kontrolü (`paket/gizlilik_kontrolu.ps1`). Gemini ve Groq sahte cevaplarla taklit edilir.
- **`xfail` testleri:** Bilinen ve henüz düzeltilmemiş hatalardır. Sebepleri test içinde yazılıdır. Hata düzeltilince test "XPASS" verip takımı kırar; o zaman `xfail` işaretini kaldır.

### Eski kayıtlardaki hassas bilgileri temizleme
Hassas bilgi süzgeci eklenmeden önce yazılmış kayıtlar (`hafiza.json`, `ozetler.json`, `konusmalar\*.jsonl`) için:
```powershell
.venv\Scripts\python scripts\eski_kayit_temizle.py            # sadece rapor: hiçbir şey değişmez
.venv\Scripts\python scripts\eski_kayit_temizle.py --uygula   # önce .yedek kopyası alır, sonra temizler
```
- **Varsayılan:** `veri\` ve `%APPDATA%\Lotus\veri` taranır. Başka bir klasör için `--klasor <yol>` kullan.
- **Gizli içerik görünmez:** Ekrana hassas içerik yazılmaz, sadece dosya ve kayıt/satır numarası gösterilir.
- **Önce Lotus'u kapat.**
- **Yedekler:** `.yedek` dosyaları temizlenmemiş veriyi içerir. Sonucu kontrol ettikten sonra sil.

### NVIDIA ekran kartı
İsteğe bağlı. Hazır sürümde (exe) ⚙ ayarlarından indirilir ([yukarıda](#ayarlar)); kaynak koddan çalışırken aşağıdaki komutla kurulur. Ses tanıma (Whisper) ekran kartında birkaç kat hızlanır. Örnek: GTX 1650'de 6 saniyelik bir cümle işlemcide ~2,2 sn, ekran kartında ~0,6 sn sürüyor.

```
.venv\Scripts\pip install -r requirements-gpu.txt   # NVIDIA cuBLAS + cuDNN, ~2 GB
```

- `WHISPER_DEVICE=otomatik` (varsayılan) iken Lotus ekran kartını ilk açılışta **ayrı bir alt süreçte**, en fazla 30 saniyelik bir süre sınırıyla dener. Süre, iki cihazda da ısınma çalıştırmasından sonra ölçülür.
  - **Ekran kartı ne zaman kullanılır:** Örnek sesi işlemcidekiyle aynı metne döküyorsa ve işlemciden belirgin yavaş değilse.
  - **Yavaş çıkarsa:** İşlemci kullanılır ve deneme ertesi gün tekrarlanır. Deneme sırasında ekran kartını bir oyun kullanıyor olabilir.
  - **Takılırsa ya da hata verirse:** Alt süreç kapatılır ve Lotus işlemciyle açılır. Ekran kartı o sırada başka programlarca yoğun kullanılıyorduysa (%50 üstü, ör. oyun) deneme ertesi gün, boştaysa 7 gün sonra tekrarlanır.
  - **Kalıcı ret:** Sadece ekran kartı yanlış metin çıkarırsa.
- Sonuç `veri\gpu_denemesi.json` dosyasına yazılır. Yukarıdaki yeniden deneme durumları dışında, kütüphaneler, sürücü ya da modeller değişmedikçe tekrar denenmez. Hemen yeniden denetmek için bu dosyayı sil.
- Ekran kartı ya da kütüphaneler yoksa deneme hiç yapılmaz, açılış gecikmez.
- Ekran kartında `int8_float16` hesap türü kullanılır. GTX 16xx serisinde `float16` işlemciden bile yavaş.
- Hangi cihazın seçildiği `lotus.log`'a yazılır ("Whisper cihazı: small=cuda ...").
- NVIDIA kütüphaneleri exe paketine girmez (`paket/lotus.spec`, `derle.ps1` denetler). Exe ekran kartını yalnız ⚙'den indirilen DLL'lerle (`%LOCALAPPDATA%\Lotus\gpu\bin`) kullanır; deneme alt süreci exe'de `Lotus.exe --gpu-dene` ile çalışır. Kaynaktan çalışırken NVIDIA paketleri `.venv`'de kuruluysa ayarlar "zaten kurulu" der, indirme önermez.

### `.exe` derleme
```powershell
.venv\Scripts\pip install pyinstaller
powershell -ExecutionPolicy Bypass -File paket\derle.ps1
```
Çıktılar `dist\Lotus\Lotus.exe` ve dağıtıma hazır `dist\Lotus-<sürüm>.zip`.

- **Gerçek Credential Manager denemesi** (elle; testler gerçek depoya dokunmaz): `.venv\Scripts\python paket\anahtar_deposu_dene.py`. Geçici bir `Lotus/TEST_…` kaydı yazar, okur ve siler.
- **Gizlilik kontrolü:** Betik derlemeden sonra (`paket/gizlilik_kontrolu.ps1` ile) pakette `.env`, `veri\`, senin Gemini anahtarın ya da herhangi bir Groq anahtarı (`gsk_…`) var mı diye tarar, bulursa zip'i oluşturmadan durur.
- **Kullanıcı verisi:** Paketlenmiş uygulamada her kullanıcının verisi kendi `%APPDATA%\Lotus` klasöründe tutulur. Herkes boş hafızayla ve kendi anahtarıyla başlar.
- **Sürüm:** Yeni sürümde numarayı `lotus/surum.py` ve `paket/surum_bilgisi.txt` içinde birlikte artır.
- **Yayınlama:** Zip dosyasını depoya ekleme. GitHub, 100 MB'tan büyük dosyaları kabul etmez. Zip'i GitHub **Releases** sayfasına yükle.

## Sık sorulan sorular
<details>
<summary><b>İndirdiğim dosyanın resmî olduğunu nasıl anlarım?</b></summary>

Resmî sürümler yalnızca [GitHub Releases](https://github.com/emirwwc/Lotus/releases) sayfasında yayımlanır. Her sürümün notlarında zip dosyasının **SHA-256 özeti** yazar. İndirdiğin dosyanın özetini PowerShell'de şöyle hesapla (komutu zip'in bulunduğu klasörde çalıştır):

```powershell
Get-FileHash Lotus-1.2.0.zip
```

Çıkan `Hash` değeri, Releases sayfasındaki özetle **harfi harfine aynı** olmalı (büyük/küçük harf fark etmez). Farklıysa dosya değiştirilmiş ya da bozuk inmiştir; açma, resmî sayfadan yeniden indir.

</details>

<details>
<summary><b>Sorun bildirirken raporda konuşmalarım olur mu?</b></summary>

Hayır. ⚙ ayarlarındaki **Sorun raporu oluştur** ile hazırlanan raporda konuşmaların (senin ve Lotus'un söyledikleri, duyulan cümleler, onay kartlarının içeriği), hafızadaki bilgiler, şehrin, kullanıcı ve bilgisayar adın, e-posta adreslerin, arama sorguların ve API anahtarların bulunmaz. Konuşma satırlarının yerinde `[konuşma gizlendi]` yazar, dosya yollarındaki kullanıcı adı `[kullanıcı]` olur. Rapor masaüstüne düz metin olarak yazılır; göndermeden önce açıp kendin bakabilirsin.

</details>

<details>
<summary><b>Anahtarım yok, Lotus'u kullanabilir miyim?</b></summary>

Evet, kurulum ekranında **Şimdilik anahtarsız dene**'ye bas. Saat, hava, döviz kuru, deprem, hatırlatıcı, alarm, not, hesap, ses ve müzik kontrolü gibi komutlar yapay zekâ olmadan çalışır ([liste](#anahtarsız-deneme-modu)). Sohbet etmek, soru sormak ve internette aramak için ⚙ ayarlarından ücretsiz bir Gemini (ya da Groq) anahtarı ekle; Lotus yeniden başlamadan normal moda geçer.

</details>

<details>
<summary><b>Lotus 'yeni modele geçtim' dedi, ne oldu?</b></summary>

Google ya da Groq, Lotus'un kullandığı yapay zekâ modelini kapatmış (modeller zamanla emekliye ayrılır). Lotus bunu fark edip kendiliğinden yeni bir modele geçti. Senin bir şey yapman gerekmiyor; bu mesaj bir kez gösterilir.

- **Seçim nerede:** `veri\modeller.json`'da durur (hazır sürümde `%APPDATA%\Lotus\veri`). Hangi modelden hangisine geçildiği `lotus.log`'da da yazar.
- **Başka bir model istersen:** `.env`'de `LIVE_MODEL`, `GEMINI_MODEL` ya da `GROQ_MODEL` ayarını değiştir. Senin ayarın her zaman önceliklidir.
- **Uygun model bulunamazsa:** Lotus bunu söyler ve yedek akışla (Live yerine klasik mod, Gemini yerine Groq) devam eder. Günde bir kez yeniden bakar.
</details>

<details>
<summary><b>"Lotus" diyorum ama duymuyor.</b></summary>

Windows ses ayarlarında doğru mikrofonun varsayılan olduğundan emin ol. "Lotus" deyip kısa bir es ver; bip sesinden sonra komutunu söyle. HUD'daki mikrofon düğmesinin kapalı (kırmızı) olmadığını kontrol et.
</details>

<details>
<summary><b>Açılışta uzun süre "Ses tanıma modeli yükleniyor" yazıyor.</b></summary>

İlk açılışta yaklaşık 500 MB'lık model indiriliyor. İndirme bir kez yapılır, sonraki açılışlar hızlıdır.
</details>

<details>
<summary><b>"Kota doldu" ya da bağlantı hatası alıyorum.</b></summary>

Gemini'nin ücretsiz katmanının dakikalık ve günlük sınırları var. Live bağlantısı kurulamazsa Lotus kendiliğinden klasik moda geçer.

Susmasını istemiyorsan ⚙ ayarlarından ücretsiz bir **yedek beyin (Groq) anahtarı** ekle. Gemini'nin kotası dolunca Lotus 10 dakika boyunca Groq ile cevap verir (HUD'da "Yedek beyin: Groq" yazar), sonra Gemini'yi yeniden dener. Groq'un da ücretsiz katmanında sınırlar var. İkisi birden dolarsa Lotus "İki beynimin de kotası doldu" der; biraz bekleyip tekrar dene.
</details>

<details>
<summary><b>API anahtarımı nasıl değiştiririm?</b></summary>

Başlıktaki ⚙ düğmesine bas, yeni anahtarı yapıştır, **Kaydet** ve ardından **Lotus'u yeniden başlat**. Anahtar Windows Credential Manager'a kaydedilir. Silmek için aynı ekranda **Anahtarı sil**.
</details>

<details>
<summary><b>Lotus'u tamamen kaldırmak istiyorum. Anahtarlarımı nasıl silerim?</b></summary>

Lotus'u kapat, sonra anahtarları Windows Credential Manager'dan sil. İki yol var:

- **Arayüzle:** Başlat'a **Kimlik Bilgileri Yöneticisi** (Credential Manager) yaz → **Windows Kimlik Bilgileri** → **Genel Kimlik Bilgileri** altında `Lotus/GEMINI_API_KEY`, `Lotus/GROQ_API_KEY`, `Lotus/TAVILY_API_KEY` → her birini aç → **Kaldır**.
- **Komutla** (Komut İstemi ya da PowerShell):
  ```
  cmdkey /delete:Lotus/GEMINI_API_KEY
  cmdkey /delete:Lotus/GROQ_API_KEY
  cmdkey /delete:Lotus/TAVILY_API_KEY
  ```
  Kayıtlı olmayan bir anahtar için "Öğe bulunamadı" demesi normaldir. Kalanları görmek için: `cmdkey /list:Lotus/*`

Ardından Lotus klasörünü ve `%APPDATA%\Lotus` klasörünü (ayarlar, hafıza, konuşmalar) sil. İstersen anahtarları Google AI Studio'dan / Groq konsolundan da iptal et.
</details>

<details>
<summary><b>Hafızasını ya da konuşma geçmişini silmek istiyorum.</b></summary>

"Lotus, tüm konuşma geçmişini sil" diyebilirsin. Her şeyi sıfırlamak için Lotus kapalıyken `%APPDATA%\Lotus\veri` klasörünü sil.
</details>

## Lisans
© 2026 Emir Çelik. Tüm hakları saklıdır.

Kaynak kod incelemek için açıktır. Resmi sürümler kişisel ve ticari olmayan amaçlarla serbestçe kullanılabilir. Emir Çelik'in yazılı izni olmadan kodun kopyalanması, değiştirilerek dağıtılması, ticari amaçla kullanılması ya da geliştirici bilgilerinin kaldırılması yasaktır. Ayrıntılar için: [LICENSE](LICENSE). İzin talepleri için bir Issue açabilirsin.

---

<div align="center">

**Lotus**, **Emir Çelik** tarafından geliştirildi.

</div>
