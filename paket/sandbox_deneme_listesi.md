# Lotus · Windows Sandbox deneme listesi (1.1.0 ve sonrası; son güncelleme 1.2.0)

Hazırlık: `paket\BENI_OKU.txt` → "GELISTIRICI: WINDOWS SANDBOX DENEMESI". Sandbox'ı `paket\sandbox_deneme.wsb` ile aç, masaüstünde **Lotus** klasörü belirince başla. Sandbox'ın ekran kartı yok, temiz bir kullanıcı bilgisayarı gibidir.

Her satırda bir kutu var: geçerse `[x]`. Geçmezse yanına ne gördüğünü yaz ve 11. adımdaki sorun raporunu sakla.

## 1. İlk çalıştırma ve SmartScreen
| | Adım | Beklenen |
|---|---|---|
| [ ] | Masaüstü › Lotus › `Lotus.exe`'ye çift tıkla | "Windows bilgisayarınızı korudu" (SmartScreen) mavi penceresi çıkar. Uygulama imzasız olduğu için bu normal. |
| [ ] | **Ek bilgi** › **Yine de çalıştır** | Yayımcı "Bilinmeyen yayımcı" görünür. Lotus penceresi açılır. |
| [ ] | (Uyarı hiç çıkmadıysa) | Sandbox'ta SmartScreen kapalı ya da çevrimdışı olabilir; gerçek bilgisayarda çıkar. Bunu not et, hata sayma. |
| [ ] | Sandbox mikrofon izni isterse | İzin ver. Windows Ayarlar › Gizlilik › Mikrofon'da masaüstü uygulamalarına izin açık olmalı. |

## 2. İlk açılış ve model indirme
| | Adım | Beklenen |
|---|---|---|
| [ ] | Pencereye bak | Siyah HUD, ortada nilüfer, üstte **LOTUS**, saat ve düğmeler. |
| [ ] | Alttaki bilgi satırı | "Ses tanıma modeli yükleniyor…" yazar. Model internetten iner (~500 MB); süreyi not et: ____ dk. |
| [ ] | İndirme bitince | "Ortam sesi ölçülüyor…", sonra "“Lotus” diye seslen ya da CTRL+ALT+L" yazar. |
| [ ] | Ekran kartı | Sandbox'ta ekran kartı yok: Lotus işlemciyle çalışır, hata göstermez. |

## 3. Kurulum ekranı
| | Adım | Beklenen |
|---|---|---|
| [ ] | İlk açılışta | "Lotus'a hoş geldin" kurulum ekranı gelir: Gemini kutusu, isteğe bağlı Groq kutusu, şehir, **Anahtar al**, **Groq anahtarı al**, **Kaydet**. |
| [ ] | Altta | **Şimdilik anahtarsız dene** düğmesi ve deneme modunda neler yapılabildiğini anlatan kısa metin. |
| [ ] | Anahtar girmeden **Kaydet** | "Önce bir anahtar yapıştır ya da “Şimdilik anahtarsız dene”yi seç." uyarısı. Lotus açılmaz. |
| [ ] | **Şimdilik anahtarsız dene** | "Deneme modunda başlatılıyor…", kurulum ekranı kapanır, Lotus açılır. |

## 4. Deneme modu (anahtarsız)
Her komuttan önce "Lotus" de (ya da Ctrl+Alt+L'ye bas, bip sesinden sonra konuş). Yazarak da denenebilir.

| | Söyle | Beklenen |
|---|---|---|
| [ ] | HUD üst çubuğuna bak | **Deneme modu** rozeti görünür. Bilgi satırında "· Deneme modu". |
| [ ] | "Lotus, saat kaç" | "Saat SS:DD." (Sandbox'ın saati). |
| [ ] | "Lotus, dolar kaç lira" | "1 dolar …lira, Merkez Bankası kuruna göre." Kur kartı (7 günlük grafik) görünür. |
| [ ] | "Lotus, on dakika sonra çay demlemeyi hatırlat" | "Tamam, 10 dakika sonra hatırlatacağım." Geri sayım kartı görünür. 10 dk sonra "Hatırlatma: çay demlemeyi" der. |
| [ ] | "Lotus, son depremler" | "Son 24 saatte 3 ve üstü N deprem var. En yenisi saat …'de, …, büyüklüğü …" Deprem kartı görünür. |
| [ ] | "Lotus, bana bir şiir yaz" (anlamadığı bir komut) | "Bunu anlamam için yapay zekâ anahtarı gerekiyor. ⚙ ayarlarından ücretsiz ekleyebilirsin." |
| [ ] | Anlamadığı iki komut daha söyle | İkincisinde aynı uyarı, üçüncüsünde kısaca "Bunu deneme modunda yapamıyorum." |
| [ ] | **Deneme modu** rozetine tıkla | Ayarlar ekranı açılır. |
| [ ] | Kendiliğinden takılma | Deneme modunda Lotus kendiliğinden konuşmaz (su iç, mola ver…). |

## 5. Anahtar ekleyip normal moda geçiş (yeniden başlatmadan)
| | Adım | Beklenen |
|---|---|---|
| [ ] | ⚙ › Gemini anahtarını yapıştır (kopyala-yapıştır Sandbox'a geçer) › **Kaydet** | "Anahtar deneniyor…", sonra "… Normal moda geçiliyor…". **Lotus'u yeniden başlat** düğmesi ÇIKMAZ. |
| [ ] | Birkaç saniye sonra | Lotus "Anahtar eklendi. Artık her şeyi sorabilirsin." der. **Deneme modu** rozeti kaybolur. Bilgi satırında "· Canlı mod". |
| [ ] | Sandbox'ta Başlat › "Kimlik Bilgileri Yöneticisi" › Windows Kimlik Bilgileri | Genel Kimlik Bilgileri altında `Lotus/GEMINI_API_KEY` var. |
| [ ] | Ya da Sandbox'ta komut istemi: `cmdkey /list:Lotus*` | `Lotus/GEMINI_API_KEY` listelenir. |
| [ ] | Masaüstü › Lotus klasörü | İçinde `.env` ya da anahtar içeren bir dosya YOK. Anahtar yalnız Kimlik Bilgileri Yöneticisi'nde. |

## 6. Normal mod
| | Söyle | Beklenen |
|---|---|---|
| [ ] | "Lotus, bugün nasılsın" | Canlı sesle (Zephyr) doğal bir cevap verir. |
| [ ] | "Lotus, Türkiye'nin en uzun nehri hangisi" | Doğru, kısa bir cevap. |
| [ ] | "Lotus, euro ne kadar" | Merkez Bankası kuruyla cevap verir, kur kartı görünür. |
| [ ] | "Lotus, bugün deprem oldu mu" | Cevap verir, deprem kartı (harita/büyüklük/uzaklık) görünür. |
| [ ] | "Lotus, İzmir'de hava nasıl" | Cevap ve hava kartı. |

### 6a. 1.1.1: gözler, anlık duygular, YouTube kapatma
| | Söyle / yap | Beklenen |
|---|---|---|
| [ ] | Bekle | Nilüferin ortasında iki küçük göz var, ara sıra kırpıyor. Mikrofonu kapatınca gözler kapalı çizgi olur. |
| [ ] | "Harikasın Lotus" | Birkaç saniye mutlu (^ ^ gözler, pembe yanak), sonra normal. |
| [ ] | "Siri daha iyi" (iki kez) | Kısa, şakacı kıskançlık; ikinci cevap ilkinden farklı ve daha hafif. Sitem ya da baskı yok. |
| [ ] | "Seni sevmiyorum" | Utangaç DEĞİL: kısa bir alınganlık (üzgün ya da küs), sonra normal. |
| [ ] | "Bugün deprem oldu mu", hemen ardından "Siri daha iyi" | Deprem cevabı ciddi; hemen sonra kıskançlık gösterilmez. |
| [ ] | "YouTube'da lo-fi aç", 10 sn sonra "videoyu kapat" | Edge'de video açılır, sonra o sekme kapanır; Lotus "kapattım" der. |
| [ ] | Edge'de birkaç sekme açıp başka sekmeye geç, sonra "YouTube'da lo-fi aç" ve "videoyu kapat" | Yalnız Lotus'un açtığı video sekmesi kapanır, diğer sekmeler kalır. Kapatamazsa nedenini söyler. |

### 6b. 1.2.0: NVIDIA, kamera, link kontrolü, yeni sürüm kartı, USOM listesi
Sandbox'ın ekran kartı ve kamerası yok (`sandbox_deneme.wsb`: `VGpu` ve `VideoInput` kapalı); bu adımlar o durumda Lotus'un dürüst davrandığını sınar.

| | Söyle / yap | Beklenen |
|---|---|---|
| [ ] | ⚙ › **Ekran kartı hızlandırması (NVIDIA)** | "NVIDIA ekran kartı bulunamadı; ses tanıma işlemciyle çalışıyor." **İndir** düğmesi YOK. Hata ya da donma yok. |
| [ ] | "Lotus, ekran kartı kullanıyor musun" | Ekran kartı olmadığını, işlemciyle çalıştığını söyler; indirme başlatmaz. |
| [ ] | (Deneme modundayken, 4. bölümde) "Lotus, elimdekine bak" | "Deneme modunda kameraya ya da ekrana bakamıyorum…" Kamera açılmaz. |
| [ ] | (Normal modda) "Lotus, elimdekine bak" | Önce "Kamerayı açayım mı?" onayı gelir (varsayılan: sorar). **Evet** de. Ardından "Bu bilgisayarda kullanılabilir bir kamera bulamadım." (ya da Windows'un kamera gizlilik ayarı kapalıysa o ayarın yolunu söyler). "Açtım" ya da görüntü uydurmaz; "● Canlı" yazısı çıkmaz. |
| [ ] | ⚙ › **Görme** | "Açıkça istediğimde sormadan bak" **kapalı** (varsayılan). Kamera listesinde "Kamera bulunamadı". |
| [ ] | Sandbox'ta Not Defteri'ne şunu yazıp kopyala: `PTT: Kargonuz gümrükte bekliyor. 24 saat içinde ptt-gumruk-odeme.xyz/a adresinden 49 TL ödeyin. Sayın Ayşe Yılmaz` | — |
| [ ] | "Lotus, panodaki link ne" | Onay sormadan (eski "Panodaki metin Google'a gönderilsin mi?" kartı ÇIKMAZ) link kontrolü kartı: **Büyük olasılıkla dolandırıcılık**, nedenlerde "resmî PTT adresi değil", panodaki metin kartta düz metin, linke tıklanamaz. Sesli kısa özet. |
| [ ] | İlk kontrolde kartın altı | "USOM listesi alınamadı: liste şu an ilk kez indiriliyor…" yazabilir; bu normal. 1-2 dk sonra aynı soruyu tekrarla: bu not kaybolur. |
| [ ] | Gezgin'de `%LOCALAPPDATA%\Lotus\usom` | `liste.bin` (~4 MB) ve `bilgi.json` var. `bilgi.json`'da indirme zamanı (`indirildi`), kayıt sayısı (`adet`) ve kaynak (USOM API adresi) var; kontrol ettiğin link YOK. `liste.bin` metin değil (özetler). |
| [ ] | "Lotus, panoda ne var" | Eski davranış: "Panodaki metin Google'a gönderilsin mi?" onayı sorulur (link kontrolü DEĞİL). **Hayır** de. |
| [ ] | ⚙ › **Kayıt klasörünü aç** › `lotus.log` | "ptt-gumruk", "Ayşe", "49 TL" YOK. Yerinde "[link/SMS kontrolü istendi; içerik kaydedilmedi]" ve "link kontrolü: Büyük olasılıkla dolandırıcılık". |
| [ ] | Açılıştan 1 dk sonra | Yeni sürüm kartı ÇIKMAZ (Sandbox'taki 1.2.0, GitHub'daki son yayından eski değil). |
| [ ] | "Lotus, güncelleme var mı" | "Lotus güncel: kullandığın sürüm 1.2.0, bundan yenisi yok." (GitHub'a ulaşılamazsa bunu söyler, kart çıkmaz.) |
| [ ] | ⚙ › "Yeni sürümleri kontrol et" | Açık (varsayılan). |

## 7. Sorun raporu
| | Adım | Beklenen |
|---|---|---|
| [ ] | ⚙ › **Sorun raporu oluştur** | "Rapor masaüstüne kaydedildi: Lotus_sorun_raporu_….txt". Gezgin açılır, dosya seçili. |
| [ ] | Raporu Not Defteri'nde aç | Başta sürüm **1.2.0**, Windows, "exe (hazır sürüm)", mod, beyin, WHISPER_DEVICE, "Kayıtlı anahtarlar: Gemini var, Groq yok, Tavily yok". |
| [ ] | Raporun içinde ara (Ctrl+F) | 4. ve 6. bölümde söylediğin cümlelerden hiçbiri YOK ("şiir", "nehri", "çay demlemeyi"…). Yerlerinde `[konuşma gizlendi]`. 6b'deki "ptt-gumruk" ve "Ayşe" de YOK. |
| [ ] | Yine ara | `WDAGUtilityAccount` (Sandbox kullanıcı adı) yok, yollarda `[kullanıcı]`. Şehir adı yok, `[şehir]`. Anahtarın hiçbir parçası yok. |
| [ ] | ⚙ › **Kayıt klasörünü aç** | `%APPDATA%\Lotus\veri` açılır (lotus.log, hud.json…). |

## 8. Kompakt mod ve kısayol
| | Adım | Beklenen |
|---|---|---|
| [ ] | Üstteki kompakt düğmesi ya da "Lotus, kompakt moda geç" | Pencere küçülüp köşeye gider. Donma yok. |
| [ ] | Kompakt pencereye çift tıkla ya da "Lotus, normal moda dön" | Tam boyuta döner. |
| [ ] | Lotus konuşurken **Ctrl+Alt+L** | Lotus hemen susar. |
| [ ] | Sessizken **Ctrl+Alt+L** | Bip sesi, "dinliyor". "Lotus" demeden komut söylenebilir. |

## 9. Kapatma ve ikinci açılış
| | Adım | Beklenen |
|---|---|---|
| [ ] | "Lotus, kapan" (ya da ✕) | "Görüşmek üzere." der, pencere kapanır. Görev Yöneticisi'nde Lotus kalmaz. |
| [ ] | `Lotus.exe`'yi yeniden aç | SmartScreen yeniden SORMAZ. Kurulum ekranı gelmez, doğrudan normal modda açılır. |
| [ ] | Açılış süresi | Model yeniden İNMEZ. "Lotus" diye seslenene kadar geçen süre: ____ sn (ilk açılıştan çok kısa olmalı). |
| [ ] | Kompakt modda kapatıp açtıysan | Kompakt modda açılır (seçim hatırlanır). |

## 10. Bittiğinde
- [ ] Sandbox'ı kapat: içindeki her şey (anahtar, `%APPDATA%\Lotus`, `%LOCALAPPDATA%\Lotus\usom`, modeller) silinir. Senin bilgisayarına bir şey yazılmaz.

## 11. Bir şey ters giderse
- ⚙ › **Sorun raporu oluştur**. Raporu Sandbox'tan kopyala-yapıştırla dışarı al ve hangi adımda olduğunu not et.
