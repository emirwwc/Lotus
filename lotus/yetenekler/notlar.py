"""Notlar ve yapılacaklar listesi (veri/notlar.json)."""
import json
import threading
from datetime import datetime

from .. import config
from ..onay import Hata
from ..yardimci import HASSAS_KAYIT_RED, kayit_siri_mi

DOSYA = config.VERI / "notlar.json"


class Notlar:
    def __init__(self):
        self._kilit = threading.Lock()
        self.veri = {"notlar": [], "yapilacaklar": []}
        if DOSYA.exists():
            try:
                self.veri.update(json.loads(DOSYA.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                pass

    def _yaz(self) -> None:
        DOSYA.write_text(json.dumps(self.veri, ensure_ascii=False, indent=2), encoding="utf-8")

    def acik_isler(self) -> list:
        return [y["metin"] for y in self.veri["yapilacaklar"] if not y["tamam"]]

    def araclar(self) -> list:
        def not_al(metin: str) -> str:
            """Kullanıcının söylediği bir notu kaydeder ('not al: ...'). Şifre/PIN, kimlik/kart numarası, IBAN
            gibi hassas bilgiler kaydedilmez."""
            if kayit_siri_mi(metin):
                return Hata(HASSAS_KAYIT_RED.format(ne="not"))
            with self._kilit:
                self.veri["notlar"].append({"metin": metin.strip(), "tarih": datetime.now().strftime("%d.%m.%Y %H:%M")})
                self._yaz()
            return "Not alındı."

        def notlari_oku(adet: int) -> str:
            """Son alınan notları okur. adet: kaç not (ör. 5)."""
            notlar = self.veri["notlar"][-max(1, int(adet)):]
            if not notlar:
                return "Hiç not yok."
            return "\n".join(f"{n['tarih']}: {n['metin']}" for n in notlar)

        def not_sil(anahtar_kelime: str) -> str:
            """İçinde bu kelime geçen notları siler."""
            with self._kilit:
                once = len(self.veri["notlar"])
                self.veri["notlar"] = [n for n in self.veri["notlar"] if anahtar_kelime.lower() not in n["metin"].lower()]
                self._yaz()
            return f"{once - len(self.veri['notlar'])} not silindi."

        def yapilacak_ekle(is_tanimi: str) -> str:
            """Yapılacaklar listesine bir iş ekler (hassas bilgi içeren iş kaydedilmez)."""
            if kayit_siri_mi(is_tanimi):
                return Hata(HASSAS_KAYIT_RED.format(ne="iş"))
            with self._kilit:
                self.veri["yapilacaklar"].append({"metin": is_tanimi.strip(), "tamam": False,
                                                  "tarih": datetime.now().strftime("%d.%m.%Y")})
                self._yaz()
            return "Yapılacaklara eklendi."

        def yapilacaklari_listele() -> str:
            """Bitmemiş işleri numaralarıyla listeler."""
            acik = [(i, y) for i, y in enumerate(self.veri["yapilacaklar"], 1) if not y["tamam"]]
            if not acik:
                return "Yapılacak iş yok."
            return "\n".join(f"{i}. {y['metin']} (eklendi {y['tarih']})" for i, y in acik)

        def yapilacak_tamamla(numara: int) -> str:
            """yapilacaklari_listele'deki numarasına göre bir işi tamamlandı olarak işaretler."""
            with self._kilit:
                liste = self.veri["yapilacaklar"]
                if not 1 <= int(numara) <= len(liste):
                    return Hata("Böyle bir numara yok.")
                liste[int(numara) - 1]["tamam"] = True
                self._yaz()
                return f"Tamamlandı: {liste[int(numara) - 1]['metin']}."

        return [not_al, notlari_oku, not_sil, yapilacak_ekle, yapilacaklari_listele, yapilacak_tamamla]
