"""Whisper için NVIDIA ekran kartı (isteğe bağlı: kaynakta requirements-gpu.txt, exe'de ⚙'den indirme).

WHISPER_DEVICE:
- "otomatik" (varsayılan): ekran kartı ve NVIDIA kütüphaneleri (requirements-gpu.txt) varsa, ekran kartı
  ZAMAN SINIRLI AYRI BİR ALT SÜREÇTE denenir; kısa bir sesi doğru yazıya dökerse kullanılır. Takılırsa ya da hata
  verirse alt süreç öldürülür ve işlemci kullanılır. Sonuç veri/gpu_denemesi.json'a yazılır; kütüphaneler,
  sürücü ya da modeller değişmedikçe tekrar denenmez. Ekran kartı ya da kütüphane yoksa hiç deneme yapılmaz.
- "cuda": ekran kartı zorla (deneme yapılmaz; takılırsa sorumluluk kullanıcıda).
- "cpu": her zaman işlemci.

.exe'de NVIDIA kütüphaneleri pakete girmez (paket/lotus.spec). Kullanıcı isterse ⚙ ayarlarından PyPI'dan indirir
(lotus/gpu_indir.py): DLL'ler %LOCALAPPDATA%/Lotus/gpu/bin altına açılır; o zaman exe de ekran kartını aynı yolla
(alt süreçte, "Lotus.exe --gpu-dene") dener. İndirilmediyse exe her zaman işlemciyle çalışır.

Neden alt süreç: device="cuda" eksik cuBLAS/cuDNN DLL'leriyle hata vermeden takılabiliyor (gözlendi). Ana süreçte
takılırsa Lotus hiç açılmaz; alt süreç ise süre dolunca öldürülebilir.
"""
import difflib
import hashlib
import importlib.metadata
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

DENEME_SURESI = 30  # sn: alt süreç bu sürede bitmezse öldürülür
ORNEK_SN = 6.0
BENZERLIK_ESIGI = 0.75  # ekran kartı metni, işlemci metnine bu kadar benzemeli
HIZ_ESIGI = 1.25  # ekran kartı işlemciden en fazla bu kat yavaş olabilir (daha yavaşsa kullanmanın anlamı yok)
# Süre ölçülmeden önce ısınma çalıştırmaları (ilk çalıştırma, özellikle ekran kartında, çok yavaş: çekirdek yükleme,
# bellek ayırma). (ısınma, ölçüm) sayıları; ölçümlerin ortancası alınır. İşlemcide ısınma etkisi küçük, deneme kısa kalsın.
GPU_TUR = (2, 3)
CPU_TUR = (1, 1)
DENEME_SURUMU = 2  # deneme yöntemi değişince önbellek geçersiz olsun (parmak izine girer)
# Ekran kartı sadece "yavaş" bulunduysa (metin doğru) bu kadar sn sonra yeniden denenir: deneme o an ekran kartını
# kullanan bir oyunla çakışmış olabilir (gözlendi: oyun açıkken small 0,5-4,6 sn arası oynadı). Kalıcı kilitlenmesin.
YAVAS_YENIDEN_DENE = 24 * 3600
# Deneme bitmezse (zaman aşımı) ya da hata verirse: ekran kartı o an başka programlarca yoğun kullanılıyorduysa
# (kullanım YOGUN_ESIGI %'den fazla, ör. oyun) ertesi gün, boştaydıysa 7 gün sonra yeniden denenir.
# Kalıcı ret sadece yanlış metin için (ekran kartı çalışıyor ama sonucu bozuk).
YOGUN_ESIGI = 50
YOGUN_YENIDEN_DENE = 24 * 3600
BOS_YENIDEN_DENE = 7 * 24 * 3600
NVIDIA_PAKETLERI = ("nvidia-cublas-cu12", "nvidia-cudnn-cu12")
# İndirilen kurulumda bulunması gereken DLL'ler (ctranslate2 cuBLAS/cuDNN'i, cuDNN de NVRTC'yi çalışırken yükler)
GEREKLI_DLL = ("cublas64_12.dll", "cublasLt64_12.dll", "nvrtc64_120_0.dll", "nvrtc-builtins64_129.dll",
               "cudnn64_9.dll", "cudnn_adv64_9.dll", "cudnn_cnn64_9.dll", "cudnn_engines_precompiled64_9.dll",
               "cudnn_engines_runtime_compiled64_9.dll", "cudnn_graph64_9.dll", "cudnn_heuristic64_9.dll",
               "cudnn_ops64_9.dll")
KURULUM_DOSYASI = "kurulum.json"
EN_AZ_CUDA = 12000  # sürücünün desteklediği CUDA sürümü en az 12.0 olmalı (nvmlSystemGetCudaDriverVersion biçimi)
# GTX 1650 ölçümü (6 sn ses, small beam 5): cpu int8 2242 ms, cuda float16 2740 ms (tensör çekirdeği yok, yavaş),
# cuda int8_float16 572 ms / ~410 MB. tiny: cpu 364 ms, cuda int8_float16 179 ms / ~128 MB.
CUDA_HESAP = "int8_float16"

_log = logging.getLogger("lotus.gpu")


@dataclass
class Secim:
    cihaz: str            # "cuda" ya da "cpu"
    hesap: str            # compute_type: CUDA_HESAP ya da "int8"
    neden: str = ""


ISLEMCI = Secim("cpu", "int8")


# ---------------------------------------------------------------- ortam


def gpu_dizini() -> Path:
    """İndirilen NVIDIA DLL'lerinin kökü: %LOCALAPPDATA%\\Lotus\\gpu (Roaming'e 2 GB koyulmaz). LOTUS_GPU_DIZINI ya da
    LOTUS_KULLANICI_DIZINI (testler, paket denemesi) verilmişse onun altı. config içe aktarılmaz: alt süreç de kullanır.
    Bu fonksiyon klasörü OLUŞTURMAZ."""
    if os.getenv("LOTUS_GPU_DIZINI"):
        return Path(os.environ["LOTUS_GPU_DIZINI"])
    if os.getenv("LOTUS_KULLANICI_DIZINI"):
        return Path(os.environ["LOTUS_KULLANICI_DIZINI"]) / "gpu"
    yerel = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(yerel) / "Lotus" / "gpu"


def indirilen_kurulum(kok: Path | None = None) -> dict | None:
    """Ayarlardan indirilip açılmış NVIDIA DLL'leri (gpu/bin/kurulum.json). Eksik ya da bozuksa None."""
    bin_ = Path(kok or gpu_dizini()) / "bin"
    try:
        k = json.loads((bin_ / KURULUM_DOSYASI).read_text(encoding="utf-8"))
        dosyalar = k["dosyalar"]
        if not isinstance(dosyalar, dict) or not set(GEREKLI_DLL) <= set(dosyalar):
            return None
        for ad, boyut in dosyalar.items():
            if Path(ad).name != ad or (bin_ / ad).stat().st_size != boyut:
                return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return {**k, "klasor": str(bin_)}


def dll_klasorleri() -> list:
    """.venv'deki NVIDIA pip paketlerinin DLL klasörleri (site-packages/nvidia/*/bin) + ayarlardan indirilenler."""
    klasorler = []
    for yol in sys.path:
        nvidia = Path(yol) / "nvidia"
        if nvidia.is_dir():
            klasorler += sorted(str(b) for b in nvidia.glob("*/bin") if b.is_dir())
    indirilen = indirilen_kurulum()
    if indirilen:
        klasorler.append(indirilen["klasor"])
    return list(dict.fromkeys(klasorler))


def venvde_kurulu_mu() -> bool:
    """Kaynaktan çalışırken NVIDIA pip paketleri (requirements-gpu.txt) .venv'de kurulu mu?"""
    return all(_surum(p) for p in NVIDIA_PAKETLERI) and any(
        (Path(y) / "nvidia").is_dir() for y in sys.path)


_eklenen = []


def dll_yollarini_ekle() -> list:
    """cuBLAS/cuDNN DLL'leri bulunabilsin: os.add_dll_directory + PATH (ctranslate2 bunları sonradan yükler)."""
    klasorler = dll_klasorleri()
    for k in klasorler:
        if k in _eklenen:
            continue
        try:
            os.add_dll_directory(k)
        except (OSError, AttributeError):
            pass
        os.environ["PATH"] = k + os.pathsep + os.environ.get("PATH", "")
        _eklenen.append(k)
    return klasorler


def kutuphaneler_var_mi() -> bool:
    return (all(_surum(p) for p in NVIDIA_PAKETLERI) and bool(dll_klasorleri())) or indirilen_kurulum() is not None


def _surum(paket: str) -> str:
    try:
        return importlib.metadata.version(paket)
    except importlib.metadata.PackageNotFoundError:
        return ""


def cuda_cihaz_sayisi() -> int:
    try:
        import ctranslate2
        return int(ctranslate2.get_cuda_device_count())
    except Exception:  # noqa: BLE001  sürücü yok vb.
        return 0


def nvidia_bilgisi(nvml=None, smi=None) -> dict:
    """NVIDIA ekran kartı var mı? {"var", "ad", "surucu", "cuda"} (cuda: 12080 gibi, bilinmiyorsa 0).
    Önce NVML (sürücüyle gelen nvml.dll, alt süreç yok), olmazsa nvidia-smi (5 sn sınırlı). Hata vermez."""
    try:
        return (nvml or _nvml_bilgisi)()
    except Exception:  # noqa: BLE001  sürücü/NVML yok
        pass
    try:
        return (smi or _smi_bilgisi)()
    except Exception:  # noqa: BLE001
        return {"var": False, "ad": "", "surucu": "", "cuda": 0}


def _nvml_bilgisi() -> dict:
    import pynvml
    pynvml.nvmlInit()
    try:
        if pynvml.nvmlDeviceGetCount() < 1:
            return {"var": False, "ad": "", "surucu": "", "cuda": 0}
        ad = pynvml.nvmlDeviceGetName(pynvml.nvmlDeviceGetHandleByIndex(0))
        surucu = pynvml.nvmlSystemGetDriverVersion()
        try:
            cuda = int(pynvml.nvmlSystemGetCudaDriverVersion())
        except Exception:  # noqa: BLE001
            cuda = 0
        coz = lambda x: x.decode() if isinstance(x, bytes) else str(x)  # noqa: E731
        return {"var": True, "ad": coz(ad), "surucu": coz(surucu), "cuda": cuda}
    finally:
        pynvml.nvmlShutdown()


def _smi_bilgisi() -> dict:
    r = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                       capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    satir = (r.stdout or "").strip().splitlines()[:1]
    if r.returncode != 0 or not satir:
        return {"var": False, "ad": "", "surucu": "", "cuda": 0}
    ad, _, surucu = satir[0].partition(",")
    return {"var": True, "ad": ad.strip(), "surucu": surucu.strip(), "cuda": 0}


def surucu_surumu() -> str:
    try:
        import pynvml
        pynvml.nvmlInit()
        try:
            s = pynvml.nvmlSystemGetDriverVersion()
            return s.decode() if isinstance(s, bytes) else str(s)
        finally:
            pynvml.nvmlShutdown()
    except Exception:  # noqa: BLE001
        return ""


def parmak_izi(modeller) -> str:
    """Kütüphaneler, sürücü ya da modeller değişince değişir (deneme yeniden yapılır)."""
    parcalar = [f"ctranslate2={_surum('ctranslate2')}", f"faster-whisper={_surum('faster-whisper')}",
                *(f"{p}={_surum(p)}" for p in NVIDIA_PAKETLERI), f"surucu={surucu_surumu()}",
                f"indirilen={(indirilen_kurulum() or {}).get('kimlik', '')}",
                f"modeller={','.join(modeller)}", f"python={sys.version_info[:2]}", f"deneme={DENEME_SURUMU}"]
    return hashlib.sha256("|".join(parcalar).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- alt süreçte deneme


def ornek_ses_yolu() -> str:
    """Doğruluk karşılaştırması için konuşma örneği (geliştirme klasöründe varsa; pakete hiç girmez)."""
    from . import config
    klasor = config.KOK / "ses_ornekleri"
    for ad in ("live_4_Zephyr.wav",):
        if (klasor / ad).exists():
            return str(klasor / ad)
    adaylar = sorted(klasor.glob("*.wav")) if klasor.is_dir() else []
    return str(adaylar[0]) if adaylar else ""


def alt_surec_komutu(modeller, ornek: str) -> list:
    if getattr(sys, "frozen", False):  # exe: aynı exe, main.py en başta "--gpu-dene"yi yakalar (config yüklenmez)
        return [sys.executable, "--gpu-dene", ",".join(modeller), ornek or "-"]
    return [sys.executable, "-m", "lotus.gpu", "--dene", ",".join(modeller), ornek or "-"]


def sonuc_dosyasi() -> Path:
    """Exe alt süreci penceresiz (konsolsuz) çalışır; sonucu stdout'a ek olarak buraya da yazar."""
    return gpu_dizini() / "deneme_sonucu.json"


def gpu_kullanimi(ornek: int = 3, aralik: float = 0.2) -> int | None:
    """Ekran kartının o anki kullanımı (%, birkaç örneğin en yükseği). Okunamazsa None."""
    try:
        import pynvml
        pynvml.nvmlInit()
        try:
            h = pynvml.nvmlDeviceGetHandleByIndex(0)
            degerler = []
            for i in range(ornek):
                if i:
                    time.sleep(aralik)
                degerler.append(int(pynvml.nvmlDeviceGetUtilizationRates(h).gpu))
            return max(degerler)
        finally:
            pynvml.nvmlShutdown()
    except Exception:  # noqa: BLE001
        return None


def dene(modeller, calistir=None, sure: float | None = None, kullanim=None) -> dict:
    """Ekran kartını alt süreçte dener. {"ok": bool, "neden": str, "modeller": {...}} döndürür.
    Deneme bitmez ya da hata verirse sonuca "kullanim" (denemeden hemen önce, başka programların ekran kartı
    kullanımı, %) ve "yogun" eklenir: yeniden deneme zamanı buna göre seçilir (secim_yap).
    calistir: subprocess.run yerine, kullanim: gpu_kullanimi yerine (testlerde sahte)."""
    calistir = calistir or subprocess.run
    sure = DENEME_SURESI if sure is None else sure
    yuk = (kullanim or gpu_kullanimi)()  # deneme başlamadan: kendi yükümüz karışmasın

    def basarisiz(neden: str) -> dict:
        return {"ok": False, "neden": neden, "kullanim": yuk, "yogun": yuk is not None and yuk > YOGUN_ESIGI}
    komut = alt_surec_komutu(modeller, ornek_ses_yolu())
    try:
        sonuc_dosyasi().unlink(missing_ok=True)  # eski sonuç okunmasın
    except OSError:
        pass
    bas = time.monotonic()
    try:
        r = calistir(komut, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=sure,
                     cwd=str(Path(__file__).resolve().parent.parent),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:  # subprocess.run süre dolunca alt süreci öldürür
        return basarisiz(f"ekran kartı denemesi {sure:g} sn içinde bitmedi (takıldı), işlemci kullanılacak")
    except OSError as e:
        return basarisiz(f"deneme başlatılamadı ({type(e).__name__})")
    satirlar = [s for s in (r.stdout or "").splitlines() if s.startswith("{")]
    if r.returncode == 0 and not satirlar:  # exe alt süreci: stdout yok, sonuç dosyada
        try:
            satirlar = [s for s in sonuc_dosyasi().read_text(encoding="utf-8").splitlines() if s.startswith("{")]
        except OSError:
            pass
    if r.returncode != 0 or not satirlar:
        son = (r.stderr or "").strip().splitlines()[-1:] or [""]
        return basarisiz(f"ekran kartı denemesi hata verdi (çıkış {r.returncode}): {son[0][:200]}")
    try:
        sonuc = json.loads(satirlar[-1])
    except ValueError:
        return basarisiz("deneme sonucu okunamadı")
    sonuc["sure_sn"] = round(time.monotonic() - bas, 1)
    return sonuc


def _alt_surec(modeller: list, ornek: str) -> int:
    """Alt süreç: her modeli ekran kartında (ve karşılaştırma için işlemcide) yazıya döker, JSON basar."""
    dll_yollarini_ekle()
    import numpy as np
    from faster_whisper import WhisperModel
    if ornek and ornek != "-" and Path(ornek).exists():
        from faster_whisper import decode_audio
        ses = decode_audio(ornek, sampling_rate=16000)[: int(ORNEK_SN * 16000)]
    else:  # örnek yoksa: sadece takılmadan ve hatasız çalıştığı denetlenir
        t = np.arange(int(2 * 16000)) / 16000
        ses = (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        ornek = ""
    vram = _vram_mb()
    sonuc = {"ok": True, "modeller": {}, "ornek": bool(ornek)}
    for ad in modeller:
        def yaz(m):
            s, _ = m.transcribe(ses, language="tr", beam_size=1, without_timestamps=True,
                                condition_on_previous_text=False)
            return " ".join(p.text for p in s).strip()

        def olc(m, tur):
            isinma, olcum = tur
            for _ in range(isinma):  # ısınma: ilk çalıştırmalar (çekirdek yükleme, bellek ayırma) ölçülmez
                yaz(m)
            sureler, metin = [], ""
            for _ in range(olcum):
                bas = time.perf_counter()
                metin = yaz(m)
                sureler.append(round((time.perf_counter() - bas) * 1000))
            return metin, sorted(sureler)[len(sureler) // 2]
        cpu_model = WhisperModel(ad, device="cpu", compute_type="int8", cpu_threads=4)
        gpu_model = WhisperModel(ad, device="cuda", compute_type=CUDA_HESAP)
        cpu_metin, cpu_ms = olc(cpu_model, CPU_TUR)
        gpu_metin, gpu_ms = olc(gpu_model, GPU_TUR)
        k = karar(cpu_metin, gpu_metin, cpu_ms, gpu_ms, bool(ornek))
        k["vram_mb"] = (_vram_mb() - vram) if vram is not None else None
        sonuc["modeller"][ad] = k
        sonuc["ok"] = sonuc["ok"] and k["ok"]
        del gpu_model, cpu_model
    print(json.dumps(sonuc, ensure_ascii=False))
    if getattr(sys, "frozen", False):
        try:
            sonuc_dosyasi().parent.mkdir(parents=True, exist_ok=True)
            sonuc_dosyasi().write_text(json.dumps(sonuc, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return 0


def alt_surec_ana(argv: list) -> int:
    """Exe'de "Lotus.exe --gpu-dene <modeller> <örnek>": penceresiz exe'de stdout/stderr yok, boş akışa bağlanır."""
    if sys.stdout is None or sys.stderr is None:
        bos = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        sys.stdout = sys.stdout or bos
        sys.stderr = sys.stderr or bos
    if not argv:
        return 2
    return _alt_surec(argv[0].split(","), argv[1] if len(argv) > 1 else "")


def karar(cpu_metin: str, gpu_metin: str, cpu_ms: float, gpu_ms: float, ornek: bool = True) -> dict:
    """Ekran kartı kullanılsın mı? İki koşul: metin işlemcidekine benziyor (doğru çalışıyor) VE ekran kartı
    işlemciden belirgin yavaş değil (ısınmadan sonra ölçülen süreyle)."""
    benzerlik = difflib.SequenceMatcher(None, cpu_metin.lower(), gpu_metin.lower()).ratio() if ornek else None
    dogru = (benzerlik is None) or (benzerlik >= BENZERLIK_ESIGI and len(gpu_metin) > 3)
    hizli = gpu_ms <= cpu_ms * HIZ_ESIGI
    neden = "" if dogru and hizli else (
        "ekran kartı metni işlemcidekinden farklı" if not dogru
        else f"ekran kartı işlemciden yavaş ({gpu_ms:.0f} ms / {cpu_ms:.0f} ms)")
    return {"ok": dogru and hizli, "cpu_ms": cpu_ms, "gpu_ms": gpu_ms, "benzerlik": benzerlik, "neden": neden,
            "yavas": dogru and not hizli}


def _vram_mb():
    try:
        import pynvml
        pynvml.nvmlInit()
        try:
            return round(pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0)).used / 2**20)
        finally:
            pynvml.nvmlShutdown()
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- seçim


def yeniden_deneme_suresi(sonuc: dict) -> float | None:
    """Deneme sonucu ne kadar sonra yeniden denensin (sn)? None: hiç (başarılı ya da kalıcı ret).
    - Bir model sadece yavaş bulunduysa: ertesi gün (deneme bir oyunla çakışmış olabilir).
    - Deneme bitmediyse / hata verdiyse: ekran kartı yoğunken ertesi gün, boştayken 7 gün sonra.
    - Yanlış metin: kalıcı ret (ekran kartı çalışıyor ama sonucu bozuk)."""
    modeller = sonuc.get("modeller") or {}
    if any((v or {}).get("yavas") for v in modeller.values()):
        return YAVAS_YENIDEN_DENE
    if not sonuc.get("ok") and not modeller:  # zaman aşımı, çökme, başlatılamadı, okunamadı
        return YOGUN_YENIDEN_DENE if sonuc.get("yogun") else BOS_YENIDEN_DENE
    return None


def secim_yap(modeller, ayar: str | None = None, onbellek: Path | None = None, paket: bool | None = None,
              cihaz_sayisi=None, kutuphane=None, dene_=None, simdi=None, indirilen=None) -> dict:
    """Her model için Secim. ayar: config.WHISPER_DEVICE. Testler için bağımlılıklar değiştirilebilir.
    indirilen: exe'de ayarlardan indirilmiş NVIDIA DLL'leri var mı (None: diske bakılır)."""
    from . import config
    ayar = (ayar if ayar is not None else config.WHISPER_DEVICE).strip().lower()
    paket = bool(getattr(sys, "frozen", False)) if paket is None else paket
    modeller = list(dict.fromkeys(modeller))
    indirilen = (indirilen_kurulum() is not None) if indirilen is None else indirilen
    if paket and not indirilen:  # exe: NVIDIA kütüphaneleri pakette yok; ayarlardan indirilmediyse işlemci
        return {m: Secim("cpu", "int8", "exe: işlemci (NVIDIA hızlandırması indirilmedi)") for m in modeller}
    if ayar in ("cpu", "işlemci", "islemci"):
        return {m: Secim("cpu", "int8", "WHISPER_DEVICE=cpu") for m in modeller}
    kutuphane = (kutuphaneler_var_mi() if not paket else True) if kutuphane is None else kutuphane
    if ayar == "cuda":
        dll_yollarini_ekle()
        return {m: Secim("cuda", CUDA_HESAP, "WHISPER_DEVICE=cuda") for m in modeller}
    # otomatik: ekran kartı ya da kütüphane yoksa hiç deneme yok (gecikme yok)
    if not kutuphane:
        return {m: Secim("cpu", "int8", "NVIDIA kütüphaneleri kurulu değil") for m in modeller}
    sayi = cuda_cihaz_sayisi() if cihaz_sayisi is None else cihaz_sayisi()
    if sayi < 1:
        return {m: Secim("cpu", "int8", "NVIDIA ekran kartı yok") for m in modeller}
    onbellek = Path(onbellek or (config.VERI / "gpu_denemesi.json"))
    iz = parmak_izi(modeller)
    try:
        kayit = json.loads(onbellek.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kayit = {}
    simdi = time.time() if simdi is None else simdi
    if kayit.get("parmak_izi") != iz or simdi >= kayit.get("yeniden_dene", float("inf")):
        _log.warning("Ekran kartı deneniyor (alt süreç, en fazla %s sn)...", DENEME_SURESI)
        sonuc = (dene_ or dene)(modeller)
        kayit = {"parmak_izi": iz, "tarih": time.strftime("%Y-%m-%d %H:%M"), "sonuc": sonuc}
        bekle = yeniden_deneme_suresi(sonuc)
        if bekle is not None:
            kayit["yeniden_dene"] = simdi + bekle
        try:
            onbellek.parent.mkdir(parents=True, exist_ok=True)
            onbellek.write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            _log.warning("Ekran kartı deneme sonucu kaydedilemedi: %s", type(e).__name__)
        _log.warning("Ekran kartı denemesi: %s", json.dumps(sonuc, ensure_ascii=False))
    sonuc = kayit.get("sonuc") or {}
    secim = {}
    for m in modeller:
        mk = (sonuc.get("modeller") or {}).get(m) or {}
        if sonuc.get("ok") or mk.get("ok"):
            secim[m] = Secim("cuda", CUDA_HESAP, "ekran kartı denemesi başarılı")
        else:
            secim[m] = Secim("cpu", "int8", mk.get("neden") or sonuc.get("neden") or "ekran kartı denemesi başarısız")
    if any(s.cihaz == "cuda" for s in secim.values()):
        dll_yollarini_ekle()
    return secim


if __name__ == "__main__" and sys.argv[1:2] == ["--dene"]:
    sys.exit(_alt_surec(sys.argv[2].split(","), sys.argv[3] if len(sys.argv) > 3 else ""))
