"""Hafıza: Lotus'un kullanıcı hakkında hatırladığı bilgiler (veri/hafiza.json)."""
import json
from datetime import datetime

from . import config

DOSYA = config.VERI / "hafiza.json"


class Hafiza:
    def __init__(self):
        self.kayitlar = []
        if DOSYA.exists():
            try:
                self.kayitlar = json.loads(DOSYA.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                print("[uyarı] hafiza.json okunamadı, boş hafızayla başlanıyor")

    def _yaz(self) -> None:
        DOSYA.write_text(json.dumps(self.kayitlar, ensure_ascii=False, indent=2), encoding="utf-8")

    def ekle(self, bilgi: str) -> None:
        self.kayitlar.append({"bilgi": bilgi.strip(), "tarih": datetime.now().strftime("%Y-%m-%d")})
        self._yaz()

    def sil(self, anahtar: str) -> int:
        once = len(self.kayitlar)
        self.kayitlar = [k for k in self.kayitlar if anahtar.lower() not in k["bilgi"].lower()]
        self._yaz()
        return once - len(self.kayitlar)

    def ozet(self) -> str:
        if not self.kayitlar:
            return "(henüz bir şey kaydedilmedi)"
        return "\n".join(f"- {k['bilgi']} ({k['tarih']})" for k in self.kayitlar)
