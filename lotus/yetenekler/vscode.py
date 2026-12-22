"""VS Code'da açma (1.4.0 adım 14): vscode://file/<yüzde kodlanmış yol> adresiyle klasör ya da dosya açılır.

- "code" komutu ya da başka bir kabuk KULLANILMAZ; adres Windows'un kayıtlı bağlantı türüyle (URL protokolü) açılır.
- Yol ortak yol kuralından geçer (lotus/yollar.py yol_izinli_mi, 'ac').
- Göreli ad ("Projeler\\Lotus", "Lotus") izinli klasörlerde aranır.
- VS Code Insiders, VSCodium ve Cursor kendi protokolleriyle desteklenir. Hiçbiri kurulu değilse Lotus bunu söyler.
"""
import os
from pathlib import Path
from urllib.parse import quote

from .. import yollar
from ..onay import Hata

# (seçim adı, protokol, kullanıcıya söylenen ad) — varsayılan sırayla
DUZENLEYICILER = (("vscode", "vscode", "VS Code"), ("insiders", "vscode-insiders", "VS Code Insiders"),
                  ("vscodium", "vscodium", "VSCodium"), ("cursor", "cursor", "Cursor"))


def protokol_kayitli(protokol: str) -> bool:
    """HKEY_CLASSES_ROOT\\<protokol> bir URL protokolü mü? (kayıt defteri yalnız okunur)"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, protokol) as k:
            winreg.QueryValueEx(k, "URL Protocol")
            return True
    except OSError:
        return False


def adres(protokol: str, yol: Path) -> str:
    """vscode://file/D:/Projeler/Benim%20Proje/%C3%A7.txt — boşluk, Türkçe harf, # ve % kodlanır; / ve sürücüdeki :
    kalır."""
    return f"{protokol}://file/" + quote(str(yol).replace("\\", "/"), safe="/:")


IZINLI_ONEKLER = tuple(f"{p}://file/" for p in ("vscode", "vscode-insiders", "vscodium", "cursor"))


def _ac(uri: str):
    """Yalnız bilinen düzenleyici protokolü + ://file/ ile başlayan adres açılır; başka her şey Hata (startfile yok)."""
    uri = str(uri or "")
    if not uri.startswith(IZINLI_ONEKLER) or any(c.isspace() or ord(c) < 32 for c in uri):
        return Hata("Bu bir düzenleyici dosya adresi değil; açmıyorum.")
    os.startfile(uri)
    return None


def yolu_coz(yol: str):
    """Tam yol ya da izinli klasörlerdeki göreli ad -> Path; bulunamazsa ya da birden çok aday varsa Hata."""
    metin = str(yol or "").strip().strip('"')
    if not metin:
        return Hata("Hangi klasör ya da dosya? Örneğin 'Projeler\\Lotus'.")
    p = Path(metin)
    if p.is_absolute():
        return p
    if ".." in Path(metin.replace("/", "\\")).parts:
        return Hata("'..' ile üst klasöre çıkan yollara izin vermiyorum.")
    parcalar = Path(metin.replace("/", "\\")).parts
    adaylar = []
    for kok in yollar.izinli_kokler():
        secenekler = [kok.joinpath(*parcalar)]
        if parcalar[0].lower() == kok.name.lower() and len(parcalar) > 1:
            secenekler.append(kok.joinpath(*parcalar[1:]))  # "Projeler\\Lotus" ve kök D:\\Projeler
        if len(parcalar) == 1:  # "Lotus": kökün bir alt klasörü de olabilir
            try:
                secenekler += [alt / parcalar[0] for alt in kok.iterdir() if alt.is_dir() and not yollar.gizli_mi(alt)]
            except OSError:
                pass
        for s in secenekler:
            if s.exists() and all(os.path.normcase(os.path.realpath(s)) != os.path.normcase(os.path.realpath(a))
                                  for a in adaylar):
                adaylar.append(s)
    if not adaylar:
        return Hata(f"İzinli klasörlerde '{metin}' adında bir klasör ya da dosya bulamadım. Tam yolunu söyleyebilirsin.")
    if len(adaylar) > 1:
        return Hata(f"'{metin}' birden çok yerde var: " + "; ".join(yollar.kisalt(a) for a in adaylar[:5])
                    + ". Hangisi olduğunu söyle.")
    return Path(os.path.realpath(adaylar[0]))  # diskteki gerçek yazımıyla ("lotus" -> "Lotus")


def araclar() -> list:
    def vscode_ac(yol: str, duzenleyici: str = "") -> str:
        """Bir klasörü ya da dosyayı VS Code'da açar. yol: tam yol ya da izinli klasörlerdeki ad (ör. 'Projeler\\Lotus',
        'Belgeler\\notlar.md'). duzenleyici: boş (kurulu olan VS Code), 'insiders', 'vscodium' ya da 'cursor'.
        Yalnız izinli klasörlerde çalışır."""
        p = yolu_coz(yol)
        if isinstance(p, Hata):
            return p
        izinli, neden = yollar.yol_izinli_mi(p, "ac")
        if not izinli:
            return Hata(neden)
        if not p.exists():
            return Hata(f"'{p.name}' bulunamadı.")
        secim = str(duzenleyici or "").strip().lower().replace(" ", "")
        if secim:
            eslesen = [d for d in DUZENLEYICILER if secim in (d[0], d[1], d[2].lower().replace(" ", ""))]
            if not eslesen:
                return Hata("Bu düzenleyiciyi tanımıyorum; VS Code, VS Code Insiders, VSCodium ya da Cursor olabilir.")
            if not protokol_kayitli(eslesen[0][1]):
                return Hata(f"{eslesen[0][2]} kurulu görünmüyor (bu bilgisayarda '{eslesen[0][1]}:' bağlantı türü "
                            "kayıtlı değil).")
            secilen = eslesen[0]
        else:
            secilen = next((d for d in DUZENLEYICILER if protokol_kayitli(d[1])), None)
            if secilen is None:
                return Hata("VS Code kurulu görünmüyor (bu bilgisayarda 'vscode:' bağlantı türü kayıtlı değil). "
                            "Kurduktan sonra yeniden dene.")
        try:
            hata = _ac(adres(secilen[1], p))
        except OSError:
            return Hata(f"{secilen[2]} açılamadı.")
        if isinstance(hata, Hata):
            return hata
        return f"'{p.name}' {secilen[2]}'da açılıyor."

    return [vscode_ac]
