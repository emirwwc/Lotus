"""NVIDIA ekran kartı hızlandırmasını isteğe bağlı indirme (⚙ Ayarlar › Ekran kartı hızlandırması).

Exe'ye NVIDIA DLL'leri gömülmez (~1,9 GB, NVIDIA lisansı). İsteyen kullanıcı ayarlardan indirir:
1. Yalnız PyPI'dan (files.pythonhosted.org, HTTPS), requirements-gpu.txt'deki SABİT sürümlerin Windows tekerlekleri.
   Dosya adları, adresleri, boyutları ve SHA-256 değerleri aşağıda koda yazılıdır (PyPI JSON'dan bir kez alındı).
   Hash eşleşmezse dosya silinir ve kurulum durur. Kesilen indirme kaldığı yerden sürer (HTTP Range).
2. Tekerlekten yalnız gereken DLL'ler %LOCALAPPDATA%\\Lotus\\gpu\\bin altına açılır. Tekerlekte ".." ya da mutlak yol
   içeren tek bir ad bile varsa tekerlek reddedilir. Çalıştırılabilir kod indirilip çalıştırılmaz, pip çağrılmaz,
   yönetici izni istenmez, istekte kullanıcı kimliği yoktur (yalnız sabit User-Agent).
3. Ardından lotus/gpu.py'deki alt süreç denemesi çalışır: başarılıysa WHISPER_DEVICE=otomatik bir sonraki açılışta
   ekran kartını seçer; olmazsa Lotus işlemcide kalır ve durum dürüstçe yazılır. Hiçbir hata Lotus'u çökertmez.

NVIDIA dosyaları NVIDIA'nın lisansıyla PyPI'dan, kullanıcının kendi isteğiyle indirilir.
"""
import hashlib
import json
import logging
import os
import shutil
import sys
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import gpu, surum

PYPI_ONEKI = "https://files.pythonhosted.org/packages/"


@dataclass(frozen=True)
class Tekerlek:
    paket: str
    surum: str
    dosya: str
    url: str
    sha256: str
    boyut: int                       # tekerlek (indirme) boyutu, bayt
    klasor: str                      # tekerlek içindeki DLL klasörü
    dll: dict = field(hash=False)    # açılacak DLL adı → boyutu (bayt)

    @property
    def acik_boyut(self) -> int:
        return sum(self.dll.values())


# requirements-gpu.txt ile aynı sürümler (cuDNN'in istediği NVRTC de). PyPI JSON'dan alındı:
# https://pypi.org/pypi/<paket>/<sürüm>/json → "urls" içindeki win_amd64 tekerleği (digests.sha256, size).
PAKETLER = (
    Tekerlek("nvidia-cuda-nvrtc-cu12", "12.9.86", "nvidia_cuda_nvrtc_cu12-12.9.86-py3-none-win_amd64.whl",
             PYPI_ONEKI + "52/de/823919be3b9d0ccbf1f784035423c5f18f4267fb0123558d58b813c6ec86/"
             "nvidia_cuda_nvrtc_cu12-12.9.86-py3-none-win_amd64.whl",
             "72972ebdcf504d69462d3bcd67e7b81edd25d0fb85a2c46d3ea3517666636349", 76408187,
             "nvidia/cuda_nvrtc/bin/",
             {"nvrtc64_120_0.dll": 89832960, "nvrtc-builtins64_129.dll": 7217664}),
    Tekerlek("nvidia-cublas-cu12", "12.9.2.10", "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
             PYPI_ONEKI + "20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/"
             "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
             "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661", 553162896,
             "nvidia/cublas/bin/",
             {"cublas64_12.dll": 102518272, "cublasLt64_12.dll": 668673536}),
    Tekerlek("nvidia-cudnn-cu12", "9.10.2.21", "nvidia_cudnn_cu12-9.10.2.21-py3-none-win_amd64.whl",
             PYPI_ONEKI + "3d/90/0bd6e586701b3a890fd38aa71c387dab4883d619d6e5ad912ccbd05bfd67/"
             "nvidia_cudnn_cu12-9.10.2.21-py3-none-win_amd64.whl",
             "c6288de7d63e6cf62988f0923f96dc339cea362decb1bf5b3141883392a7d65e", 692992268,
             "nvidia/cudnn/bin/",
             {"cudnn64_9.dll": 266288, "cudnn_adv64_9.dll": 282445872, "cudnn_cnn64_9.dll": 4618272,
              "cudnn_engines_precompiled64_9.dll": 513926688, "cudnn_engines_runtime_compiled64_9.dll": 20201008,
              "cudnn_graph64_9.dll": 2420256, "cudnn_heuristic64_9.dll": 56823328, "cudnn_ops64_9.dll": 126508576}),
)
PAY = 300 * 2**20       # boş yer hesabında güvenlik payı
PARCA = 1 << 20         # indirme/açma parça boyutu
ZAMAN_ASIMI = 30        # sn: bağlantı/okuma


def indirme_boyutu(paketler=PAKETLER) -> int:
    return sum(t.boyut for t in paketler)


def disk_boyutu(paketler=PAKETLER) -> int:
    return sum(t.acik_boyut for t in paketler)


def gereken_yer(paketler=PAKETLER) -> int:
    """Kurulum sırasında en çok gereken boş yer: açılmış DLL'ler + aynı anda diskte duran en büyük tekerlek + pay
    (her tekerlek açılınca silinir)."""
    return disk_boyutu(paketler) + max((t.boyut for t in paketler), default=0) + PAY


def gb(bayt: int) -> str:
    return f"{bayt / 1e9:.1f}".replace(".", ",") + " GB"


def guvenli_ad(ad) -> bool:
    """Tekerlekteki bir ad güvenli mi: göreli, ".." yok, sürücü/mutlak yol yok, ters bölü yok."""
    if not isinstance(ad, str) or not ad or "\x00" in ad or "\\" in ad or ad.startswith("/") or ":" in ad:
        return False
    return ".." not in PurePosixPath(ad).parts


class IndirmeHatasi(Exception):
    """Kullanıcıya gösterilecek (içeriksiz, dürüst) hata metni."""


class _Iptal(Exception):
    pass


def _bos_yer(yol: Path) -> int:
    yol = Path(yol)
    while not yol.exists() and yol.parent != yol:
        yol = yol.parent
    return shutil.disk_usage(yol).free


class _HttpYanit:
    def __init__(self, url: str, bas: int):
        import httpx
        basliklar = {"User-Agent": f"Lotus/{surum.SURUM}"}
        if bas:
            basliklar["Range"] = f"bytes={bas}-"
        self._istemci = httpx.Client(timeout=ZAMAN_ASIMI, follow_redirects=False)
        self._baglam = self._istemci.stream("GET", url, headers=basliklar)

    def __enter__(self):
        r = self._baglam.__enter__()
        self.status_code, self.headers = r.status_code, r.headers
        self.iter_bytes = r.iter_bytes
        return self

    def __exit__(self, *a):
        try:
            return self._baglam.__exit__(*a)
        finally:
            self._istemci.close()


def _varsayilan_dene() -> dict:
    """Kurulumdan hemen sonra lotus/gpu.py alt süreç denemesi (sonuç gpu_denemesi.json önbelleğine de yazılır)."""
    from . import config
    modeller = [config.WHISPER_MODEL] + ([config.UYANDIRMA_MODELI] if config.UYANDIRMA_MODELI else [])
    secim = gpu.secim_yap(modeller)
    s = secim[config.WHISPER_MODEL]
    return {"ok": s.cihaz == "cuda", "neden": s.neden}


class GpuIndirici:
    def __init__(self, kok=None, paketler=None, bilgi=None, kaynak=None, bos_yer=None, ac=None, dene=None,
                 aktif=None):
        """Testler için her bağımlılık değiştirilebilir. aktif(): (cihaz, neden) — ses tanımanın şu anki cihazı."""
        self.kok = Path(kok or gpu.gpu_dizini())
        self.paketler = tuple(paketler or PAKETLER)
        self._bilgi_f = bilgi or gpu.nvidia_bilgisi
        self._bilgi = None
        self._kaynak = kaynak or (lambda: not getattr(sys, "frozen", False) and gpu.venvde_kurulu_mu())
        self._bos_yer = bos_yer or _bos_yer
        self._ac = ac or _HttpYanit
        self._dene = dene or _varsayilan_dene
        self.aktif = aktif or (lambda: ("cpu", ""))
        self._kilit = threading.Lock()
        self._iptal = threading.Event()
        self._is: threading.Thread | None = None
        self._evre = None          # "indiriliyor" | "aciliyor" | "deneniyor"
        self._indirilen = 0        # bu ana kadar inen (tamamlanmış + yarım) bayt
        self._son = None           # (kod, mesaj): son işlemin sonucu
        self._bu_oturumda = False  # bu Lotus açıkken kuruldu (yeniden başlatma gerekir)

    # ---- yollar
    @property
    def _indirme(self) -> Path:
        return self.kok / "indirme"

    @property
    def _hazirlik(self) -> Path:
        return self.kok / "hazirlik"

    @property
    def _isaret(self) -> Path:
        return self.kok / "kaldir.isaret"

    def nvidia(self) -> dict:
        if self._bilgi is None:
            self._bilgi = self._bilgi_f()
        return self._bilgi

    def calisiyor_mu(self) -> bool:
        return self._is is not None and self._is.is_alive()

    # ---- durum (HUD ve sözlü soru)
    def durum(self) -> dict:
        d = {"kod": "", "mesaj": "", "yuzde": None, "indir": False, "iptal": False, "kaldir": False,
             "indirme": gb(indirme_boyutu(self.paketler)), "disk": gb(disk_boyutu(self.paketler)),
             "gereken": gb(gereken_yer(self.paketler)), "kart": ""}
        try:
            return self._durum(d)
        except Exception as e:  # noqa: BLE001  durum okunamasa da ayarlar açılsın
            logging.warning("Ekran kartı durumu okunamadı: %s", type(e).__name__)
            return {**d, "kod": "hata", "mesaj": "Ekran kartı durumu okunamadı."}

    def _durum(self, d: dict) -> dict:
        if self.calisiyor_mu():
            evre = self._evre or "indiriliyor"
            yuzde = int(self._indirilen * 100 / max(1, indirme_boyutu(self.paketler)))
            mesaj = {"indiriliyor": f"İndiriliyor… %{yuzde}", "aciliyor": "Dosyalar açılıyor…",
                     "deneniyor": "Ekran kartı deneniyor (en fazla ~1 dakika)…"}.get(evre, "Çalışıyor…")
            return {**d, "kod": evre, "mesaj": mesaj, "yuzde": yuzde, "iptal": evre != "deneniyor"}
        nv = self.nvidia()
        d["kart"] = nv.get("ad", "") if nv.get("var") else ""
        if not nv.get("var"):
            return {**d, "kod": "yok", "mesaj": "NVIDIA ekran kartı bulunamadı; ses tanıma işlemciyle çalışıyor."}
        cihaz, neden = self.aktif()
        if self._kaynak():
            return {**d, "kod": "kaynak", "mesaj": "NVIDIA kütüphaneleri bu geliştirme ortamında zaten kurulu "
                    "(requirements-gpu.txt); indirmeye gerek yok. Ses tanıma şu an "
                    + ("ekran kartında." if cihaz == "cuda" else f"işlemcide ({neden or 'ekran kartı seçilmedi'}).")}
        if self._isaret.exists():
            return {**d, "kod": "kaldirilacak", "mesaj": "NVIDIA dosyaları Lotus yeniden başlayınca silinecek."}
        if gpu.indirilen_kurulum(self.kok):
            d["kaldir"] = True
            if cihaz == "cuda":
                return {**d, "kod": "calisiyor", "mesaj": "Kurulu ve çalışıyor: ses tanıma ekran kartında."}
            deneme = self._deneme_sonucu()
            if self._bu_oturumda and deneme.get("ok"):
                return {**d, "kod": "yeniden_baslat", "mesaj": "Kuruldu ve ekran kartı denemesi başarılı. Lotus'u "
                        "yeniden başlatınca ses tanıma ekran kartında çalışır."}
            # bu oturumda kurulduysa kurulum sonrası denemenin nedeni, değilse açılıştaki seçimin nedeni
            neden = (deneme.get("neden") or neden) if self._bu_oturumda else (neden or deneme.get("neden"))
            return {**d, "kod": "calismadi", "mesaj": "Kurulu ama ekran kartı çalışmadı"
                    + (f" ({neden})" if neden else "") + "; Lotus işlemciyle çalışmaya devam ediyor."}
        if nv.get("cuda") and nv["cuda"] < gpu.EN_AZ_CUDA:
            return {**d, "kod": "surucu_eski", "mesaj": "Ekran kartı sürücüsü CUDA 12'yi desteklemiyor. NVIDIA "
                    "sürücüsünü güncelledikten sonra indirebilirsin."}
        bos = self._bos_yer(self.kok)
        if bos < gereken_yer(self.paketler):
            return {**d, "kod": "yer_yok", "mesaj": f"Diskte yeterli yer yok: {d['gereken']} gerekiyor, "
                    f"{gb(bos)} boş. Yer açınca indirebilirsin."}
        d["indir"] = True
        if self._son:
            kod, mesaj = self._son
            return {**d, "kod": kod, "mesaj": mesaj, "kaldir": kod in ("hata", "iptal") and self.kok.exists()}
        return {**d, "kod": "indirilebilir", "mesaj": f"İndirilebilir: ~{d['indirme']} indirilir, diskte "
                f"~{d['disk']} yer kaplar ({gb(bos)} boş)."}

    def _deneme_sonucu(self) -> dict:
        try:
            d = json.loads((self.kok / "deneme.json").read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    # ---- işlemler (HUD düğmeleri)
    def indir(self) -> dict:
        with self._kilit:
            if self.calisiyor_mu():
                return {"ok": False, "mesaj": "İndirme zaten sürüyor."}
            d = self.durum()
            if not d["indir"]:
                return {"ok": False, "mesaj": d["mesaj"]}
            self._iptal.clear()
            self._son, self._evre = None, "indiriliyor"
            self._is = threading.Thread(target=self._calis, daemon=True, name="gpu-indir")
            self._is.start()
        return {"ok": True, "mesaj": "İndirme başladı. Lotus bu sırada normal çalışmaya devam eder."}

    def iptal(self) -> dict:
        if not self.calisiyor_mu():
            return {"ok": False, "mesaj": "Süren bir indirme yok."}
        self._iptal.set()
        return {"ok": True, "mesaj": "İptal ediliyor…"}

    def kaldir(self) -> dict:
        if self.calisiyor_mu():
            self._iptal.set()
            self._is.join(15)
            if self.calisiyor_mu():
                return {"ok": False, "mesaj": "İndirme durdurulamadı; biraz sonra yeniden dene."}
        if not self.kok.exists():
            self._son = None
            return {"ok": True, "mesaj": "Kaldırılacak NVIDIA dosyası yok."}
        if not self._kok_guvenli():
            return {"ok": False, "mesaj": "Klasör beklenen yerde değil; silinmedi."}
        bin_ = str(self.kok / "bin")
        if self.aktif()[0] == "cuda" or bin_ in gpu._eklenen:
            # DLL'ler bu Lotus'ta yüklü: Windows silmeye izin vermez. Açılışta (DLL'ler yüklenmeden) silinir.
            try:
                self._isaret.write_text("1", encoding="utf-8")
            except OSError:
                return {"ok": False, "mesaj": "Kaldırma işaretlenemedi."}
            return {"ok": True, "yeniden": True,
                    "mesaj": "Dosyalar şu an kullanımda. Lotus yeniden başlayınca silinir ve işlemciye dönülür."}
        try:
            shutil.rmtree(self.kok)
        except OSError as e:
            logging.warning("NVIDIA dosyaları silinemedi: %s", type(e).__name__)
            return {"ok": False, "mesaj": "Bazı dosyalar silinemedi; Lotus'u yeniden başlatıp tekrar dene."}
        self._son, self._bu_oturumda = None, False
        return {"ok": True, "mesaj": "NVIDIA dosyaları kaldırıldı; ses tanıma işlemciyle çalışır."}

    def _kok_guvenli(self) -> bool:
        """Yalnız kendi klasörümüz silinir: adı "gpu", sürücü kökü ya da kullanıcı klasörünün kendisi değil."""
        try:
            k = self.kok.resolve()
        except OSError:
            return False
        return k.name == "gpu" and len(k.parts) >= 3 and k != Path.home().resolve()

    # ---- arka plan işi
    def _calis(self) -> None:
        try:
            self._hazirlik.mkdir(parents=True, exist_ok=True)
            dosyalar = {}
            self._indirilen = sum(t.boyut for t in self.paketler if self._tamam(t) is not None)
            for t in self.paketler:
                hazir = self._tamam(t)
                if hazir is not None:
                    dosyalar.update(hazir)
                    continue
                self._evre = "indiriliyor"
                tekerlek = self._indir(t)
                self._evre = "aciliyor"
                dosyalar.update(self._ac_tekerlek(tekerlek, t))
                tekerlek.unlink(missing_ok=True)  # açıldı: tekerlek artık gerekmez
            self._kur(dosyalar)
            self._evre = "deneniyor"
            try:
                sonuc = self._dene()
            except Exception as e:  # noqa: BLE001  deneme ne olursa olsun Lotus çökmez
                logging.warning("Ekran kartı denemesi başlatılamadı: %s", type(e).__name__)
                sonuc = {"ok": False, "neden": "ekran kartı denemesi başlatılamadı"}
            sonuc = {"ok": bool(sonuc.get("ok")), "neden": str(sonuc.get("neden") or "")[:200]}
            (self.kok / "deneme.json").write_text(json.dumps(sonuc, ensure_ascii=False), encoding="utf-8")
            self._bu_oturumda = True
        except _Iptal:
            self._temizle_yarim()
            self._son = ("iptal", "İndirme iptal edildi. Yeniden 'İndir'e basınca kaldığı yerden devam eder.")
        except IndirmeHatasi as e:
            self._temizle_yarim()
            self._son = ("hata", str(e))
        except Exception as e:  # noqa: BLE001
            logging.warning("NVIDIA indirme/kurulum hatası: %s", type(e).__name__)
            self._temizle_yarim()
            self._son = ("hata", f"Kurulum tamamlanamadı ({type(e).__name__}). Lotus işlemciyle çalışmaya devam ediyor.")
        finally:
            self._evre = None

    def _tamam(self, t: Tekerlek) -> dict | None:
        """Önceki bir denemede açılıp doğrulanmış paket (hazirlik/<paket>.tamam): dosyaları yerindeyse yeniden inmez."""
        try:
            d = json.loads((self._hazirlik / f"{t.paket}.tamam").read_text(encoding="utf-8"))
            if d != t.dll or any((self._hazirlik / ad).stat().st_size != b for ad, b in d.items()):
                return None
            return d
        except (OSError, ValueError):
            return None

    def _indir(self, t: Tekerlek) -> Path:
        if not t.url.startswith(PYPI_ONEKI) or t.url.rsplit("/", 1)[-1] != t.dosya or not guvenli_ad(t.dosya) \
                or "/" in t.dosya:
            raise IndirmeHatasi("İndirme adresi beklenen PyPI adresi değil; durduruldu.")
        self._indirme.mkdir(parents=True, exist_ok=True)
        son, yarim = self._indirme / t.dosya, self._indirme / (t.dosya + ".part")
        oncesi = self._indirilen
        if son.exists():
            if _sha256(son) == t.sha256:
                self._indirilen = oncesi + t.boyut
                return son
            son.unlink()
        mevcut = yarim.stat().st_size if yarim.exists() else 0
        if mevcut > t.boyut:
            yarim.unlink()
            mevcut = 0
        if mevcut < t.boyut:
            try:
                with self._ac(t.url, mevcut) as y:
                    aralik = str(y.headers.get("content-range", ""))
                    if mevcut and y.status_code == 206 and aralik.startswith(f"bytes {mevcut}-"):
                        kip = "ab"
                    elif y.status_code == 200:
                        kip, mevcut = "wb", 0
                    else:
                        kod = y.status_code if isinstance(y.status_code, int) else -1
                        raise IndirmeHatasi(f"İndirme sunucusu beklenmeyen bir yanıt verdi (HTTP {kod}). "
                                            "Daha sonra yeniden dene.")
                    with open(yarim, kip) as f:
                        for parca in y.iter_bytes(PARCA):
                            if self._iptal.is_set():
                                raise _Iptal
                            f.write(parca)
                            mevcut += len(parca)
                            self._indirilen = oncesi + mevcut
                            if mevcut > t.boyut:
                                break
            except (IndirmeHatasi, _Iptal):
                raise
            except Exception as e:  # noqa: BLE001  ağ koptu, zaman aşımı...: yarım dosya kalır, sonra devam edilir
                logging.warning("NVIDIA indirmesi yarıda kaldı: %s", type(e).__name__)
                raise IndirmeHatasi("İnternet bağlantısı kesildi. Yeniden 'İndir'e basınca kaldığı yerden "
                                    "devam eder.") from None
        boyut = yarim.stat().st_size
        if boyut < t.boyut:
            raise IndirmeHatasi("İndirme yarıda kaldı. Yeniden 'İndir'e basınca kaldığı yerden devam eder.")
        if boyut != t.boyut or _sha256(yarim) != t.sha256:
            yarim.unlink(missing_ok=True)
            raise IndirmeHatasi("İndirilen dosya doğrulanamadı (SHA-256 eşleşmedi); dosya silindi ve kurulum "
                                "durduruldu.")
        yarim.replace(son)
        return son

    def _ac_tekerlek(self, tekerlek: Path, t: Tekerlek) -> dict:
        """Tekerlekten yalnız t.dll'deki DLL'leri hazirlik/ altına açar. Güvensiz tek ad bile varsa reddeder."""
        gecici = self._hazirlik / (t.paket + ".tmp")
        shutil.rmtree(gecici, ignore_errors=True)
        gecici.mkdir(parents=True)
        try:
            with zipfile.ZipFile(tekerlek) as z:
                bilgiler = z.infolist()
                if not all(guvenli_ad(b.filename) for b in bilgiler):
                    raise IndirmeHatasi("İndirilen pakette güvenli olmayan bir dosya yolu var; kurulum durduruldu.")
                istenen = {t.klasor + ad: ad for ad in t.dll}
                bulunan = {}
                for b in bilgiler:
                    ad = istenen.get(b.filename)
                    if ad is None:
                        continue
                    if b.file_size != t.dll[ad]:
                        raise IndirmeHatasi("Paketteki bir dosyanın boyutu beklenenden farklı; kurulum durduruldu.")
                    yazilan = 0
                    with z.open(b) as k, open(gecici / ad, "wb") as h:
                        while True:
                            if self._iptal.is_set():
                                raise _Iptal
                            parca = k.read(PARCA)
                            if not parca:
                                break
                            yazilan += len(parca)
                            if yazilan > b.file_size:
                                raise IndirmeHatasi("Paket açılırken beklenmeyen veri; kurulum durduruldu.")
                            h.write(parca)
                    bulunan[ad] = yazilan
            if bulunan != t.dll:
                raise IndirmeHatasi("Beklenen NVIDIA dosyaları pakette bulunamadı; kurulum durduruldu.")
            for ad in bulunan:
                os.replace(gecici / ad, self._hazirlik / ad)
            (self._hazirlik / f"{t.paket}.tamam").write_text(json.dumps(bulunan), encoding="utf-8")
            return bulunan
        except IndirmeHatasi:
            tekerlek.unlink(missing_ok=True)  # şüpheli/bozuk tekerlek tutulmaz
            raise
        finally:
            shutil.rmtree(gecici, ignore_errors=True)

    def _kur(self, dosyalar: dict) -> None:
        eksik = set(gpu.GEREKLI_DLL) - set(dosyalar)
        if eksik:
            raise IndirmeHatasi("Bazı NVIDIA dosyaları eksik; kurulum durduruldu.")
        kurulum = {"kimlik": f"{time.time():.0f}", "kaynak": "PyPI",
                   "paketler": {t.paket: t.surum for t in self.paketler}, "dosyalar": dosyalar}
        for t in self.paketler:
            (self._hazirlik / f"{t.paket}.tamam").unlink(missing_ok=True)
        (self._hazirlik / gpu.KURULUM_DOSYASI).write_text(json.dumps(kurulum), encoding="utf-8")
        bin_ = self.kok / "bin"
        if bin_.exists():
            try:
                shutil.rmtree(bin_)
            except OSError:
                raise IndirmeHatasi("Eski NVIDIA dosyaları kullanımda; Lotus'u yeniden başlatıp tekrar dene.") from None
        self._hazirlik.rename(bin_)
        shutil.rmtree(self._indirme, ignore_errors=True)
        (self.kok / "deneme.json").unlink(missing_ok=True)

    def _temizle_yarim(self) -> None:
        """Yarıda kalan açma klasörleri (*.tmp) silinir. Tamamlanmış paketler ve yarım indirme (.part) devam için
        kalır; Kaldır hepsini siler."""
        for k in self._hazirlik.glob("*.tmp") if self._hazirlik.exists() else []:
            shutil.rmtree(k, ignore_errors=True)

    # ---- sözlü soru aracı
    def araclar(self) -> list:
        def ekran_karti_durumu() -> str:
            """Ses tanımanın ekran kartında (NVIDIA hızlandırması) mı işlemcide mi çalıştığını ve hızlandırmanın
            kurulu olup olmadığını söyler ("ekran kartı kullanıyor musun"). İndirme BAŞLATMAZ: indirmek için
            kullanıcıyı ⚙ Ayarlar › Ekran kartı hızlandırması bölümüne yönlendir. Sonucu olduğu gibi söyle."""
            d = self.durum()
            ek = ""
            if d["indir"]:
                ek = (" İstersen ⚙ Ayarlar › Ekran kartı hızlandırması bölümünden indirebilirsin "
                      f"(~{d['indirme']}); ben sesli komutla indirmeyi başlatmıyorum.")
            return d["mesaj"] + ek

        return [ekran_karti_durumu]


def _sha256(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(PARCA), b""):
            h.update(parca)
    return h.hexdigest()


def acilis(kok: Path | None = None) -> None:
    """Lotus açılırken (DLL'ler yüklenmeden önce): bekleyen kaldırma, yarım açma klasörleri, DLL klasörünü ekleme."""
    kok = Path(kok or gpu.gpu_dizini())
    try:
        if (kok / "kaldir.isaret").exists() and kok.name == "gpu":
            shutil.rmtree(kok, ignore_errors=True)
            return
        hazirlik = kok / "hazirlik"
        for k in hazirlik.glob("*.tmp") if hazirlik.exists() else []:
            shutil.rmtree(k, ignore_errors=True)
        if gpu.indirilen_kurulum(kok):
            gpu.dll_yollarini_ekle()  # os.add_dll_directory + PATH
    except Exception as e:  # noqa: BLE001  açılış asla bozulmasın
        logging.warning("Ekran kartı klasörü hazırlanamadı: %s", type(e).__name__)
