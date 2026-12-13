"""Model emekliliği koruması: Google ya da Groq, Lotus'un kullandığı bir modeli kapatınca Lotus susmasın,
kendiliğinden yeni bir modele geçsin. Kullanıcının bir şey yapması gerekmez.

Kapsam (tür -> ayar): "live" -> LIVE_MODEL, "klasik" -> GEMINI_MODEL (özet ve arama da bunu kullanır),
"groq" -> GROQ_MODEL.

Akış:
1. Bir istek "model bulunamadı / desteklenmiyor / kaldırıldı" hatası verirse (model_yok_hatasi_mi; kota, ağ ve
   anahtar hatalarından ayrı), o istek mevcut yedek akışıyla sürer (Live -> klasik -> Groq) ve arka planda yeni
   model aranır.
2. Adaylar sağlayıcının model listesinden gelir (Gemini models.list: supportedGenerationMethods; Groq
   /openai/v1/models). Sıra: kapanan modelle aynı aileden en yeni kararlı sürüm, sonra aynı türden en yeni kararlı
   model (adı kapanana en çok benzeyen önce), deneme modelleri (preview, exp...) en sonda.
3. Her aday önce kısa bir deneme isteğiyle doğrulanır (araç çağırma dahil); geçen ilk aday kullanılır.
   Live'da ses (ör. Zephyr) yeni modelde yoksa varsayılan sese düşülür.
4. Seçim veri/modeller.json'a yazılır; .env'e dokunulmaz. Kayıt sadece ayardaki model kapanan modelin kendisiyse
   kullanılır: kullanıcı .env'de modeli değiştirirse her zaman onun seçimi geçerlidir.
5. Kullanıcıya HUD'da bir kez söylenir; logda kayıt kalır.
6. Uygun model bulunamazsa o tür bir gün boyunca hiç denenmez (yedek akış sürer), sonra yeniden bakılır.
7. Açılışta (arka planda) liste alınır; kullanılan model listede yoksa önce doğrulanır, gerçekten kapanmışsa
   kullanıcı ilk soruyu sormadan değiştirilir.

Hata biçimleri (resmî doküman, 2026-12):
- Gemini REST: 404 "model_not_found" / NOT_FOUND ("The specified model was not found"); kota 429, anahtar 401/403.
- Gemini Live: WebSocket kapanış kodu 1008 ("unsupported model/region"); ama 1008 anahtar hatası ve hareketsizlik
  kapanışı için de kullanılır, bu yüzden 1008'de ayrıca mesaj metnine bakılır. Kota 1011.
- Groq: {"error": {"message", "type"}}; 404 "resource could not be found"; kapatılan modeller "return errors"
  (kod belirtilmemiş): mesaj metnine bakılır (does not exist / decommissioned / not supported).
"""
import json
import logging
import re
import threading
import time
from pathlib import Path

TURLER = {"live": "LIVE_MODEL", "klasik": "GEMINI_MODEL", "groq": "GROQ_MODEL"}
TUR_ADI = {"live": "canlı sohbet", "klasik": "Gemini", "groq": "yedek beyin (Groq)"}
YENIDEN_BAKMA = 24 * 3600   # uygun model bulunamazsa bu kadar sn sonra yeniden bakılır
AZAMI_DENEME = 5            # en fazla bu kadar aday doğrulanır (her biri küçük bir istek)
DENEME_ISARETLERI = {"preview", "exp", "experimental", "beta", "alpha", "test", "dev"}

# Model listesindeki ama sohbet için uygun olmayan modeller (ses üretimi, görüntü, gömme...)
KLASIK_DISI = ("tts", "image", "embedding", "aqa", "imagen", "veo", "native-audio", "live", "robotics",
               "computer-use", "gemma", "lyria", "learnlm", "deep-research", "banana", "transcribe", "antigravity",
               "decision", "genie")
LIVE_DISI = ("transcribe", "translate", "robotics", "lyria", "music")
GROQ_DISI = ("whisper", "guard", "tts", "playai", "orpheus", "compound", "distil")

_MODEL_KALIBI = re.compile(
    r"(not found|is not found|was not found|does not exist|do not have access to (it|the model)|not supported|"
    r"unsupported model|is not available|deprecated|decommissioned|no longer (available|supported|accessible)|"
    r"has been (shut ?down|retired|removed)|model_not_found|model_decommissioned)", re.I)
_SES_KALIBI = re.compile(r"voice", re.I)

log = logging.getLogger("lotus.model")


# ---------------------------------------------------------------- 1) hata ayrımı


def _kod(e) -> int | None:
    rcvd = getattr(e, "rcvd", None)  # websockets.ConnectionClosed (Live, google-genai sarmadıysa)
    if rcvd is not None and isinstance(getattr(rcvd, "code", None), int):
        return rcvd.code
    for ad in ("code", "status_code"):
        k = getattr(e, ad, None)
        if isinstance(k, int):
            return k
    return None


def _metin(e) -> str:
    parcalar = [str(e)]
    for ad in ("message", "status", "details"):
        v = getattr(e, ad, None)
        if v:
            parcalar.append(str(v))
    rcvd = getattr(e, "rcvd", None)
    if rcvd is not None and getattr(rcvd, "reason", None):
        parcalar.append(str(rcvd.reason))
    return " ".join(parcalar)


def model_yok_hatasi_mi(e: BaseException) -> bool:
    """Model bulunamadı / desteklenmiyor / kaldırıldı mı? Kota, ağ ve anahtar hataları asla buraya girmez."""
    tur = getattr(e, "tur", None)  # yedek.YedekHatasi
    if tur is not None:
        if tur == "model":
            return True
        if tur in ("kota", "ag", "anahtar", "boyut"):
            return False
    kod = _kod(e)
    metin = _metin(e)
    if kod in (429, 401, 403, 1011) or re.search(r"RESOURCE_EXHAUSTED|QUOTA|RATE.?LIMIT|API.?KEY|PERMISSION|"
                                                 r"UNAUTHENTICATED", metin, re.I):
        return False
    if kod == 404 or re.search(r"\bNOT_FOUND\b|model_not_found", metin):
        return True
    if kod in (400, 1007, 1008) or kod is None:
        # kodsuz/genel hatalarda "model" kelimesi de aranır (ör. bir aracın "file not found" hatası sayılmasın)
        return (bool(_MODEL_KALIBI.search(metin)) and bool(re.search(r"\bmodels?\b|models/", metin, re.I))
                and not _SES_KALIBI.search(metin))
    return False


def ses_hatasi_mi(e: BaseException) -> bool:
    """Live: seçilen ses (ör. Zephyr) bu modelde yok."""
    return _kod(e) in (400, 1007, 1008, None) and bool(_SES_KALIBI.search(_metin(e))) and \
        bool(re.search(r"unsupported|invalid|not (found|supported|available)", _metin(e), re.I))


# ---------------------------------------------------------------- 2) aday seçimi


def ayristir(ad: str) -> dict:
    """Model adını aile, sürüm ve deneme işaretine ayırır.
    gemini-3.5-flash-lite -> aile gemini-flash-lite, surum (3, 5); llama-3.3-70b-versatile -> llama-70b-versatile."""
    tam = ad.lower().removeprefix("models/")
    sahip, _, kisa = tam.rpartition("/")
    aile, surum, ek, deneme, takma_ad = [], [], [], False, False
    for i, p in enumerate(kisa.split("-")):
        if p in DENEME_ISARETLERI:
            deneme = True
            continue
        if p == "latest":  # takma ad: ailenin her zaman en yeni sürümünü gösterir
            takma_ad = True
            continue
        if re.fullmatch(r"\d+(\.\d+)*", p):
            (ek if surum else surum).extend(int(x) for x in p.split("."))
            continue
        m = re.fullmatch(r"([a-z]+)(\d+(?:\.\d+)*)", p)
        if i == 0 and m and not surum:  # qwen3, llama3
            aile.append(m.group(1))
            surum.extend(int(x) for x in m.group(2).split("."))
            continue
        aile.append(p)
    return {"ad": ad, "sahip": sahip, "aile": "-".join(aile), "parcalar": set(aile), "surum": tuple(surum),
            "ek": tuple(ek), "deneme": deneme, "takma_ad": takma_ad}


def _ters(v: tuple, uzunluk: int = 4) -> tuple:
    v = tuple(v[:uzunluk]) + (0,) * (uzunluk - len(v[:uzunluk]))
    return tuple(-x for x in v)


def uygun_mu(tur: str, model: dict) -> bool:
    ad = model["ad"].lower()
    yontemler = set(model.get("yontemler") or [])
    if model.get("aktif") is False:
        return False
    if tur == "live":
        return "bidiGenerateContent" in yontemler and not any(k in ad for k in LIVE_DISI)
    if tur == "klasik":
        return "generateContent" in yontemler and not any(k in ad for k in KLASIK_DISI)
    return not any(k in ad for k in GROQ_DISI)


def adaylari_sirala(tur: str, eski: str, modeller: list, haric=()) -> list:
    """Uygun modeller, denenecek sırayla. modeller: [{"ad", "yontemler"?, "aktif"?}].
    Gruplar: 0 aynı aileden daha yeni kararlı sürüm, 1 ailenin -latest takma adı, 2 başka aileden kararlı model
    (kapanana en çok benzeyen, sonra en yeni), 3 aynı aileden daha eski sürüm (o da yakında kapanabilir),
    4-5 deneme modelleri (preview, exp...). Grup içinde en yeni sürüm önce."""
    e = ayristir(eski)
    haric = {h.lower().removeprefix("models/") for h in (*haric, eski)}
    sirali = []
    for m in modeller:
        ad = m["ad"].removeprefix("models/")
        if ad.lower() in haric or not uygun_mu(tur, m):
            continue
        a = ayristir(ad)
        ayni_aile = a["aile"] == e["aile"] and a["sahip"] == e["sahip"]
        if a["deneme"]:
            grup = 4 if ayni_aile else 5
        elif not ayni_aile:
            grup = 2
        elif a["takma_ad"]:
            grup = 1
        else:
            grup = 0 if _ters(a["surum"]) <= _ters(e["surum"]) else 3
        benzerlik = len(a["parcalar"] & e["parcalar"]) + (a["sahip"] == e["sahip"] and bool(e["sahip"]))
        sirali.append(((grup, -benzerlik, _ters(a["surum"]), _ters(a["ek"]), len(ad), ad), ad))
    return [ad for _, ad in sorted(sirali)]


# ---------------------------------------------------------------- 3-7) koruma


class ModelKoruma:
    """listele[tur]() -> [{"ad", "yontemler"?, "aktif"?}] (live ve klasik aynı listeyi kullanabilir).
    dogrula[tur](model, ses) -> kullanılacak ses ("" = varsayılan); olmazsa hata fırlatır.
    uygula(tur, model, ses): config'e uygular. bilgi(mesaj): HUD. Hepsi testlerde sahte."""

    def __init__(self, dosya: Path, ayarlar: dict, listele: dict, dogrula: dict, uygula=None, bilgi=None,
                 ses: str = "", saat=None):
        self.dosya = Path(dosya)
        self.ayarlar = {t: (m or "").strip() for t, m in ayarlar.items() if (m or "").strip()}
        self.ayar_ses = ses
        self.listele, self.dogrula = listele, dogrula
        self._uygula = uygula or (lambda tur, model, ses: None)
        self._bilgi = bilgi or (lambda m: None)
        self._saat = saat or time.time
        self._kilit = threading.Lock()
        self._calisan: set = set()
        self.kayit = self._oku()

    # ---- kayıt
    def _oku(self) -> dict:
        try:
            veri = json.loads(self.dosya.read_text(encoding="utf-8"))
            return veri if isinstance(veri, dict) else {}
        except (OSError, ValueError):
            return {}

    def _yaz(self) -> None:
        try:
            self.dosya.parent.mkdir(parents=True, exist_ok=True)
            gecici = self.dosya.with_suffix(".tmp")
            gecici.write_text(json.dumps(self.kayit, ensure_ascii=False, indent=1), encoding="utf-8")
            gecici.replace(self.dosya)
        except OSError as e:
            log.warning("Model seçimi kaydedilemedi: %s", type(e).__name__)

    def _gecerli_kayit(self, tur: str) -> dict | None:
        """Kayıt sadece ayardaki model kapanan modelin kendisiyse geçerli (.env her zaman öncelikli)."""
        k = (self.kayit.get("secim") or {}).get(tur)
        if k and self.ayarlar.get(tur) and k.get("eski") == self.ayarlar[tur] and k.get("model"):
            return k
        return None

    # ---- dışarıya
    def etkin(self, tur: str) -> str:
        k = self._gecerli_kayit(tur)
        return k["model"] if k else self.ayarlar.get(tur, "")

    def etkin_ses(self) -> str:
        k = self._gecerli_kayit("live")
        return k.get("ses", self.ayar_ses) if k else self.ayar_ses

    def baslangicta_uygula(self) -> None:
        """Açılışta (modeller kurulmadan önce): kayıtlı geçişleri config'e uygular. Ağ kullanmaz."""
        for tur in self.ayarlar:
            if self._gecerli_kayit(tur):
                self._uygula(tur, self.etkin(tur), self.etkin_ses() if tur == "live" else None)
                log.info("Kayıtlı model kullanılıyor (%s): %s -> %s", tur, self.ayarlar[tur], self.etkin(tur))

    def kullanilamaz(self, tur: str) -> bool:
        """Bu türün modeli kapanmış ve yenisi bulunamamış mı (yeniden bakma zamanı gelmeden)?
        Öyleyse yönlendirici bu türü hiç denemez, doğrudan yedek akışa geçer."""
        o = (self.kayit.get("bulunamadi") or {}).get(tur)
        return bool(o) and o.get("model") == self.etkin(tur) and self._saat() < o.get("sonraki", 0)

    def model_hatasi(self, tur: str, e: BaseException, arka_planda: bool = True) -> bool:
        """Bir istek hata verdi: model kapanmışsa yeni model aramayı başlatır (varsayılan: arka planda, o anki
        istek yedek akışla sürer). Model hatası değilse (kota, ağ, anahtar...) hiçbir şey yapmaz."""
        if tur not in self.ayarlar or not model_yok_hatasi_mi(e):
            return False
        log.warning("Model kullanılamıyor (%s: %s): %s", tur, self.etkin(tur), str(e)[:300])
        if self.kullanilamaz(tur):
            return True
        if arka_planda:
            threading.Thread(target=self.yenile, args=(tur,), daemon=True, name=f"model-{tur}").start()
        else:
            self.yenile(tur)
        return True

    def yenile(self, tur: str, liste: list | None = None) -> str | None:
        """Yeni model bulur, doğrular, kaydeder ve uygular. Bulunamazsa YENIDEN_BAKMA boyunca bir daha bakılmaz."""
        with self._kilit:
            if tur in self._calisan:
                return None
            self._calisan.add(tur)
        try:
            return self._yenile(tur, liste)
        except Exception:  # noqa: BLE001  koruma asla Lotus'u çökertmesin
            log.exception("Yeni model aranırken hata (%s)", tur)
            self._bulunamadi(tur, self.etkin(tur), "beklenmeyen hata")
            return None
        finally:
            with self._kilit:
                self._calisan.discard(tur)

    def _yenile(self, tur: str, liste: list | None = None) -> str | None:
        kapanan = self.etkin(tur)
        try:
            liste = self.listele[tur]() if liste is None else liste
        except Exception as e:  # noqa: BLE001  liste alınamadı (ağ): kapanmış sayma, sonra yine denenir
            log.warning("Model listesi alınamadı (%s): %s", tur, type(e).__name__)
            return None
        denenmis = [o.get("model") for o in (self.kayit.get("kapananlar") or {}).get(tur, [])]
        adaylar = adaylari_sirala(tur, kapanan, liste, haric=[kapanan, *denenmis])
        log.info("Yeni %s modeli adayları: %s", tur, adaylar[:AZAMI_DENEME])
        ses = self.etkin_ses() if tur == "live" else None
        for aday in adaylar[:AZAMI_DENEME]:
            try:
                kullanilan_ses = self.dogrula[tur](aday, ses)
            except Exception as e:  # noqa: BLE001
                log.info("Aday %s doğrulanamadı: %s: %s", aday, type(e).__name__, str(e)[:200])
                continue
            self._gecis(tur, kapanan, aday, kullanilan_ses if tur == "live" else None)
            return aday
        self._bulunamadi(tur, kapanan, "uygun model yok" if adaylar else "listede aday yok")
        return None

    def _gecis(self, tur: str, kapanan: str, yeni: str, ses) -> None:
        kayit = {"model": yeni, "eski": self.ayarlar[tur], "kapanan": kapanan,
                 "tarih": time.strftime("%Y-%m-%d %H:%M", time.localtime(self._saat()))}
        if tur == "live":
            kayit["ses"] = ses or ""
        self.kayit.setdefault("secim", {})[tur] = kayit
        self.kayit.setdefault("kapananlar", {}).setdefault(tur, []).append(
            {"model": kapanan, "tarih": kayit["tarih"]})
        (self.kayit.get("bulunamadi") or {}).pop(tur, None)
        self._yaz()
        self._uygula(tur, yeni, kayit.get("ses") if tur == "live" else None)
        ek = ""
        if tur == "live" and self.ayar_ses and not kayit["ses"]:
            ek = f" ({self.ayar_ses} sesi yeni modelde yok, varsayılan sesi kullanıyorum)"
        mesaj = f"Eski {TUR_ADI[tur]} modelim kapanmış, yeni modele geçtim: {yeni}{ek}"
        log.warning("%s (eski: %s)", mesaj, kapanan)
        self._bilgi(mesaj)  # bir kez: kayıt bir sonraki açılışta sessizce uygulanır

    def _bulunamadi(self, tur: str, model: str, neden: str) -> None:
        bulunamadi = self.kayit.setdefault("bulunamadi", {})
        onceki = bulunamadi.get(tur) or {}
        bulunamadi[tur] = {"model": model, "neden": neden, "sonraki": self._saat() + YENIDEN_BAKMA,
                           "bildirildi": True}
        self._yaz()
        yedek = {"live": "klasik modla", "klasik": "yedek beyinle (varsa Groq)", "groq": "Gemini ile"}[tur]
        mesaj = (f"{TUR_ADI[tur].capitalize()} modelim ({model}) kapanmış, yenisini bulamadım; "
                 f"{yedek} devam ediyorum. Yarın yeniden bakacağım.")
        log.warning("%s Neden: %s", mesaj, neden)
        if not (onceki.get("bildirildi") and onceki.get("model") == model):
            self._bilgi(mesaj)

    def acilis_kontrolu(self) -> None:
        """Açılışta (arka planda): kullanılan model listede yoksa doğrula; gerçekten kapanmışsa şimdiden değiştir.
        Bulunamadı kaydının süresi dolduysa yeniden bak. Hiçbir hata dışarı sızmaz."""
        listeler = {}
        for tur in list(self.ayarlar):
            try:
                o = (self.kayit.get("bulunamadi") or {}).get(tur)
                if o and o.get("model") == self.etkin(tur):
                    if self._saat() >= o.get("sonraki", 0):
                        self.yenile(tur)
                    continue
                kaynak = self.listele.get(tur)
                if kaynak is None:
                    continue
                if kaynak not in listeler:
                    listeler[kaynak] = kaynak()
                adlar = {m["ad"].lower().removeprefix("models/") for m in listeler[kaynak]}
                model = self.etkin(tur)
                if model.lower().removeprefix("models/") in adlar:
                    continue
                log.info("Kullanılan %s modeli (%s) listede yok, doğrulanıyor", tur, model)
                try:
                    self.dogrula[tur](model, self.etkin_ses() if tur == "live" else None)
                except Exception as e:  # noqa: BLE001
                    if model_yok_hatasi_mi(e):
                        self.yenile(tur, listeler[kaynak])
                    else:
                        log.info("Doğrulama model hatası değil (%s), dokunulmadı", type(e).__name__)
            except Exception as e:  # noqa: BLE001
                log.info("Açılış model kontrolü atlandı (%s): %s", tur, type(e).__name__)


# ---------------------------------------------------------------- gerçek sağlayıcılar (ağ)


def gemini_listesi(client) -> list:
    return [{"ad": (m.name or "").removeprefix("models/"), "yontemler": list(m.supported_actions or [])}
            for m in client.models.list()]


def groq_listesi(anahtar: str, get=None) -> list:
    import httpx
    r = (get or httpx.get)("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {anahtar}"},
                           timeout=15)
    r.raise_for_status()
    return [{"ad": m["id"], "aktif": m.get("active", True)} for m in r.json().get("data", [])]


def gemini_klasik_dogrula(client, model: str, ses=None) -> None:
    """Küçük bir istek: model var mı ve araç tanımını kabul ediyor mu."""
    from google.genai import types
    arac = types.Tool(function_declarations=[types.FunctionDeclaration(
        name="saat_ve_tarih", description="Şu anki saati söyler",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}))])
    client.models.generate_content(
        model=model, contents="Sadece 'tamam' yaz.",
        config=types.GenerateContentConfig(tools=[arac], max_output_tokens=32,
                                           automatic_function_calling=types.AutomaticFunctionCallingConfig(
                                               disable=True)))


def gemini_live_dogrula(client, model: str, ses: str | None = None, sure: float = 20) -> str:
    """Kısa bir Live oturumu: bağlan, 'merhaba' gönder, ilk cevabı bekle. Ses modelde yoksa varsayılan sesle
    yeniden dener. Kullanılan sesi döndürür ("" = varsayılan)."""
    import asyncio
    from google.genai import types

    async def dene(ses_adi):
        ayar = {"response_modalities": ["AUDIO"]}
        if ses_adi:
            ayar["speech_config"] = types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=ses_adi)))
        async with client.aio.live.connect(model=model, config=types.LiveConnectConfig(**ayar)) as s:
            await s.send_client_content(turns=types.Content(role="user", parts=[types.Part(text="Merhaba")]),
                                        turn_complete=True)
            async for m in s.receive():
                if m.data or (m.server_content and (m.server_content.model_turn or m.server_content.turn_complete)):
                    return
        raise RuntimeError("Live cevap vermedi")

    try:
        asyncio.run(asyncio.wait_for(dene(ses), sure))
        return ses or ""
    except Exception as e:  # noqa: BLE001
        if ses and ses_hatasi_mi(e):
            asyncio.run(asyncio.wait_for(dene(None), sure))
            return ""
        raise


def groq_dogrula(anahtar: str, model: str, ses=None, post=None) -> None:
    """Küçük bir istek: model var mı ve araç çağırmayı destekliyor mu (desteklemeyen model 400 döner)."""
    import httpx
    from .yedek import YedekHatasi
    govde = {"model": model, "messages": [{"role": "user", "content": "Saat kaç?"}], "max_completion_tokens": 64,
             "tools": [{"type": "function", "function": {"name": "saat_ve_tarih", "description": "Şu anki saat",
                                                         "parameters": {"type": "object", "properties": {}}}}],
             "tool_choice": "auto"}
    r = (post or httpx.post)("https://api.groq.com/openai/v1/chat/completions", json=govde, timeout=20,
                             headers={"Authorization": f"Bearer {anahtar}"})
    if r.status_code != 200:
        try:
            mesaj = str((r.json().get("error") or {}).get("message", ""))
        except Exception:  # noqa: BLE001
            mesaj = ""
        raise YedekHatasi(groq_hata_turu(r.status_code, mesaj), f"{r.status_code} {mesaj[:200]}")


def groq_hata_turu(kod: int, mesaj: str) -> str:
    """Groq HTTP cevabı -> YedekHatasi türü."""
    if kod in (429, 498):
        return "kota"
    if kod in (401, 403):
        return "anahtar"
    if kod == 413:
        return "boyut"
    if kod == 404 or (kod in (400, 410) and _MODEL_KALIBI.search(mesaj) and "tool" not in mesaj.lower()):
        return "model"
    return "diger"


def kur(arayuz=None) -> ModelKoruma:
    """Lotus için gerçek koruma (ağ). Gemini ya da Groq anahtarı yoksa o türler kapsam dışı."""
    from . import config
    ayarlar, listele, dogrula = {}, {}, {}
    if config.GEMINI_API_KEY:
        from google import genai
        from google.genai import types
        istemci = genai.Client(api_key=config.GEMINI_API_KEY)
        live_istemci = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(api_version="v1beta"))
        # Liste v1beta ile alınır: varsayılan istemcinin listesinde Live modelleri yok (gerçek çağrıyla görüldü:
        # 29 model / v1beta 70 model). Klasik doğrulama Lotus'un kullandığı istemciyle yapılır.
        gemini_liste = lambda: gemini_listesi(live_istemci)  # noqa: E731  (live ve klasik aynı listeyi paylaşır)
        ayarlar.update(live=config.LIVE_MODEL, klasik=config.GEMINI_MODEL)
        listele.update(live=gemini_liste, klasik=gemini_liste)
        dogrula["live"] = lambda m, ses: gemini_live_dogrula(live_istemci, m, ses)
        dogrula["klasik"] = lambda m, ses: gemini_klasik_dogrula(istemci, m)
    if config.GROQ_API_KEY:
        ayarlar["groq"] = config.GROQ_MODEL
        listele["groq"] = lambda: groq_listesi(config.GROQ_API_KEY)
        dogrula["groq"] = lambda m, ses: groq_dogrula(config.GROQ_API_KEY, m)
    if config.MOD != "live":
        ayarlar.pop("live", None)
    return ModelKoruma(config.VERI / "modeller.json", ayarlar, listele, dogrula, uygula=config_uygula,
                       bilgi=(arayuz.bilgi if arayuz is not None else None), ses=config.LIVE_SES)


def config_uygula(tur: str, model: str, ses=None) -> None:
    """Seçilen modeli çalışan Lotus'a uygular (config okunarak kurulan her şey bir sonraki istekte görür)."""
    from . import config
    if tur == "live":
        config.LIVE_MODEL = model
        if ses is not None:
            config.LIVE_SES = ses
    elif tur == "klasik":
        if config.ARAMA_MODEL == config.GEMINI_MODEL:
            config.ARAMA_MODEL = model
        config.GEMINI_MODEL = model
    elif tur == "groq":
        config.GROQ_MODEL = model
