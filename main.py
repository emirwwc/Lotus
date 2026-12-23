"""Lotus - sesli asistan.

Kullanım:
  pythonw main.py              HUD penceresiyle aç (masaüstü kısayolu bunu yapar)
  pythonw main.py --arka-plan  küçültülmüş başla (Windows açılışında)
  python main.py --yazi        konsolda yazarak konuş (test için; cevaplar Edge sesiyle)
  python main.py --yazi --sessiz   konsolda tamamen yazılı
"""
import ctypes
import inspect
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

if sys.argv[1:2] == ["--gpu-dene"]:
    # Exe'de ekran kartı denemesi alt süreci (lotus/gpu.py): lotus.config hiç yüklenmez (anahtar/veri yan etkisi yok),
    # tek-Lotus kilidine ve pencereye gelinmez. Kaynaktan çalışırken aynı deneme "python -m lotus.gpu --dene" ile olur.
    from lotus import gpu as _gpu
    os._exit(_gpu.alt_surec_ana(sys.argv[2:]))
if sys.argv[1:2] == ["--medya-dene"]:
    # Derleme kontrolü (paket/derle.ps1): paketlenmiş exe'de Windows medya denetimi (winrt) yükleniyor mu? lotus.config
    # yüklenmez, hiçbir medya oturumuna bakılmaz, pencere açılmaz. 0 = tamam.
    from lotus.yetenekler import medya as _medya
    os._exit(_medya.dene())

from lotus import anahtarlar, config, durum, kalici, log_dosyasi, zaman

LOG = config.VERI / "lotus.log"

# pythonw ile açılınca konsol yok; çıktıları log dosyasına yaz (boyut sınırlı, dönen dosya: lotus/log_dosyasi.py)
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = log_dosyasi.ac(LOG)
# Konsola ve loga giden her şeyde (print, log, traceback) API anahtarları gizlenir
sys.stdout, sys.stderr = anahtarlar.MaskeliAkis(sys.stdout), anahtarlar.MaskeliAkis(sys.stderr)
_isleyici = logging.StreamHandler(sys.stdout)
_isleyici.setFormatter(anahtarlar.MaskeliBicim("%(asctime)s %(levelname)s %(message)s"))
logging.basicConfig(level=logging.WARNING, handlers=[_isleyici])
log_dosyasi.gurultuyu_suz()  # bilinen, eylem gerektirmeyen kütüphane uyarıları (use_json_schema)
anahtarlar.bekleyenleri_yaz()  # config içe aktarılırken (taşıma) oluşan uyarılar
zaman.dosyaya_bagla(LOG)  # konuşma turu zaman çizelgesi: sadece lotus.log'a (konsolda/HUD'da görünmez)

from lotus.agiz import Agiz  # noqa: E402
from lotus.araclar import araclari_olustur  # noqa: E402
from lotus.arayuz import Api, Arayuz, HudArayuz  # noqa: E402
from lotus.beyin import Beyin, hata_mesaji  # noqa: E402
from lotus.hafiza import Hafiza  # noqa: E402
from lotus import dis_icerik, dosya_islemleri, gorev, model_koruma  # noqa: E402
from lotus.onay import KonsolOnay, Onay  # noqa: E402
from lotus.uzun_hafiza import Satir  # noqa: E402
from lotus.yardimci import kapanis_mi, sistem_mesaji  # noqa: E402
from lotus.deneme_modu import DenemeYonlendirici  # noqa: E402
from lotus.yedek import Bekleme, GroqBeyin, KomutKaydi, Yonlendirici  # noqa: E402
from lotus import unutma  # noqa: E402
from lotus.uzun_hafiza import KayitliGecmis, UzunHafiza  # noqa: E402
from lotus.yetenekler import bakim, ekran, gorme, gunluk, hesap, internet, kontrol, link_kontrol, spotify  # noqa: E402
from lotus.yetenekler.deprem import DepremTakip  # noqa: E402
from lotus.guncelleme import Guncelleme  # noqa: E402
from lotus.gpu_indir import GpuIndirici  # noqa: E402
from lotus.yetenekler import duygu  # noqa: E402
from lotus.yetenekler import discord, tarayici, vscode  # noqa: E402
from lotus.yetenekler.duygu import Duygu  # noqa: E402
from lotus.yetenekler.takilma import Takilma  # noqa: E402
from lotus.yetenekler.ingilizce import Ingilizce  # noqa: E402
from lotus.yetenekler.kisilik import Kisilik  # noqa: E402
from lotus.yetenekler.notlar import Notlar  # noqa: E402
from lotus.yetenekler.sistem import Sistem  # noqa: E402
from lotus.yetenekler.zamanlayici import Zamanlayici  # noqa: E402

KAMERA_KAPANDI = "Kamerayı kapattım."
SADECE_AD = "(Kullanıcı sadece adını seslendi. 'Efendim?' gibi çok kısa bir karşılık ver.)"


def anahtar_var_mi() -> bool:
    """Gemini anahtarı var mı?"""
    return bool(config.GEMINI_API_KEY) and not config.GEMINI_API_KEY.startswith("BURAYA")


def beyin_modu() -> str:
    """"gemini": Gemini (Live/klasik, Groq anahtarı varsa yedek). "groq": sadece Groq anahtarı var, Groq tek beyin.
    "deneme": hiç anahtar yok; kural tabanlı yerel anlayıcı (lotus/deneme_modu.py), hiçbir yapay zekâya gidilmez."""
    if anahtar_var_mi():
        return "gemini"
    return "groq" if config.GROQ_API_KEY else "deneme"


def deneme_secildi() -> bool:
    """İlk kurulumda "Şimdilik anahtarsız dene" seçildi mi (veri/hud.json)?"""
    import lotus.arayuz as arayuz_modulu
    if arayuz_modulu.HUD_AYAR is None:
        arayuz_modulu.HUD_AYAR = config.VERI / "hud.json"
    return bool(arayuz_modulu.hud_ayarlari().get("deneme_secildi"))


def tum_araclar(arayuz, hafiza, onay, hatirlat, sistem: Sistem, takil=None, musait=None, deprem_bildir=None,
                gorev_bildir=None):
    """Temel araçlar + yetenek modülleri. (araclar, servisler) döndürür; servisler: zamanlayici, takilma, uzun,
    deprem, guncelleme, gpu. takil(durum): Lotus'un kendiliğinden konuşma isteği; musait(): Lotus şu an boşta mı;
    deprem_bildir(metin): deprem bildirimini (aynı kuyruktan) sesli söyletir."""
    zamanlayici = Zamanlayici(hatirlat)
    notlar = Notlar()
    takilma = Takilma(takil or (lambda d: None), musait or (lambda: True))
    deprem = DepremTakip(deprem_bildir or (lambda m: None), musait or (lambda: True))
    guncelleme = Guncelleme()  # yeni sürüm bildirimi (bildir'i asistan() HUD'a bağlar)
    gpu_indirici = GpuIndirici()  # ⚙ NVIDIA hızlandırması (aktif cihazı asistan() Kulak'a bağlar)
    uzun = UzunHafiza(hafiza)
    unutma.bagla(uzun=uzun)  # unutma araçları günlük özetleri de temizleyebilsin
    def hud_gorunumu(kompakt: bool) -> str:
        """Lotus penceresini (HUD) küçük/kompakt görünüme ya da tam görünüme alır. Kompakt görünümde pencere
        ekranın sağ alt köşesinde, her zaman üstte duran küçük bir nilüfer olur.
        'küçül', 'kompakt moda geç', 'köşeye geç' → kompakt=True; 'büyü', 'normal/tam görünüm' → kompakt=False."""
        return arayuz.kompakt_yap(bool(kompakt))

    def hafiza_panelini_ac() -> str:
        """Ayarlardaki Hafıza panelini (bilgiler, tercihler, konuşma kayıtları, arama, silme) ekranda açar.
        'hafıza panelini aç', 'hafıza ayarlarını göster' gibi isteklerde kullan."""
        return arayuz.hafiza_paneli_ac()

    kisilik = Kisilik(arayuz)
    ek = ([hud_gorunumu, hafiza_panelini_ac] + ekran.araclar(onay, arayuz) + gorme.araclar(onay, arayuz) + kontrol.araclar()
          + sistem.araclar() + zamanlayici.araclar() + notlar.araclar() + spotify.araclar(onay) + kisilik.araclar()
          + Duygu(arayuz, kisilik.sakaya_acik, kisilik).araclar() + Ingilizce().araclar()
          + bakim.araclar(onay) + hesap.araclar() + takilma.araclar() + internet.araclar()
          + uzun.araclar(onay) + deprem.araclar() + guncelleme.araclar() + gpu_indirici.araclar()
          + link_kontrol.araclar(onay, arayuz) + dosya_islemleri.araclar(onay, arayuz)
          + tarayici.araclar(onay, arayuz) + vscode.araclar() + discord.araclar())
    araclar = araclari_olustur(hafiza, onay, ek)
    ada_gore = {f.__name__: f for f in araclar}
    araclar += gunluk.araclar(ada_gore["saat_ve_tarih"], ada_gore["hava_durumu"], zamanlayici, notlar)
    araclar = [dis_icerik.sar(f, onay) for f in araclar]  # dış içerik kapısı (sınıfı olmayan araç kurulamaz)
    son = {f.__name__: f for f in araclar}

    def plan_araclari(plan_onayi):
        """Çok adımlı görev (lotus/gorev.py): plan için araçların AYRI örnekleri. Onay kullananlar plan onayıyla
        yeniden kurulur; onay kullanmayanların ham hâli alınır. Hepsi plan onayıyla dış içerik kapısından geçer.
        Bu örnekler modele verilmez."""
        taze = (dosya_islemleri.araclar(plan_onayi, arayuz) + tarayici.araclar(plan_onayi, arayuz)
                + spotify.araclar(plan_onayi) + vscode.araclar() + discord.araclar())
        ortak = [inspect.unwrap(son[ad]) for ad in gorev.ORTAK_ARACLAR if ad in son]
        return {f.__name__: dis_icerik.sar(f, plan_onayi) for f in taze + ortak if f.__name__ in gorev.IZINLI}

    araclar += [dis_icerik.sar(f, onay) for f in gorev.araclar(
        onay, arayuz, plan_araclari, gorev_bildir or (lambda ozet: arayuz.bilgi(ozet)))]
    return araclar, SimpleNamespace(zamanlayici=zamanlayici, takilma=takilma, uzun=uzun, deprem=deprem,
                                    guncelleme=guncelleme, gpu=gpu_indirici)


def yonlendirici_kur(araclar, hafiza, gecmis, beyin, live=None, arayuz=None, komut_kaydi=None,
                     koruma=None) -> Yonlendirici:
    """Gemini Live → Gemini klasik → (GROQ_API_KEY varsa) Groq. araclar: komut_kaydi ile sarılmış araçlar.
    koruma: model emekliliği koruması (lotus/model_koruma.py); verilmezse kurulur ve açılış kontrolü arka planda
    başlar (kullanılan model kapanmışsa ilk sorudan önce fark edilsin)."""
    if koruma is None:
        koruma = model_koruma.kur(arayuz)
        koruma.baslangicta_uygula()  # daha önce geçilen model (veri/modeller.json; .env her zaman öncelikli)
        threading.Thread(target=koruma.acilis_kontrolu, daemon=True, name="model-kontrol").start()
    groq = GroqBeyin(araclar, hafiza, gecmis).sor if config.GROQ_API_KEY else None
    return Yonlendirici(live=live, klasik=beyin.sor_ham, groq=groq, bekleme=Bekleme(),
                        yedek_goster=getattr(arayuz, "yedek", None), bilgi=getattr(arayuz, "bilgi", None),
                        gemini_mesaji=hata_mesaji, komut_kaydi=komut_kaydi, koruma=koruma)


def groq_yonlendirici(araclar, hafiza, gecmis, arayuz=None, komut_kaydi=None, koruma=None) -> Yonlendirici:
    """Sadece Groq anahtarı varken: Groq tek beyin (Gemini hiç denenmez, Gemini istemcisi kurulmaz)."""
    if koruma is None:
        koruma = model_koruma.kur(arayuz)  # Gemini anahtarı yok: yalnız Groq modeli korunur
        koruma.baslangicta_uygula()
        threading.Thread(target=koruma.acilis_kontrolu, daemon=True, name="model-kontrol").start()
    return Yonlendirici(live=None, klasik=None, groq=GroqBeyin(araclar, hafiza, gecmis).sor, mod="groq",
                        bekleme=Bekleme(), yedek_goster=getattr(arayuz, "yedek", None),
                        bilgi=getattr(arayuz, "bilgi", None), gemini_mesaji=hata_mesaji, komut_kaydi=komut_kaydi,
                        koruma=koruma)


def link_istegi(istek, komut: str, araclar, gecmis, komut_kaydi=None) -> str:
    """Link/SMS kontrol isteği ana beyne (Gemini/Groq) gitmeden yerelde işlenir: içerik yapay zekâya yalnız maskeli
    metin analizi için, log'a ve geçmişe hiç gitmez. Söylenecek kısa cevabı döndürür."""
    if komut_kaydi is not None:
        komut_kaydi.basla()
    cevap = link_kontrol.yerel_istegi_isle(istek, komut, {f.__name__: f for f in araclar})
    gecmis.append(("Sen", link_kontrol.GIZLI_SEN))
    gecmis.append(("Lotus", link_kontrol.sonuc_kaydi(link_kontrol.son_seviye)))
    return cevap


def korumali_araclar(araclar):
    """İki kez çalışma koruması: bütün beyinler (Live, klasik, Groq) aynı sarılmış araçları kullanır."""
    kayit = KomutKaydi()
    return [kayit.sar(zaman.sureli(f)) for f in araclar], kayit


def gorev_ozeti_sozlu(ozet: str) -> str:
    """Beyin cevap veremezse görev özeti yapay zekâsız söylenir: model talimatı cümlesi atılır."""
    return str(ozet).split(" Bunu kullanıcıya kısaca söyle")[0].split(" Dosya adımları tek grupta.")[0]


def yazi_modu(sessiz: bool) -> None:
    arayuz = Arayuz()
    kalici.bildirici_ayarla(arayuz.bilgi)  # bozuk bulunup yedekten açılan dosyalar kullanıcıya söylenir
    agiz = Agiz(arayuz, sessiz=sessiz)
    hafiza = Hafiza()
    araclar, servis = tum_araclar(arayuz, hafiza, KonsolOnay(),
                                  lambda m: agiz.soyle(f"Hatırlatma: {m}"), Sistem(arayuz))
    servis.zamanlayici.basla()
    if internet.TCMB is not None:
        internet.TCMB.arka_planda_baslat()  # bugünün kurunu önceden indir: kur sorusu TCMB'yi beklemesin
    araclar, komut_kaydi = korumali_araclar(araclar)
    gecmis = []
    unutma.bagla(gecmis=gecmis)
    mod = beyin_modu()
    if mod == "gemini":
        yon = yonlendirici_kur(araclar, hafiza, gecmis, Beyin(araclar, hafiza), arayuz=arayuz,
                               komut_kaydi=komut_kaydi)
    elif mod == "groq":
        yon = groq_yonlendirici(araclar, hafiza, gecmis, arayuz=arayuz, komut_kaydi=komut_kaydi)
    else:
        yon = DenemeYonlendirici(araclar, komut_kaydi)
        arayuz.deneme(True)
    print("Yazı modu. Çıkmak için 'çık' yaz.\n")
    while True:
        try:
            metin = input("Sen: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not metin:
            continue
        if metin.lower() in ("çık", "cik", "exit", "q") or kapanis_mi(metin):
            break
        durum.kullanici_sozu = metin
        gorme.surdur()
        if gorme.kapat_istegi_mi(metin) and gorme.kapat("kullanici"):
            agiz.soyle(KAMERA_KAPANDI)
            continue
        istek = link_kontrol.istek_mi(metin)
        if istek:
            agiz.soyle(link_istegi(istek, metin, araclar, gecmis, komut_kaydi))
            continue
        sonuc = yon.calistir(metin)
        if sonuc.yol in ("groq", "hata"):
            gorme.ulasilamadi()
        cevap = sonuc.cevap
        # düz liste (diske yazılmaz): dış içerik turunun cevabı işaretli, sistem metnine bağlam olmaz
        gecmis += [("Sen", metin), Satir("Lotus", cevap, dis_icerik.kayit_kirli())]
        duygu.cevap_verildi(cevap)
        if cevap:
            agiz.soyle(cevap)


def asistan(arayuz: HudArayuz, api: Api, pencere, arka_plan: bool) -> None:
    """HUD açıkken arka planda çalışan ana döngü."""
    from lotus.kulak import Kulak, uyandirma_ayikla

    arayuz.hazir.wait(15)
    if beyin_modu() == "deneme" and not deneme_secildi():
        # İlk açılış: HUD'da kurulum ekranı. Anahtar kaydedilene ya da "Şimdilik anahtarsız dene" seçilene kadar bekle.
        from lotus import kurulum
        api._kurulum_bitti = threading.Event()
        arayuz._js(f"lotus.kurulum('ilk', {json.dumps(kurulum.bilgi())})")
        api._kurulum_bitti.wait()
        time.sleep(1.2)  # "Lotus başlatılıyor…" mesajı okunsun
        arayuz._js("lotus.kurulumKapat()")
    from lotus import kartlar, surum
    arayuz._js(f"lotus.hakkinda({json.dumps(f'{surum.AD} {surum.SURUM} · Geliştirici: {surum.GELISTIRICI}')})")
    kartlar.bagla(arayuz.kart)
    if arayuz.kayitli_kompakt():
        arayuz.kompakt_yap(True)
    gecmis = KayitliGecmis()  # her satır veri/konusmalar altına da yazılır
    unutma.bagla(gecmis=gecmis)  # "son söylediğimi unut" oturumun bellekteki geçmişinden de silsin

    def guncelleme_bildir(sonuc, sesli: bool) -> None:
        """Yeni sürüm: HUD kartı; sesliyse kısa cümle kuyruğa (yapay zekâ kullanılmaz, Gemini kotası harcanmaz)."""
        from lotus import guncelleme
        kartlar.goster("guncelleme", etiket=sonuc.etiket, surum=sonuc.surum, ozet=sonuc.ozet)
        if sesli:
            api._kuyruk.put(("guncelleme", guncelleme.SOZLU_BILDIRIM))
    hatirlat = lambda mesaj: api._kuyruk.put(("hatirlatma", mesaj))
    canli = None
    try:
        arayuz.durum("baslatiliyor")
        kalici.bildirici_ayarla(arayuz.bilgi)  # bozuk bulunup yedekten açılan dosyalar HUD'da söylenir
        agiz = Agiz(arayuz)
        hafiza = Hafiza()
        onay = Onay(arayuz)
        api._onay = onay

        def yarim_kopyalar() -> None:
            """Önceki oturumda Lotus kopyalarken kapandıysa: yarım kopya kutuya atılır ve kullanıcıya söylenir."""
            from lotus import dosya_islemleri
            try:
                for m in dosya_islemleri.yarim_kalanlari_denetle():
                    arayuz.mesaj("Lotus", m)
            except Exception:  # noqa: BLE001
                logging.exception("Yarım kopya denetimi yapılamadı")
        threading.Thread(target=yarim_kopyalar, daemon=True, name="yarim-kopya").start()
        def oyun_degisti(acik: bool) -> None:
            if acik:
                gorme.kapat("oyun")  # oyun moduna geçilince açık kamera hemen kapanır
                pencere.minimize()
        sistem = Sistem(arayuz, oyun_degisti=oyun_degisti)
        musait = lambda: not (agiz.konusuyor.is_set() or onay.bekliyor
                              or (canli is not None and canli.hoparlor.caliyor))
        araclar, servis = tum_araclar(
            arayuz, hafiza, onay, hatirlat, sistem,
            takil=lambda d: api._kuyruk.put(("takilma", d)), musait=lambda: musait(),
            deprem_bildir=lambda m: api._kuyruk.put(("deprem", m)),
            gorev_bildir=lambda ozet: api._kuyruk.put(("gorev", ozet)))
        araclar, komut_kaydi = korumali_araclar(araclar)
        kulak = Kulak(agiz, arayuz)
        api._kulak = kulak
        servis.gpu.aktif = lambda: (kulak.cihazlar.get(config.WHISPER_MODEL, "cpu"),
                                    kulak.cihaz_nedenleri.get(config.WHISPER_MODEL, ""))
        api._gpu = servis.gpu
        # Canlı altyazı: odadaki her konuşma değil, sadece "Lotus" geçen ya da Lotus'un dinlediği konuşma
        kulak.ara_metin = lambda m: (arayuz.altyazi("sen", m)
                                     if takipte() or uyandirma_ayikla(m, tolerans=2) is not None
                                     else None)
        kulak.altyazi_genis = lambda: takipte()  # Lotus dinliyorken altyazı tam pencereyle

        def beyinleri_kur(mod: str):
            """(canli, yon) — mod: beyin_modu(). Deneme ve sadece Groq modunda Gemini istemcisi hiç kurulmaz."""
            if mod == "deneme":
                return None, DenemeYonlendirici(araclar, komut_kaydi)
            if mod == "groq":
                return None, groq_yonlendirici(araclar, hafiza, gecmis, arayuz=arayuz, komut_kaydi=komut_kaydi)
            c = None
            if config.MOD == "live":
                from lotus.canli import Canli
                c = Canli(arayuz, kulak, araclar, hafiza, gecmis, onay=onay, yeni_komut=komut_kaydi.basla)
            y = yonlendirici_kur(araclar, hafiza, gecmis, Beyin(araclar, hafiza, gecmis), arayuz=arayuz,
                                 komut_kaydi=komut_kaydi, live=(lambda ilk: c.sohbet(ilk, yazili_al)) if c else None)
            return c, y

        mod = beyin_modu()
        canli, yon = beyinleri_kur(mod)
        api._mod = mod
        arayuz.deneme(mod == "deneme")
        kulak.basla()
        sistem.basla()
        servis.zamanlayici.basla()
        if internet.TCMB is not None:
            internet.TCMB.arka_planda_baslat()  # bugünün kurunu önceden indir: kur sorusu TCMB'yi beklemesin
        if mod != "deneme":
            servis.takilma.basla()  # deneme modunda kendiliğinden takılma yok (yapay zekâ gerekir)
        servis.uzun.basla()
        servis.deprem.basla()
        servis.guncelleme.bildir = guncelleme_bildir
        api._guncelleme = servis.guncelleme
        servis.guncelleme.basla()  # ~30 sn sonra, sonra en fazla günde 1 kez (ayarda kapalıysa hiç istek yok)
    except Exception as e:
        logging.exception("Başlatma hatası")
        arayuz.durum("hata")
        arayuz.bilgi(f"Başlatılamadı: {e}")
        return

    def konusuyor_mu() -> bool:
        return agiz.konusuyor.is_set() or (canli is not None and canli.hoparlor.caliyor)

    def sus() -> None:
        agiz.sustur()
        if canli is not None:
            canli.sus()

    api._sus = sus
    gorme.konusuyor_mu = lambda: konusuyor_mu() or onay.bekliyor  # Lotus konuşurken duraklama sayacı işlemez

    def kisayol() -> None:
        if gorev.durdur():  # çok adımlı görev çalışıyorsa Ctrl+Alt+L önce onu (adımlar arasında) keser
            if konusuyor_mu():
                sus()
            return
        if konusuyor_mu():
            sus()
        else:
            api._kuyruk.put(("dinle",))

    try:
        import keyboard
        keyboard.add_hotkey(config.KISAYOL, kisayol)
    except Exception:
        logging.exception("Kısayol tuşu kaydedilemedi")

    def yazili_al():
        try:
            return api._kuyruk.get_nowait()
        except queue.Empty:
            return None

    def on_baglan() -> None:
        """Uyandırma duyuldu: komut Live'a gidecekse oturumu yazıya dökmeyle paralel açmaya başla."""
        if canli is not None and yon.live_denenecek():
            canli.on_baglan(yazili_al)

    def on_iptal() -> None:
        """Komut Live'a gitmeyecek (uyandırma yanlış, sadece "Lotus", kapanış...): oturum sessizce kapansın."""
        if canli is not None:
            canli.on_iptal()

    if canli is not None:
        kulak.uyandirma_duyuldu = on_baglan  # canlı altyazı "Lotus"u konuşma sürerken yakalarsa

    def isle(komut) -> str:
        """Komutu yönlendiriciden geçirir (Live → Gemini klasik → Groq). Live dışındaki cevaplar Edge sesiyle
        söylenir. Kullanılan yolu döndürür: "live", "klasik", "groq", "hata" ya da "yok"."""
        if isinstance(komut, tuple) and komut[0] == "guncelleme":
            # yeni sürüm cümlesi aynen söylenir (yapay zekâ yok); bu arada oyun moduna girildiyse söylenmez
            from lotus import guncelleme
            if komut[1] and guncelleme.varsayilan_sesli_olabilir():
                agiz.soyle(komut[1])
            return "yok"
        if isinstance(komut, tuple):
            if komut[0] == "hatirlatma" and not canli:
                agiz.soyle(f"Hatırlatma: {komut[1]}")
                return "yok"
            if api._mod == "deneme":  # yapay zekâ yok: deprem bildirimi aynen söylenir, takılma yapılmaz
                if komut[0] == "deprem" and komut[1]:
                    agiz.soyle(komut[1])
                return "yok"
            metin, kullanici = sistem_mesaji(komut), None
            durum.kullanici_sozu = None  # Lotus'un kendi turu: kamera/ekran araçları bakmaz
            if not metin or (komut[0] == "takilma" and (durum.gemini_beklemede() or gorme.etkin() is not None)):
                return "yok"  # kendiliğinden takılmalar yedek beynin kotasını harcamasın; kamera açıkken de yapılmaz
        else:
            if gorev.calisiyor() and gorev.dur_istegi_mi(komut) and gorev.durdur():
                agiz.soyle("Tamam, görevi durduruyorum; çalışan adım bitince duracak.")
                return "yok"
            metin, kullanici = komut or SADECE_AD, komut
            durum.kullanici_sozu = komut or ""
            gorme.surdur()  # duraklatılmış kamera gönderimi sürer
            if gorme.kapat_istegi_mi(komut) and gorme.kapat("kullanici"):
                agiz.soyle(KAMERA_KAPANDI)  # yapay zekâyı beklemeden
                return "yok"
            istek = link_kontrol.istek_mi(komut)
            if istek:  # link/SMS kontrolü: içerik ana beyne gitmez (lotus/yetenekler/link_kontrol.py)
                arayuz.durum("dusunuyor")
                cevap = link_istegi(istek, komut, araclar, gecmis, komut_kaydi)
                agiz.soyle(cevap)
                gorme.etkinlik()
                return "yerel"
            if canli and kullanici:
                gecmis.append(("Sen", kullanici))  # Live kendi cevabını geçmişe yazar
        arayuz.durum("dusunuyor")
        sonuc = yon.calistir(metin)
        if sonuc.yol == "live":
            return "live"
        if sonuc.yol in ("groq", "hata"):
            gorme.ulasilamadi()  # kamera açık kalır; HUD'da "Gemini'ye ulaşılamıyor" yazar
        elif sonuc.yol == "klasik" and gorme.etkin() is not None:
            gorme.etkin().canli = False  # bundan sonra kare yalnız soruyla gider (Live yeniden açılınca True olur)
        cevap = sonuc.cevap
        if sonuc.yol == "deneme" and not cevap:  # "sus": hiçbir şey söyleme
            sus()
            return "deneme"
        if sonuc.yol == "hata" and isinstance(komut, tuple):
            if komut[0] not in ("hatirlatma", "deprem", "gorev"):
                return "yok"  # kullanıcı bir şey sormadı: kendiliğinden hata mesajı söyleme
            cevap = {"hatirlatma": f"Hatırlatma: {komut[1]}",
                     "gorev": gorev_ozeti_sozlu(komut[1])}.get(komut[0], komut[1])  # bilgi yine söylensin
        if kullanici and not canli:
            gecmis.append(("Sen", kullanici))
        gecmis.append(("Lotus", cevap))
        duygu.cevap_verildi(cevap)
        agiz.soyle(cevap)
        gorme.etkinlik()
        return sonuc.yol

    def kapat() -> None:
        gorme.kapat("lotus", bekle=1.0)  # açık kamera varsa bırakılsın
        arayuz.kapanis_basladi()  # yok edilen pencereye komut gitmesin
        pencere.destroy()

    # Bu ana kadar "Lotus" demeden konuşulabilir. SADECE_ISIMLE'de tek cümlelik istisna, değilse sohbet süresi.
    takip_bitis = 0.0

    def takipte() -> bool:
        """Adı söylenmeden konuşulabilir mi: takip süresi içinde ya da kamera açıkken (duraklatılmışken ve görüntü
        yokken de: "beni görebiliyor musun?" gibi sözler elenmesin). Kamera açıkken ön kontrol yerine yalnız açık
        gürültü elenir: Silero konuşma yok derse ya da Whisper boş/uydurma metin verirse hiçbir şey gönderilmez."""
        return time.time() < takip_bitis or gorme.etkin() is not None

    def cevap_sonrasi_takip(sadece_ad: bool, live: bool = False) -> float:
        if not config.SADECE_ISIMLE:
            return 0.0 if live else time.time() + config.TAKIP_SURESI  # canlı mod takibi kendi yapar
        son_lotus = next((m for k, m in reversed(gecmis) if k == "Lotus"), "")
        if sadece_ad or son_lotus.rstrip().endswith("?"):
            return time.time() + config.ISTISNA_SURESI  # "Efendim?" ya da Lotus soru sordu
        return 0.0

    def bekleme_durumu() -> str:
        if kulak.susturuldu:
            return "sessiz"
        return "dinliyor" if takipte() else "bekliyor"

    def kontrol_():
        d = bekleme_durumu()
        if d != arayuz.mevcut and arayuz.mevcut in ("dinliyor", "bekliyor", "sessiz"):
            arayuz.durum(d)
        if canli is not None and gorme.surdurulecek():
            return ("kamera_surdur",)  # kamera açık ama Live sohbeti koptu: yeniden bağlan
        return yazili_al()

    def live_bitti(sadece_ad: bool) -> bool:
        """Live sohbeti bitti. Lotus kapanacaksa True."""
        nonlocal takip_bitis
        if canli.kapat_istendi:
            kapat()
            return True
        takip_bitis = 0.0 if canli.sus_istendi else cevap_sonrasi_takip(sadece_ad=sadece_ad, live=True)
        # Kamera açıkken kuyrukta bekleyen söz atılmaz: kopmada yeni oturuma, duraklamada yerel dinleyiciye gider
        # (Lotus konuşurken duyulanları canli.py zaten atar).
        kamera = gorme.etkin()
        koptu = kamera is not None and kamera.canli and kamera.gonderilebilir
        if not koptu and (kamera is None or canli.sus_istendi or time.time() - canli.hoparlor.son_ses < 1.0):
            agiz.son_bitis = time.time()  # kendi sesinin yankısını uyandırma sanmasın
            kulak._bosalt()
        return False

    arayuz.durum("bekliyor")
    arayuz.bilgi(f"“Lotus” diye seslen ya da {config.KISAYOL.upper()}"
                 + (" · Canlı mod" if canli else " · Deneme modu" if mod == "deneme" else ""))
    if not canli and not arka_plan:
        agiz.soyle("Lotus çevrimiçi.")

    while True:
        try:
            arayuz.durum(bekleme_durumu())
            tur, veri = kulak.konusma_bekle(kontrol_)
            komut = None
            if tur == "yazi":
                if veri == ("dinle",):  # kısayol tuşu: "Lotus" demeden dinle
                    takip_bitis = time.time() + config.ISTISNA_SURESI
                    arayuz.durum("dinliyor")
                    agiz.bip()
                    continue
                if veri == ("kamera_surdur",):
                    if canli.kamera_surdur(yazili_al) and live_bitti(sadece_ad=False):
                        return
                    continue
                if veri == ("anahtar_eklendi",):  # ⚙ ayarlarından anahtar eklendi: yeniden başlatmadan geç
                    yeni = beyin_modu()
                    if yeni != mod:
                        arayuz.yedek(False)  # eski "Beyin: Groq" rozeti kalmasın; yeni yönlendirici gerekirse açar
                        try:
                            canli_, yon_ = beyinleri_kur(yeni)
                        except Exception:
                            logging.exception("Normal moda geçilemedi")
                            arayuz.bilgi("Yeni anahtarla başlatılamadı; Lotus'u yeniden başlat.")
                            continue
                        canli, yon = canli_, yon_
                        if canli is not None:
                            kulak.uyandirma_duyuldu = on_baglan
                        if mod == "deneme":
                            servis.takilma.basla()
                        mod = api._mod = yeni
                        arayuz.deneme(False)
                        arayuz.bilgi(f"“Lotus” diye seslen ya da {config.KISAYOL.upper()}"
                                     + (" · Canlı mod" if canli else ""))
                        agiz.soyle("Anahtar eklendi. Artık her şeyi sorabilirsin.")
                    continue
                zaman.basla(kaynak="yazi" if isinstance(veri, str) else str(veri[0]))
                komut = veri
                if isinstance(veri, str):
                    arayuz.mesaj("Sen", veri)
            else:
                bitis = getattr(kulak, "konusma_bitisi", None)
                zaman.basla(bitis, kaynak="ses", ses_ms=round(len(veri) / 16))
                zaman.isaret("konusma_bitti", bitis)
                zaman.isaret("sessizlik", getattr(kulak, "sessizlik_zamani", None))
                serbest = takipte()
                if gorme.etkin() is not None and not kulak.konusma_var_mi(veri):
                    zaman.iptal()  # ses var ama konuşma yok (klavye, kapı): duraklama sürer, hiçbir şey gönderilmez
                    on_iptal()
                    continue
                if serbest:
                    pass
                elif getattr(kulak, "altyazi_lotus", False):
                    zaman.bilgi(on_kontrol="altyazi")  # canlı altyazı "Lotus"u zaten duydu: ön kontrol gereksiz
                elif not kulak.uyandirma_var_mi(veri):  # hızlı ön kontrol (küçük model)
                    zaman.iptal()  # uyandırma yok: tur sayılmaz
                    on_iptal()
                    arayuz.altyazi("", "")
                    continue
                else:
                    zaman.isaret("on_kontrol")
                on_baglan()  # Live oturumu yazıya dökmeyle paralel açılsın (yanlış çıkarsa sessizce kapanır)
                arayuz.durum("anliyor")
                metin = kulak.yaziya_dok(veri)
                zaman.isaret("yazi")
                if not metin:
                    zaman.iptal()
                    on_iptal()
                    arayuz.altyazi("", "")
                    continue
                komut = uyandirma_ayikla(metin)
                arayuz.altyazi("sen", metin) if komut is not None or serbest else arayuz.altyazi("", "")
                if komut is None:
                    if not serbest:
                        zaman.iptal()
                        on_iptal()  # asıl model "Lotus"u bulamadı: Gemini'ye hiçbir şey gönderilmez
                        print(f"  (duyuldu, uyandırma yok: {len(metin)} karakter)")  # Lotus'a söylenmeyen söz log'a yazılmaz
                        continue
                    komut = metin
                    if config.SADECE_ISIMLE:
                        takip_bitis = 0.0  # istisna tek seferlik
                if komut:
                    arayuz.mesaj("Sen", komut)

            if isinstance(komut, str) and kapanis_mi(komut):
                on_iptal()
                agiz.soyle("Görüşmek üzere.")
                kapat()
                return

            if komut == "":
                zaman.iptal()
                on_iptal()
                # Sadece "Lotus" dendi (ya da "Lotus" ile komut arasında duraksandı). "Efendim?" demek
                # kullanıcının devam eden cümlesinin üstüne biner ve o cümle kaybolur; bip çalıp dinle.
                takip_bitis = time.time() + config.ISTISNA_SURESI
                arayuz.durum("dinliyor")
                agiz.bip()
                continue

            yol = isle(komut)
            on_iptal()  # komut Live'a gitmediyse (klasik/Groq/bekleme) açık kalan oturum kapansın
            zaman.bitir(yol=yol)  # Live turunu canli.py zaten bitirdi; diğerlerinde cevap burada bitti
            if yol == "yok":
                continue
            if yol == "live":
                if live_bitti(sadece_ad=not komut):
                    return
                continue
            # Komut işlenirken (klasik/Groq/deneme, onay beklemesi dahil) biriken ses bayattır: Lotus'un kendi sesi ya
            # da dakikalar önceki konuşma sonradan komut sanılmasın
            kulak._bosalt()
            takip_bitis = cevap_sonrasi_takip(sadece_ad=False)
        except Exception as e:
            logging.exception("Döngü hatası")
            arayuz.bilgi(f"Hata: {e}")
            time.sleep(1)


def hud_modu(arka_plan: bool) -> None:
    import webview

    # Hiç anahtar yoksa (ve deneme modu seçilmediyse) pencere yine açılır; asistan() önce kurulum ekranını gösterir.
    if arka_plan and beyin_modu() == "deneme" and not deneme_secildi():
        arka_plan = False  # kurulum ekranı görünsün

    import lotus.arayuz as arayuz_modulu
    arayuz_modulu.HUD_AYAR = config.VERI / "hud.json"
    arayuz = HudArayuz()
    api = Api()
    api._arayuz = arayuz
    pencere = webview.create_window(
        "Lotus", url=str(config.KAYNAK / "ui" / "index.html"), js_api=api,
        width=440, height=700, min_size=(240, 290), frameless=True, easy_drag=False,  # küçük: kompakt mod
        background_color="#04070b", minimized=arka_plan,
    )
    arayuz.pencere = pencere
    api._pencere = pencere
    pencere.events.loaded += lambda: arayuz.hazir.set()
    pencere.events.closing += arayuz.kapanis_basladi  # Alt+F4 / görev çubuğundan kapatma da
    webview.start(asistan, (arayuz, api, pencere, arka_plan))


def main() -> int:
    args = sys.argv[1:]
    from lotus import gpu_indir
    gpu_indir.acilis()  # ⚙'den indirilmiş NVIDIA DLL'leri: bekleyen kaldırma ya da DLL klasörünü ekleme
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lotus.Asistan")
    except Exception:
        pass
    if "--yazi" in args:
        if beyin_modu() == "deneme":
            print("API anahtarı yok: deneme modu (sadece yerel komutlar). Anahtarı HUD'da ⚙ Ayarlar'dan ekleyebilirsin.")
        yazi_modu(sessiz="--sessiz" in args)
    else:
        # aynı anda iki Lotus açılmasın. "--yeniden": ayarlar değişti, eski pencerenin kapanmasını bekle.
        k32 = ctypes.windll.kernel32
        bitis = time.time() + (10 if "--yeniden" in args else 0)
        while True:
            tutamac = k32.CreateMutexW(None, False, "Lotus.Asistan.Tek")
            if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS değil: tek Lotus biziz
                break
            k32.CloseHandle(tutamac)
            if time.time() > bitis:
                return 0
            time.sleep(0.3)
        hud_modu(arka_plan="--arka-plan" in args)
    return 0


def kapanirken() -> None:
    """os._exit atexit'i çalıştırmaz: ⚙ › Hafıza'da "Geri al" süresi dolmamış işlemler burada uygulanır."""
    try:
        from lotus import hafiza_paneli
        hafiza_paneli.bekleyenleri_uygula()
    except Exception:
        logging.exception("Bekleyen hafıza işlemleri uygulanamadı")


if __name__ == "__main__":
    try:
        code = main()
    finally:
        kapanirken()
    os._exit(code)  # mikrofon/arka plan iş parçacıkları açık kalmasın
