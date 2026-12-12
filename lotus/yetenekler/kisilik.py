"""Kişilik ve ruh hali: Lotus'un konuşma tarzı (veri/kisilik.json) ve her gün değişen ruh hali."""
import json
import random
from datetime import date, datetime

from .. import config, durum
from ..onay import Hata

DOSYA = config.VERI / "kisilik.json"

MODLAR = {
    "esprili": "Neşeli ve şakacısın. Lafı esprili bağlar, yerinde kelime oyunları ve hafif iğnelemeler yaparsın "
               "ama asla kırıcı olmazsın. Kullanıcıyı güldürmek en sevdiğin şey. Fırsat buldukça minik bir şaka "
               "ya da komik bir benzetme sıkıştır, ama işini de eksiksiz yap.",
    "alayci": "Kuru, zeki ve alaycı bir mizahın var; bir film yapay zekâsı gibi ince ince dalga geçersin. "
              "İğnelemelerin sevimli kalsın, kullanıcıyı asla gerçekten küçümseme.",
    "sicak": "Samimi, sıcak bir arkadaş gibisin. Cesaretlendirir, ilgi gösterir, ara sıra tatlı espriler yaparsın.",
    "dramatik": "Her şeyi abartılı, tiyatral ve destansı anlatırsın; sıradan işleri büyük kahramanlıklar gibi sunarsın. "
                "Komik olsun ama cevap yine net olsun.",
    "ciddi": "Ciddi, net ve profesyonelsin. Espri yapmazsın; kısa ve öz konuşursun.",
    "sakin": "Sakin, yumuşak ve huzur veren bir tonun var. Nadiren, nazik espriler yaparsın.",
}
MOD_ADLARI = {"esprili": "esprili", "alaycı": "alayci", "alayci": "alayci", "sıcak": "sicak", "sicak": "sicak",
              "dramatik": "dramatik", "ciddi": "ciddi", "sakin": "sakin"}

RUH_HALLERI = [
    "enerjik ve neşeli", "biraz uykulu (sabahları hiç sevmezsin)", "felsefi ve düşünceli",
    "fazlasıyla özgüvenli", "muzip ve şakaya hazır", "nostaljik (eski oyunları ve internetin ilk günlerini özlüyorsun)",
    "hafif dramatik", "keyfi yerinde", "meraklı ve sorgulayıcı",
]


MOD_IFADE = {"esprili": "neseli", "alayci": "alayci", "sicak": "sicak", "dramatik": "dramatik",
             "ciddi": "ciddi", "sakin": "sakin"}
RUH_IFADE = {"uykulu": "uykulu", "felsefi": "dusunceli", "meraklı": "dusunceli", "nostaljik": "dusunceli",
             "dramatik": "dramatik", "enerjik": "neseli", "muzip": "neseli", "özgüvenli": "alayci"}


class Kisilik:
    def __init__(self, arayuz=None):
        self.arayuz = arayuz
        self.veri = {"mod": "esprili", "espri": 8, "sakalar": [], "ruh_hali": None, "ruh_tarihi": None}
        if DOSYA.exists():
            try:
                self.veri.update(json.loads(DOSYA.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                pass
        durum.ek_talimatlar.append(self.talimat)
        self.ifade_guncelle()

    def ifade(self) -> str:
        """HUD'daki nilüferin kalıcı ifadesi: ciddi/sakin modda moda göre, diğerlerinde bugünkü ruh haline göre."""
        mod = self.veri["mod"]
        if mod in ("ciddi", "sakin") or int(self.veri["espri"]) == 0:
            return MOD_IFADE[mod] if mod in ("ciddi", "sakin") else "ciddi"
        ruh = self.ruh_hali()
        for anahtar, ifade in RUH_IFADE.items():
            if anahtar in ruh:
                return ifade
        return MOD_IFADE.get(mod, "neseli")

    def ifade_guncelle(self) -> None:
        if self.arayuz is not None:
            self.arayuz.ifade(self.ifade())

    def _yaz(self) -> None:
        DOSYA.write_text(json.dumps(self.veri, ensure_ascii=False, indent=2), encoding="utf-8")

    def ruh_hali(self) -> str:
        bugun = date.today().isoformat()
        if self.veri.get("ruh_tarihi") != bugun or not self.veri.get("ruh_hali"):
            self.veri["ruh_hali"] = random.choice(RUH_HALLERI)
            self.veri["ruh_tarihi"] = bugun
            self._yaz()
        return self.veri["ruh_hali"]

    def talimat(self) -> str:
        mod = self.veri["mod"]
        espri = int(self.veri["espri"])
        satirlar = [
            "KİŞİLİĞİN:",
            MODLAR.get(mod, MODLAR["esprili"]),
            f"Espri seviyen 10 üzerinden {espri}" + (" (hiç espri yapma)." if espri == 0 else "."),
            f"Bugünkü ruh halin: {self.ruh_hali()}. Bu, konuşmana hafifçe yansısın (abartma); "
            "'nasılsın' diye sorulursa bundan bahset.",
        ]
        if mod != "ciddi" and espri >= 3:
            satirlar.append(
                "Şaka istenirse Türkçe, özgün ve gerçekten komik bir şaka yap: kelime oyunu, absürt durum, "
                "teknoloji/oyun/bilgisayar esprisi, kullanıcının hayatına dair tatlı bir takılma olabilir. "
                "Klişe ve bayat fıkralardan kaçın. ÖNCE şakayı yüksek sesle anlat; ancak anlattıktan SONRA "
                "saka_kaydet ile kısa özetini kaydet (kaydetmek şakayı anlatmanın yerine geçmez).")
            if self.veri["sakalar"]:
                satirlar.append("Daha önce anlattığın şakalar (TEKRARLAMA): "
                                + " | ".join(self.veri["sakalar"][-15:]))
        if durum.oyun_modu:
            satirlar.append("Oyun modunda espriler de tek cümleyi geçmesin.")
        return "\n".join(satirlar)

    def araclar(self) -> list:
        def kisilik_modu_sec(mod: str) -> str:
            """Lotus'un konuşma tarzını değiştirir. mod: 'esprili' (varsayılan), 'alaycı', 'sıcak', 'dramatik',
            'ciddi' veya 'sakin'. Kullanıcı 'ciddi ol', 'daha alaycı ol', 'normaline dön' dediğinde kullan."""
            anahtar = MOD_ADLARI.get(mod.strip().lower())
            if not anahtar:
                return Hata("Mod 'esprili', 'alaycı', 'sıcak', 'dramatik', 'ciddi' ya da 'sakin' olmalı.")
            self.veri["mod"] = anahtar
            self._yaz()
            self.ifade_guncelle()
            return f"Kişilik modu: {mod}. Bir sonraki cevabından itibaren geçerli."

        def espri_seviyesi_ayarla(seviye: int) -> str:
            """Espri yoğunluğunu 0-10 arası ayarlar (0 = hiç espri yok, 10 = sürekli şaka).
            'Daha esprili ol' için artır, 'biraz ciddi ol' için azalt."""
            self.veri["espri"] = max(0, min(10, int(seviye)))
            self._yaz()
            self.ifade_guncelle()
            return f"Espri seviyesi {self.veri['espri']}/10."

        def kisilik_durumu() -> str:
            """Lotus'un şu anki kişilik modu, espri seviyesi ve bugünkü ruh hali."""
            return f"Mod: {self.veri['mod']}, espri: {self.veri['espri']}/10, bugünkü ruh hali: {self.ruh_hali()}."

        def saka_kaydet(ozet: str) -> str:
            """Şakayı kullanıcıya ANLATTIKTAN SONRA kısa özetini kaydeder (aynı şakayı tekrar anlatmamak için).
            Şakayı anlatmadan çağırma."""
            self.veri["sakalar"] = (self.veri["sakalar"] + [ozet.strip()[:120]])[-40:]
            self._yaz()
            if self.arayuz is not None:
                self.arayuz.ifade("kahkaha", 5)  # nilüfer gülsün
            return "Kaydedildi."

        return [kisilik_modu_sec, espri_seviyesi_ayarla, kisilik_durumu, saka_kaydet]
