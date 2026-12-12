"""İngilizce pratik modu ve kelime haznesi (aralıklı tekrar, veri/kelimeler.json)."""
import json
import threading
from datetime import date, timedelta

from .. import config, durum
from ..onay import Hata

DOSYA = config.VERI / "kelimeler.json"
ARALIKLAR = [0, 1, 3, 7, 14, 30]  # kutu -> kaç gün sonra tekrar (Leitner)
SEVIYELER = ("A1", "A2", "B1", "B2", "C1", "C2")


class Ingilizce:
    def __init__(self):
        self._kilit = threading.Lock()
        self.veri = {"seviye": "A2", "kelimeler": []}
        if DOSYA.exists():
            try:
                self.veri.update(json.loads(DOSYA.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                pass
        durum.ek_talimatlar.append(self.talimat)

    def _yaz(self) -> None:
        DOSYA.write_text(json.dumps(self.veri, ensure_ascii=False, indent=2), encoding="utf-8")

    def tekrari_gelenler(self) -> list:
        bugun = date.today().isoformat()
        return [k for k in self.veri["kelimeler"] if k["sonraki"] <= bugun]

    def talimat(self, kisa: bool = False) -> str:
        if durum.dil != "en":
            return ""
        if kisa:
            return (f"İNGİLİZCE PRATİK MODU AÇIK (seviye {self.veri['seviye']}): kısa ve doğal İngilizce konuş, hataları "
                    "nazikçe düzelt, ara sıra yeni bir kelime öğretip kelime_ekle ile kaydet. Kullanıcı bitirmek "
                    "isterse ingilizce_pratik(acik=false) çağır.")
        bilinen = ", ".join(k["kelime"] for k in self.veri["kelimeler"][-40:]) or "(henüz yok)"
        return (
            "\nİNGİLİZCE PRATİK MODU AÇIK:\n"
            f"- Kullanıcının seviyesi {self.veri['seviye']}. Bu seviyede, doğal ve günlük İngilizce konuş; "
            "cümlelerin kısa olsun ve sohbeti sürdürmek için genellikle bir soruyla bitir.\n"
            "- Kullanıcı hata yaparsa önce cevabını ver, sonra hatayı nazikçe ve kısaca düzelt "
            "(gerekirse açıklamayı Türkçe yap: 'Küçük düzeltme: ... demelisin').\n"
            "- KELİME HAZNESİ: Her 2-3 cevaptan birinde, konuyla ilgili seviyesine uygun YENİ bir kelime ya da kalıp "
            "öğret ('New word: ... means ...' + kısa örnek cümle) ve AYNI turda kelime_ekle ile kaydet. "
            "Düzelttiğin hatalardaki önemli kelime/kalıpları da (ör. 'went') kelime_ekle ile kaydet.\n"
            "- Kullanıcı Türkçe bir şey sorarsa Türkçe cevap ver, sonra İngilizceye dön.\n"
            "- Kullanıcı 'Türkçeye dönelim', 'pratiği bitirelim', 'that's enough' gibi bir şey derse HEMEN "
            "ingilizce_pratik(acik=false) çağır, sonra Türkçe konuş ve bugün öğrenilen kelimeleri kısaca say.\n"
            "- Esprili kişiliğin İngilizcede de devam etsin; İngilizce kelime oyunları yapabilirsin.\n"
            f"- Kullanıcının daha önce öğrendiği kelimeler (fırsat buldukça kullan): {bilinen}\n"
        )

    def araclar(self) -> list:
        def ingilizce_pratik(acik: bool, seviye: str) -> str:
            """İngilizce pratik modunu açar/kapatır. Açıkken Lotus İngilizce sohbet eder, hataları düzeltir, yeni
            kelimeler öğretir; ses tanıma da İngilizceye geçer. seviye: 'A1'..'C2' ya da boş metin (değişmez)."""
            if seviye.strip().upper() in SEVIYELER:
                self.veri["seviye"] = seviye.strip().upper()
                self._yaz()
            durum.dil = "en" if acik else "tr"
            if acik:
                gelen = len(self.tekrari_gelenler())
                return (f"İngilizce pratik modu açıldı (seviye {self.veri['seviye']}). Tekrarı gelen {gelen} kelime var. "
                        "Kullanıcıyı İngilizce selamla ve bir soruyla sohbeti başlat.")
            return "İngilizce pratik modu kapatıldı; Türkçeye dönüldü."

        def kelime_ekle(kelime: str, anlam: str, ornek: str) -> str:
            """Öğretilen İngilizce kelimeyi/kalıbı kullanıcının kelime defterine ekler.
            anlam: Türkçe anlamı. ornek: İngilizce örnek cümle."""
            with self._kilit:
                if any(k["kelime"].lower() == kelime.strip().lower() for k in self.veri["kelimeler"]):
                    return "Bu kelime zaten defterde."
                self.veri["kelimeler"].append({
                    "kelime": kelime.strip(), "anlam": anlam.strip(), "ornek": ornek.strip(), "kutu": 0,
                    "eklendi": date.today().isoformat(), "sonraki": (date.today() + timedelta(days=1)).isoformat()})
                self._yaz()
            return f"'{kelime}' kelime defterine eklendi (toplam {len(self.veri['kelimeler'])})."

        def tekrar_kelimeleri(adet: int) -> str:
            """Tekrar zamanı gelmiş kelimeleri verir (kelime testi için). Kullanıcı 'kelime testi yap',
            'kelimelerimi sor' dediğinde kullan: kelimeleri TEK TEK sor (anlamını ya da cümlede kullanmasını iste),
            her cevaptan sonra kelime_sonucu ile kaydet."""
            gelen = self.tekrari_gelenler()[:max(1, int(adet))]
            if not gelen:
                return "Bugün tekrarı gelen kelime yok. Yeni kelimeler öğrenmeyi önerebilirsin."
            return "\n".join(f"{k['kelime']} = {k['anlam']} (örnek: {k['ornek']})" for k in gelen)

        def kelime_sonucu(kelime: str, bildi: bool) -> str:
            """Kelime testinde kullanıcının kelimeyi bilip bilmediğini kaydeder (bildiyse daha geç, bilemediyse
            yarın tekrar sorulur)."""
            with self._kilit:
                k = next((k for k in self.veri["kelimeler"] if k["kelime"].lower() == kelime.strip().lower()), None)
                if not k:
                    return Hata("Bu kelime defterde yok.")
                k["kutu"] = min(k["kutu"] + 1, len(ARALIKLAR) - 1) if bildi else 0
                k["sonraki"] = (date.today() + timedelta(days=max(1, ARALIKLAR[k["kutu"]]))).isoformat()
                self._yaz()
            return f"Kaydedildi; bir sonraki tekrar {k['sonraki']}."

        def kelime_istatistigi() -> str:
            """Kelime defterinin özeti: toplam kelime, iyi öğrenilenler, bugün tekrarı gelenler, seviye."""
            kelimeler = self.veri["kelimeler"]
            iyi = sum(1 for k in kelimeler if k["kutu"] >= 3)
            son = ", ".join(k["kelime"] for k in kelimeler[-5:]) or "yok"
            return (f"Seviye {self.veri['seviye']}. Toplam {len(kelimeler)} kelime, {iyi} tanesi iyi öğrenilmiş, "
                    f"bugün tekrarı gelen {len(self.tekrari_gelenler())}. Son eklenenler: {son}.")

        return [ingilizce_pratik, kelime_ekle, tekrar_kelimeleri, kelime_sonucu, kelime_istatistigi]
