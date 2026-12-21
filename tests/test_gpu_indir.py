"""NVIDIA hızlandırmasını isteğe bağlı indirme (lotus/gpu_indir.py). Ağ ve disk taklit edilir: sahte tekerlekler
tmp_path'te üretilir, gerçek PyPI'ya ya da %LOCALAPPDATA%'ya hiç gidilmez."""
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

from lotus import gpu, gpu_indir
from lotus.gpu_indir import GpuIndirici, Tekerlek

KOK = Path(__file__).resolve().parent.parent
GB = 10**9


# ---------------------------------------------------------------- sahte tekerlekler ve sunucu

def tekerlek_yap(paket, klasor, dll: dict, ek=None) -> bytes:
    """dll: ad → içerik (bayt). ek: tekerleğe eklenecek başka adlar."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for ad, icerik in dll.items():
            z.writestr(klasor + ad, icerik)
        z.writestr(f"{paket}.dist-info/METADATA", "Name: " + paket)
        for ad, icerik in (ek or {}).items():
            z.writestr(ad, icerik)
    return b.getvalue()


def tanim(paket, veri: bytes, klasor, dll: dict) -> Tekerlek:
    dosya = paket.replace("-", "_") + "-1.0-py3-none-win_amd64.whl"
    return Tekerlek(paket, "1.0", dosya, gpu_indir.PYPI_ONEKI + "aa/bb/" + dosya,
                    hashlib.sha256(veri).hexdigest(), len(veri), klasor, {ad: len(i) for ad, i in dll.items()})


DLL_A = {"a1.dll": b"A" * 3000, "a2.dll": b"B" * 1500}
DLL_B = {"b1.dll": b"C" * 5000}


def paketler_yap(dll_a=DLL_A, dll_b=DLL_B, ek_a=None):
    va = tekerlek_yap("paket-a", "nvidia/a/bin/", dll_a, ek_a)
    vb = tekerlek_yap("paket-b", "nvidia/b/bin/", dll_b)
    ta = tanim("paket-a", va, "nvidia/a/bin/", dll_a)
    tb = tanim("paket-b", vb, "nvidia/b/bin/", dll_b)
    return (ta, tb), {ta.url: va, tb.url: vb}


class Yanit:
    def __init__(self, sunucu, url, bas):
        self.sunucu, self.url, self.bas = sunucu, url, bas

    def __enter__(self):
        s = self.sunucu
        veri = s.dosyalar[self.url]
        if s.durum != 200:
            self.status_code, self.headers, self._veri = s.durum, {}, b""
        elif self.bas and s.range:
            self.status_code = 206
            self.headers = {"content-range": f"bytes {self.bas}-{len(veri) - 1}/{len(veri)}"}
            self._veri = veri[self.bas:]
        else:
            self.status_code, self.headers, self._veri = 200, {}, veri
        return self

    def __exit__(self, *a):
        return False

    def iter_bytes(self, n):
        s = self.sunucu
        for i in range(0, len(self._veri), 1000):
            if s.kop is not None and s.gonderilen >= s.kop:
                s.kop = None
                raise ConnectionResetError("koptu")
            if s.iptal_et is not None and s.gonderilen >= s.iptal_et:
                s.iptal_et = None
                s.indirici.iptal()
            parca = self._veri[i:i + 1000]
            s.gonderilen += len(parca)
            yield parca


class Sunucu:
    def __init__(self, dosyalar, durum=200, range_=True):
        self.dosyalar, self.durum, self.range = dict(dosyalar), durum, range_
        self.istekler = []
        self.kop = None        # bu kadar bayttan sonra bağlantı kopsun
        self.iptal_et = None   # bu kadar bayttan sonra kullanıcı "İptal"e bassın
        self.gonderilen = 0
        self.indirici = None

    def __call__(self, url, bas):
        self.istekler.append((url, bas))
        return Yanit(self, url, bas)


NV_VAR = {"var": True, "ad": "NVIDIA GeForce GTX 1650", "surucu": "570.00", "cuda": 12080}
NV_YOK = {"var": False, "ad": "", "surucu": "", "cuda": 0}


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    kok = tmp_path / "Lotus" / "gpu"
    monkeypatch.setenv("LOTUS_GPU_DIZINI", str(kok))
    paketler, dosyalar = paketler_yap()
    monkeypatch.setattr(gpu, "GEREKLI_DLL", ("a1.dll", "a2.dll", "b1.dll"))
    monkeypatch.setattr(gpu, "_eklenen", [])

    def kur(nv=NV_VAR, kaynak=False, bos=50 * GB, dene=None, aktif=("cpu", ""), paketler_=None, dosyalar_=None,
            **sunucu_ayar):
        s = Sunucu(dosyalar_ or dosyalar, **sunucu_ayar)
        denemeler = []

        def dene_():
            denemeler.append(1)
            return dene() if callable(dene) else (dene or {"ok": True, "neden": "ekran kartı denemesi başarılı"})
        g = GpuIndirici(kok=kok, paketler=paketler_ or paketler, bilgi=lambda: nv, kaynak=lambda: kaynak,
                        bos_yer=lambda yol: bos, ac=s, dene=dene_, aktif=lambda: aktif)
        s.indirici = g
        g.sunucu, g.denemeler = s, denemeler
        return g
    kur.kok, kur.paketler, kur.dosyalar = kok, paketler, dosyalar
    return kur


def bitir(g: GpuIndirici, beklenen_ok=True):
    r = g.indir()
    assert r["ok"] is beklenen_ok, r
    if r["ok"]:
        g._is.join(20)
        assert not g.calisiyor_mu()
    return g.durum()


# ---------------------------------------------------------------- sabit PyPI tekerlekleri

def test_paketler_sabit_pypi_adresi_hash_ve_surumler():
    gereken = (KOK / "requirements-gpu.txt").read_text(encoding="utf-8")
    assert "nvidia-cudnn-cu12==9.10.2.21" in gereken and "nvidia-cublas-cu12>=12.4,<13" in gereken
    adlar = {t.paket: t for t in gpu_indir.PAKETLER}
    assert adlar["nvidia-cudnn-cu12"].surum == "9.10.2.21"
    assert adlar["nvidia-cublas-cu12"].surum.startswith("12.")
    assert adlar["nvidia-cuda-nvrtc-cu12"].surum.startswith("12.")  # cuBLAS'ın bağımlılığı
    for t in gpu_indir.PAKETLER:
        assert t.url.startswith("https://files.pythonhosted.org/packages/")
        assert t.url.rsplit("/", 1)[-1] == t.dosya and t.dosya.endswith("-py3-none-win_amd64.whl")
        assert t.dosya.startswith(t.paket.replace("-", "_") + "-" + t.surum + "-")
        assert re.fullmatch(r"[0-9a-f]{64}", t.sha256) and t.boyut > 10**7
        assert t.klasor.startswith("nvidia/") and t.klasor.endswith("/bin/")
    tum_dll = {ad for t in gpu_indir.PAKETLER for ad in t.dll}
    assert tum_dll == set(gpu.GEREKLI_DLL)
    assert "nvblas64_12.dll" not in tum_dll and "nvrtc64_120_0.alt.dll" not in tum_dll  # gereksizler alınmaz
    assert 1.2 * GB < gpu_indir.indirme_boyutu() < 1.5 * GB
    assert 1.8 * GB < gpu_indir.disk_boyutu() < 2.0 * GB
    assert gpu_indir.gereken_yer() > gpu_indir.disk_boyutu()


def test_pip_ve_kod_calistirma_yok():
    kaynak = (KOK / "lotus" / "gpu_indir.py").read_text(encoding="utf-8")
    for yasak in ["import subprocess", "subprocess.", "pip install", "import pip", "exec(", "eval(", "runas",
                  "ShellExecute", "importlib.import_module", "html_url", "follow_redirects=True"]:
        assert yasak not in kaynak, yasak


def test_http_istegi_sadece_user_agent_ve_range(monkeypatch):
    import httpx
    from lotus import surum
    gelen = {}

    class SahteIstemci:
        def __init__(self, **kw):
            gelen["istemci"] = kw

        def stream(self, yontem, url, headers=None):
            gelen.update(yontem=yontem, url=url, headers=headers)
            return self

        def close(self):
            pass
    monkeypatch.setattr(httpx, "Client", SahteIstemci)
    gpu_indir._HttpYanit("https://files.pythonhosted.org/packages/x.whl", 0)
    assert gelen["headers"] == {"User-Agent": f"Lotus/{surum.SURUM}"}
    assert gelen["istemci"]["follow_redirects"] is False
    gpu_indir._HttpYanit("https://files.pythonhosted.org/packages/x.whl", 1234)
    assert gelen["headers"] == {"User-Agent": f"Lotus/{surum.SURUM}", "Range": "bytes=1234-"}


# ---------------------------------------------------------------- algılama ve durum

def test_nvidia_yoksa_secenek_yok_ve_indirme_baslamaz(ortam):
    g = ortam(nv=NV_YOK)
    d = g.durum()
    assert d["kod"] == "yok" and "NVIDIA ekran kartı bulunamadı" in d["mesaj"]
    assert not (d["indir"] or d["kaldir"] or d["iptal"])
    assert g.indir()["ok"] is False and g.sunucu.istekler == []
    assert not ortam.kok.exists()


def test_kaynaktan_calisirken_zaten_kurulu(ortam):
    g = ortam(kaynak=True, aktif=("cuda", "ekran kartı denemesi başarılı"))
    d = g.durum()
    assert d["kod"] == "kaynak" and "zaten kurulu" in d["mesaj"] and "ekran kartında" in d["mesaj"]
    assert d["indir"] is False and g.indir()["ok"] is False and g.sunucu.istekler == []


def test_indirilebilir_boyut_ve_bos_yer_gosterilir(ortam):
    d = ortam(bos=40 * GB).durum()
    assert d["kod"] == "indirilebilir" and d["indir"] is True
    assert "indirilir" in d["mesaj"] and "yer kaplar" in d["mesaj"] and "boş" in d["mesaj"]
    assert d["indirme"].endswith("GB") and d["disk"].endswith("GB") and d["gereken"].endswith("GB")


def test_yer_yoksa_baslatilmaz(ortam):
    g = ortam(bos=1000)
    d = g.durum()
    assert d["kod"] == "yer_yok" and d["indir"] is False and "Diskte yeterli yer yok" in d["mesaj"]
    assert g.indir()["ok"] is False and g.sunucu.istekler == []


def test_surucu_cuda_12_desteklemiyorsa_indirme_yok(ortam):
    g = ortam(nv={**NV_VAR, "cuda": 11080})
    assert g.durum()["kod"] == "surucu_eski" and g.indir()["ok"] is False


def test_nvidia_bilgisi_hata_vermez():
    def patla():
        raise OSError("nvml yok")
    assert gpu.nvidia_bilgisi(nvml=patla, smi=patla) == NV_YOK
    assert gpu.nvidia_bilgisi(nvml=patla, smi=lambda: NV_VAR)["var"] is True
    assert gpu.nvidia_bilgisi(nvml=lambda: NV_VAR, smi=patla)["ad"] == "NVIDIA GeForce GTX 1650"


# ---------------------------------------------------------------- indirme ve kurulum

def test_basarili_indirme_kurar_dener_ve_yeniden_baslat_der(ortam):
    g = ortam()
    d = bitir(g)
    assert d["kod"] == "yeniden_baslat" and d["kaldir"] is True and "yeniden başlatınca" in d["mesaj"]
    bin_ = ortam.kok / "bin"
    assert sorted(p.name for p in bin_.iterdir()) == ["a1.dll", "a2.dll", "b1.dll", "kurulum.json"]
    assert (bin_ / "a1.dll").read_bytes() == DLL_A["a1.dll"]
    assert not (ortam.kok / "indirme").exists() and not (ortam.kok / "hazirlik").exists()
    assert not list(ortam.kok.rglob("*.whl")) and not list(ortam.kok.rglob("METADATA"))  # yalnız DLL'ler
    k = gpu.indirilen_kurulum(ortam.kok)
    assert k and k["paketler"] == {"paket-a": "1.0", "paket-b": "1.0"} and k["kaynak"] == "PyPI"
    assert g.denemeler == [1]
    assert [b for _, b in g.sunucu.istekler] == [0, 0]
    assert all(u.startswith(gpu_indir.PYPI_ONEKI) for u, _ in g.sunucu.istekler)


def test_deneme_basarisizsa_islemcide_kalir_ve_durust_soyler(ortam):
    g = ortam(dene={"ok": False, "neden": "ekran kartı denemesi 30 sn içinde bitmedi (takıldı)"})
    d = bitir(g)
    assert d["kod"] == "calismadi" and "işlemciyle çalışmaya devam" in d["mesaj"] and "takıldı" in d["mesaj"]
    assert d["kaldir"] is True


def test_deneme_patlarsa_lotus_cokmez(ortam):
    def patla():
        raise RuntimeError("cuda yok")
    d = bitir(ortam(dene=patla))
    assert d["kod"] == "calismadi" and "başlatılamadı" in d["mesaj"]


def test_ekran_kartinda_calisiyorsa(ortam):
    bitir(ortam())
    d = ortam(aktif=("cuda", "ekran kartı denemesi başarılı")).durum()
    assert d["kod"] == "calisiyor" and "ekran kartında" in d["mesaj"]


def test_sonraki_acilista_islemcideyse_acilis_nedeni_soylenir(ortam):
    bitir(ortam())
    d = ortam(aktif=("cpu", "ekran kartı metni işlemcidekinden farklı")).durum()  # yeni oturum
    assert d["kod"] == "calismadi" and "işlemcidekinden farklı" in d["mesaj"]


def test_hash_uyusmazsa_dosya_silinir_ve_durur(ortam):
    paketler, dosyalar = ortam.paketler, dict(ortam.dosyalar)
    bozuk = bytearray(dosyalar[paketler[1].url])
    bozuk[-5] ^= 0xFF  # aynı boyut, farklı içerik
    dosyalar[paketler[1].url] = bytes(bozuk)
    g = ortam(dosyalar_=dosyalar)
    d = bitir(g)
    assert d["kod"] == "hata" and "SHA-256" in d["mesaj"] and "silindi" in d["mesaj"]
    assert not list(ortam.kok.rglob(paketler[1].dosya + "*"))  # ne .part ne .whl
    assert not (ortam.kok / "bin").exists() and gpu.indirilen_kurulum(ortam.kok) is None
    assert g.denemeler == []


def test_fazla_veri_gelirse_silinir(ortam):
    paketler, dosyalar = ortam.paketler, dict(ortam.dosyalar)
    dosyalar[paketler[0].url] += b"x" * 5000
    d = bitir(ortam(dosyalar_=dosyalar))
    assert d["kod"] == "hata" and not list(ortam.kok.rglob(paketler[0].dosya + "*"))


def test_sunucu_hatasi_durust_mesaj(ortam):
    d = bitir(ortam(durum=503))
    assert d["kod"] == "hata" and "HTTP 503" in d["mesaj"] and d["indir"] is True


def test_baglanti_koparsa_kaldigi_yerden_devam_eder(ortam):
    g = ortam()
    g.sunucu.kop = 2500
    d = bitir(g)
    assert d["kod"] == "hata" and "kaldığı yerden" in d["mesaj"] and d["indir"] is True
    yarim = ortam.kok / "indirme" / (ortam.paketler[0].dosya + ".part")
    assert yarim.exists() and 0 < yarim.stat().st_size < ortam.paketler[0].boyut
    oncesi = yarim.stat().st_size
    d = bitir(g)
    assert d["kod"] == "yeniden_baslat"
    assert (ortam.paketler[0].url, oncesi) in g.sunucu.istekler  # Range: bytes=<oncesi>-


def test_sunucu_range_desteklemezse_bastan_indirir(ortam):
    g = ortam(range_=False)
    g.sunucu.kop = 2500
    bitir(g)
    assert bitir(g)["kod"] == "yeniden_baslat"
    assert (ortam.kok / "bin" / "a1.dll").read_bytes() == DLL_A["a1.dll"]


def test_bitmis_paket_yeniden_indirilmez(ortam):
    g = ortam()
    boyut_a = ortam.paketler[0].boyut
    g.sunucu.kop = boyut_a + 1500  # A biter ve açılır, B'de kopar
    bitir(g)
    assert (ortam.kok / "hazirlik" / "paket-a.tamam").exists()
    g.sunucu.istekler.clear()
    assert bitir(g)["kod"] == "yeniden_baslat"
    assert [u for u, _ in g.sunucu.istekler] == [ortam.paketler[1].url]


def test_iptal_yarim_dosyayi_devam_icin_tutar_gecici_aciklari_siler(ortam):
    g = ortam()
    g.sunucu.iptal_et = 2000
    d = bitir(g)
    assert d["kod"] == "iptal" and "kaldığı yerden" in d["mesaj"] and d["indir"] is True and d["kaldir"] is True
    assert not list(ortam.kok.rglob("*.tmp")) and not (ortam.kok / "bin").exists()
    assert (ortam.kok / "indirme" / (ortam.paketler[0].dosya + ".part")).exists()
    assert bitir(g)["kod"] == "yeniden_baslat"


def test_acarken_iptal_gecici_klasoru_siler(ortam, tmp_path):
    g = ortam()
    t = ortam.paketler[0]
    tekerlek = tmp_path / t.dosya
    tekerlek.write_bytes(ortam.dosyalar[t.url])
    g._hazirlik.mkdir(parents=True)
    g._iptal.set()
    with pytest.raises(gpu_indir._Iptal):
        g._ac_tekerlek(tekerlek, t)
    assert not list(g._hazirlik.iterdir())  # paket-a.tmp silindi, yarım DLL yok


def test_iptal_sureyken_dugme(ortam):
    g = ortam()
    assert g.iptal()["ok"] is False  # süren indirme yokken


@pytest.mark.parametrize("kotu_ad", [
    "nvidia/a/bin/../../../../kacak.dll",
    "../kacak.dll",
    "/mutlak/kacak.dll",
    "C:/Windows/kacak.dll",
    "C:kacak.dll",  # sürücü-göreli (zipfile ters bölüyü zaten "/"ye çevirir)
])
def test_zip_yol_gecisi_reddedilir(ortam, tmp_path, kotu_ad):
    paketler, dosyalar = paketler_yap(ek_a={kotu_ad: b"KOTU"})
    g = ortam(paketler_=paketler, dosyalar_=dosyalar)
    d = bitir(g)
    assert d["kod"] == "hata" and "güvenli olmayan" in d["mesaj"]
    assert not [p for p in tmp_path.rglob("kacak.dll")]
    assert not list(ortam.kok.rglob("*.whl")) and not (ortam.kok / "bin").exists()


@pytest.mark.parametrize("ad, guvenli", [
    ("nvidia/cudnn/bin/cudnn64_9.dll", True),
    ("nvidia_cudnn_cu12-9.10.2.21.dist-info/RECORD", True),
    ("../x", False), ("a/../../x", False), ("/x", False), ("C:x", False), ("C:/x", False), ("a\\b", False),
    ("", False), (None, False), ("a\x00b", False),
])
def test_guvenli_ad(ad, guvenli):
    assert gpu_indir.guvenli_ad(ad) is guvenli


def test_dll_boyutu_beklenenden_farkliysa_durur(ortam):
    paketler, dosyalar = paketler_yap()
    a = paketler[0]
    yanlis = Tekerlek(a.paket, a.surum, a.dosya, a.url, a.sha256, a.boyut, a.klasor, {**a.dll, "a1.dll": 1})
    d = bitir(ortam(paketler_=(yanlis, paketler[1]), dosyalar_=dosyalar))
    assert d["kod"] == "hata" and "boyutu" in d["mesaj"] and not (ortam.kok / "bin").exists()


def test_beklenen_dll_yoksa_durur(ortam):
    paketler, dosyalar = paketler_yap()
    a = paketler[0]
    eksik = Tekerlek(a.paket, a.surum, a.dosya, a.url, a.sha256, a.boyut, a.klasor, {**a.dll, "yok.dll": 10})
    d = bitir(ortam(paketler_=(eksik, paketler[1]), dosyalar_=dosyalar))
    assert d["kod"] == "hata" and "bulunamadı" in d["mesaj"]


def test_pypi_disi_adres_reddedilir(ortam):
    paketler, dosyalar = paketler_yap()
    a = paketler[0]
    kotu = Tekerlek(a.paket, a.surum, a.dosya, "https://kotu.example/" + a.dosya, a.sha256, a.boyut, a.klasor, a.dll)
    g = ortam(paketler_=(kotu, paketler[1]), dosyalar_={**dosyalar, kotu.url: dosyalar[a.url]})
    d = bitir(g)
    assert d["kod"] == "hata" and "PyPI" in d["mesaj"] and g.sunucu.istekler == []


def test_indirme_suruyorken_ikinci_kez_baslamaz(ortam):
    import threading
    g = ortam()
    bekle = threading.Event()
    eski = g.sunucu.__call__

    def yavas(url, bas):
        bekle.wait(5)
        return eski(url, bas)
    g._ac = yavas
    assert g.indir()["ok"] is True
    assert g.indir()["ok"] is False
    d = g.durum()
    assert d["kod"] == "indiriliyor" and d["iptal"] is True and d["yuzde"] == 0
    bekle.set()
    g._is.join(20)


# ---------------------------------------------------------------- kaldırma ve açılış

def test_kaldir_klasoru_siler_islemciye_doner(ortam):
    g = ortam()
    bitir(g)
    r = g.kaldir()
    assert r["ok"] is True and "kaldırıldı" in r["mesaj"]
    assert not ortam.kok.exists() and g.durum()["kod"] == "indirilebilir"
    assert gpu.indirilen_kurulum(ortam.kok) is None


def test_kaldir_yarim_indirmeyi_de_siler(ortam):
    g = ortam()
    g.sunucu.kop = 2500
    bitir(g)
    assert g.kaldir()["ok"] is True and not ortam.kok.exists()


def test_kullanimdaki_dll_acilista_silinir(ortam, monkeypatch):
    bitir(ortam())
    g = ortam(aktif=("cuda", ""))
    r = g.kaldir()
    assert r["ok"] is True and r.get("yeniden") is True and "yeniden başlayınca" in r["mesaj"]
    assert (ortam.kok / "bin" / "a1.dll").exists() and g.durum()["kod"] == "kaldirilacak"
    eklenen = []
    monkeypatch.setattr(gpu, "dll_yollarini_ekle", lambda: eklenen.append(1))
    gpu_indir.acilis(ortam.kok)
    assert not ortam.kok.exists() and eklenen == []


def test_kaldir_beklenmeyen_klasoru_silmez(tmp_path):
    g = GpuIndirici(kok=tmp_path / "baska", bilgi=lambda: NV_VAR)
    (tmp_path / "baska").mkdir()
    (tmp_path / "baska" / "x.txt").write_text("x")
    assert g.kaldir()["ok"] is False and (tmp_path / "baska" / "x.txt").exists()


def test_acilista_dll_klasoru_eklenir(ortam, monkeypatch):
    bitir(ortam())
    eklenen = []
    monkeypatch.setattr(gpu, "dll_yollarini_ekle", lambda: eklenen.append(1))
    (ortam.kok / "hazirlik" / "x.tmp").mkdir(parents=True)
    gpu_indir.acilis(ortam.kok)
    assert eklenen == [1] and not (ortam.kok / "hazirlik" / "x.tmp").exists()


def test_acilista_kurulum_yoksa_hicbir_sey_olusturmaz(tmp_path, monkeypatch):
    eklenen = []
    monkeypatch.setattr(gpu, "dll_yollarini_ekle", lambda: eklenen.append(1))
    gpu_indir.acilis(tmp_path / "Lotus" / "gpu")
    assert eklenen == [] and not (tmp_path / "Lotus").exists()


def test_dll_yollarini_ekle_indirilen_klasoru_ekler(ortam, monkeypatch):
    bitir(ortam())
    eklenen = []
    monkeypatch.setattr(gpu.os, "add_dll_directory", lambda k: eklenen.append(k), raising=False)
    monkeypatch.setenv("PATH", "C:\\eski")
    gpu.dll_yollarini_ekle()
    bin_ = str(ortam.kok / "bin")
    assert bin_ in eklenen and gpu.os.environ["PATH"].startswith(bin_)


def test_indirilen_kurulum_eksik_ya_da_bozuksa_yok_sayilir(ortam):
    bitir(ortam())
    bin_ = ortam.kok / "bin"
    assert gpu.indirilen_kurulum(ortam.kok) is not None
    (bin_ / "b1.dll").write_bytes(b"kisa")
    assert gpu.indirilen_kurulum(ortam.kok) is None
    (bin_ / "b1.dll").unlink()
    assert gpu.indirilen_kurulum(ortam.kok) is None
    k = json.loads((bin_ / "kurulum.json").read_text(encoding="utf-8"))
    k["dosyalar"] = {"../a1.dll": 3000, **{a: b for a, b in k["dosyalar"].items() if a != "b1.dll"}}
    (bin_ / "kurulum.json").write_text(json.dumps(k), encoding="utf-8")
    assert gpu.indirilen_kurulum(ortam.kok) is None


# ---------------------------------------------------------------- gpu.py: exe'de indirilen DLL'lerle deneme

class Sayac:
    def __init__(self, sonuc=None):
        self.cagri = 0
        self.sonuc = sonuc or {"ok": True, "modeller": {}}

    def __call__(self, modeller):
        self.cagri += 1
        return self.sonuc


def test_exe_indirilmisse_ekran_kartini_dener(tmp_path):
    d = Sayac()
    secim = gpu.secim_yap(["small"], ayar="otomatik", onbellek=tmp_path / "g.json", paket=True, indirilen=True,
                          cihaz_sayisi=lambda: 1, dene_=d)
    assert d.cagri == 1 and secim["small"].cihaz == "cuda"


def test_exe_indirilmemisse_islemci_deneme_yok(tmp_path):
    d = Sayac()
    secim = gpu.secim_yap(["small"], ayar="otomatik", onbellek=tmp_path / "g.json", paket=True, indirilen=False,
                          cihaz_sayisi=lambda: 1, dene_=d)
    assert d.cagri == 0 and secim["small"].cihaz == "cpu" and "indirilmedi" in secim["small"].neden


def test_exe_indirilmis_ama_deneme_basarisizsa_islemci(tmp_path):
    d = Sayac({"ok": False, "neden": "ekran kartı denemesi hata verdi"})
    secim = gpu.secim_yap(["small"], ayar="otomatik", onbellek=tmp_path / "g.json", paket=True, indirilen=True,
                          cihaz_sayisi=lambda: 1, dene_=d)
    assert secim["small"].cihaz == "cpu" and "hata verdi" in secim["small"].neden


def test_exe_alt_surec_komutu_ayni_exe(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert gpu.alt_surec_komutu(["small", "tiny"], "") == [sys.executable, "--gpu-dene", "small,tiny", "-"]


def test_exe_alt_sureci_sonucu_dosyadan_okunur(ortam):
    import types

    def calistir(komut, **kw):
        gpu.sonuc_dosyasi().parent.mkdir(parents=True, exist_ok=True)
        gpu.sonuc_dosyasi().write_text('{"ok": true, "modeller": {}}', encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    sonuc = gpu.dene(["small"], calistir=calistir, kullanim=lambda: 0)
    assert sonuc["ok"] is True


def test_eski_sonuc_dosyasi_okunmaz(ortam):
    import types
    gpu.sonuc_dosyasi().parent.mkdir(parents=True, exist_ok=True)
    gpu.sonuc_dosyasi().write_text('{"ok": true, "modeller": {}}', encoding="utf-8")
    sonuc = gpu.dene(["small"], calistir=lambda k, **kw: types.SimpleNamespace(returncode=0, stdout="", stderr=""),
                     kullanim=lambda: 0)
    assert sonuc["ok"] is False


def test_alt_surec_ana_konsolsuz_exe(monkeypatch):
    gelen = []
    monkeypatch.setattr(gpu, "_alt_surec", lambda m, o: gelen.append((m, o, sys.stdout is not None)) or 0)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert gpu.alt_surec_ana(["small,tiny", "-"]) == 0
    assert gelen == [(["small", "tiny"], "-", True)]
    assert gpu.alt_surec_ana([]) == 2


def test_main_gpu_dene_configden_once_yakalanir():
    m = (KOK / "main.py").read_text(encoding="utf-8")
    yakala = m.index('if sys.argv[1:2] == ["--gpu-dene"]:')
    assert yakala < m.index("from lotus import anahtarlar, config")
    assert "_gpu.alt_surec_ana(sys.argv[2:])" in m[yakala:yakala + 600]
    assert "gpu_indir.acilis()" in m


def test_gpu_dizini_testlerde_gecici_klasorde(monkeypatch):
    monkeypatch.delenv("LOTUS_GPU_DIZINI", raising=False)
    yol = gpu.gpu_dizini()
    yerel = Path(__import__("os").environ.get("LOCALAPPDATA", Path.home())) / "Lotus"
    assert yerel not in yol.parents and yol.name == "gpu"
    monkeypatch.delenv("LOTUS_KULLANICI_DIZINI")
    monkeypatch.setenv("LOCALAPPDATA", "C:\\Yerel")
    assert gpu.gpu_dizini() == Path("C:\\Yerel") / "Lotus" / "gpu"


# ---------------------------------------------------------------- sözlü soru: indirme başlatmaz

@pytest.mark.parametrize("kurulum, parca", [
    (dict(nv=NV_YOK), "NVIDIA ekran kartı bulunamadı"),
    (dict(), "⚙ Ayarlar › Ekran kartı hızlandırması"),
    (dict(kaynak=True), "zaten kurulu"),
])
def test_sozlu_arac_durumu_soyler_indirmez(ortam, kurulum, parca):
    g = ortam(**kurulum)
    (arac,) = g.araclar()
    metin = arac()
    assert parca in metin
    assert g.sunucu.istekler == [] and not g.calisiyor_mu()
    assert "indir" not in {p for p in arac.__code__.co_names}


def test_arac_tum_beyinlerde_ve_deneme_modunda():
    from lotus import deneme_modu
    from tests.test_yedek import ARACLAR
    assert "ekran_karti_durumu" in {f.__name__ for f in ARACLAR}
    a = deneme_modu.Anlayici({"ekran_karti_durumu": lambda: "NVIDIA ekran kartı bulunamadı."})
    for soz in ["ekran kartı kullanıyor musun", "Lotus NVIDIA hızlandırması var mı", "GPU kullanıyor musun"]:
        assert a.anla(soz).ad == "ekran_karti", soz
    assert a.cevapla("ekran kartı kullanıyor musun") == "NVIDIA ekran kartı bulunamadı."
    doc = " ".join(gpu_indir.GpuIndirici(bilgi=lambda: NV_YOK).araclar()[0].__doc__.split())
    assert "İndirme BAŞLATMAZ" in doc and "Ayarlar" in doc


# ---------------------------------------------------------------- HUD, README, paket

def test_hud_ayar_bolumu(tmp_path):
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    for parca in ["EKRAN KARTI HIZLANDIRMASI (NVIDIA)", 'id="kGpuIndir"', 'id="kGpuIptal"', 'id="kGpuKaldir"',
                  "NVIDIA dosyaları NVIDIA lisansıyla PyPI'dan", "api().gpu_durumu()", "api().gpu_indir()",
                  "api().gpu_iptal()", "api().gpu_kaldir()", "$('kGpuDurum').textContent = d.mesaj"]:
        assert parca in html, parca
    js = html[html.index("async function gpuGuncelle"):html.index("$('kGpuKaldir').onclick")]
    assert "innerHTML" not in js


def test_hud_kurulumac_gpu_cagrisi_acik_sinifindan_sonra():
    """Gerçek hata: gpuGuncelle 'ayarlar açık mı' korumasına takılıyordu çünkü 'acik' sınıfından ÖNCE çağrılıyordu."""
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    govde = html[html.index("function kurulumAc("):html.index("function anahtarDurumu(")]
    assert govde.index("$('kurulum').classList.add('acik')") < govde.index("gpuGuncelle()")
    js = html[html.index("async function gpuGuncelle"):html.index("$('kGpuIndir').onclick")]
    assert "try {" in js and "Ekran kartı durumu okunamadı." in js


def _edge():
    import shutil
    for aday in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if aday and Path(aday).is_file():
            return aday
    return None


# Sahte pywebview API'si: bilinmeyen her yöntem boş bir söz döndürür; gpu_durumu senaryoya göre.
_SAHTE_API = """
<pre id="sinamaSonuc"></pre>
<script>
(() => {
  const SENARYO = %s;
  const temel = {
    ayar_bilgisi: async () => ({anahtar_var: true, gemini: {var: true, son4: 'abcd', kaynak: 'kasa'},
                                groq: {var: false}, sehir: '', guncelleme_kontrol: true}),
    gpu_durumu: async () => {
      if (SENARYO === 'patla') throw new Error('arka uç hatası');
      return {kod: 'indirilebilir', mesaj: 'GTX 1650 bulundu; indirilebilir.', yuzde: null, indir: true,
              iptal: false, kaldir: false, indirme: '1,3 GB', disk: '1,9 GB', gereken: '2,9 GB', kart: 'GTX 1650'};
    },
  };
  window.pywebview = {api: new Proxy(temel, {get: (t, ad) => ad in t ? t[ad] : (async () => ({}))})};
  setTimeout(() => document.getElementById('btnAyar').click(), 100);  // gerçek yol: ⚙ → kurulumAc('ayar', …)
  setTimeout(() => {
    const g = id => document.getElementById(id);
    document.getElementById('sinamaSonuc').textContent = JSON.stringify({
      acik: g('kurulum').classList.contains('acik'), durum: g('kGpuDurum').textContent,
      indir: g('kGpuIndir').style.display !== 'none', indirMetni: g('kGpuIndir').textContent,
      kutu: g('kGpuKutu').style.display !== 'none'});
  }, 1500);
})();
</script>
"""


def hud_ayarlarini_ac(tmp_path, senaryo, html=None):
    """index.html'i geçici klasöre kopyalar, sahte API ekler, başsız Edge'de açıp sonucu okur."""
    import subprocess
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    html = html if html is not None else (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    ui = tmp_path / "ui"
    ui.mkdir()
    for f in (KOK / "ui").iterdir():  # yan dosyalar (varsa) aynı göreli yolda dursun
        if f.is_file() and f.name != "index.html":
            (ui / f.name).write_bytes(f.read_bytes())
    i = html.rindex("</body>")
    (ui / "index.html").write_text(html[:i] + _SAHTE_API % json.dumps(senaryo) + html[i:], encoding="utf-8")
    profil = tmp_path / "edge-profil"
    r = subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-sync", "--allow-file-access-from-files",
                        f"--user-data-dir={profil}", "--virtual-time-budget=4000", "--dump-dom",
                        (ui / "index.html").as_uri()],
                       capture_output=True, timeout=90, encoding="utf-8", errors="replace")
    m = re.search(r'<pre id="sinamaSonuc">(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1), "Edge çıktısında sonuç yok: " + r.stdout[-500:] + r.stderr[-500:]
    import html as _h
    return json.loads(_h.unescape(m.group(1)))


@pytest.mark.parametrize("senaryo", ["normal", "patla"])
def test_hud_gercek_yoldan_ayarlar_gpu_durumu_yazilir(tmp_path, senaryo):
    s = hud_ayarlarini_ac(tmp_path, senaryo)
    assert s["acik"] and s["kutu"]
    assert s["durum"] != "Durum okunuyor…"
    if senaryo == "normal":
        assert s["durum"] == "GTX 1650 bulundu; indirilebilir."
        assert s["indir"] and s["indirMetni"] == "İndir (~1,3 GB)"
    else:
        assert s["durum"] == "Ekran kartı durumu okunamadı." and not s["indir"]


def test_api_gpu_servis_yokken_guvenli():
    from lotus import arayuz
    api = arayuz.Api()
    assert api.gpu_durumu()["kod"] == "hazir_degil"
    assert api.gpu_indir()["ok"] is False and api.gpu_kaldir()["ok"] is False


def test_readme_lisans_notu():
    readme = (KOK / "README.md").read_text(encoding="utf-8")
    assert "NVIDIA dosyaları NVIDIA lisansıyla PyPI'dan indirilir" in readme


def test_paket_nvidia_dll_icermez_kontrolu_derlemede():
    derle = (KOK / "paket" / "derle.ps1").read_text(encoding="utf-8")
    assert "nvidia_kontrolu.ps1" in derle
    spec = (KOK / "paket" / "lotus.spec").read_text(encoding="utf-8")
    assert '"nvidia"' in spec and "nvidia_mi" in spec


# ---------------------------------------------------------------- doğrulama dalları (kapsam çalışması)


def test_diskteki_tam_dosya_hash_dogruysa_yeniden_indirilmez(ortam):
    """Önceki denemede inip doğrulanmış (ama açılmamış) .whl: ağ isteği yapılmaz."""
    indirme = ortam.kok / "indirme"
    indirme.mkdir(parents=True)
    for t in ortam.paketler:
        (indirme / t.dosya).write_bytes(ortam.dosyalar[t.url])
    g = ortam()
    assert bitir(g)["kod"] == "yeniden_baslat" and g.sunucu.istekler == []


def test_diskteki_dosya_bozulmussa_silinir_ve_yeniden_indirilir(ortam):
    """Diskteki .whl değiştirilmiş (hash tutmuyor): kullanılmaz, silinip PyPI'dan baştan iner."""
    indirme = ortam.kok / "indirme"
    indirme.mkdir(parents=True)
    t = ortam.paketler[0]
    (indirme / t.dosya).write_bytes(b"degistirilmis" + ortam.dosyalar[t.url][13:])
    g = ortam()
    assert bitir(g)["kod"] == "yeniden_baslat"
    assert (t.url, 0) in g.sunucu.istekler
    assert (ortam.kok / "bin" / "a1.dll").read_bytes() == DLL_A["a1.dll"]


def test_beklenenden_buyuk_yarim_dosya_silinip_bastan_iner(ortam):
    indirme = ortam.kok / "indirme"
    indirme.mkdir(parents=True)
    t = ortam.paketler[0]
    (indirme / (t.dosya + ".part")).write_bytes(b"x" * (t.boyut + 10))
    g = ortam()
    assert bitir(g)["kod"] == "yeniden_baslat" and (t.url, 0) in g.sunucu.istekler


def test_paketteki_dosya_bildirilen_boyuttan_fazla_acilirsa_durur(ortam, monkeypatch):
    """Zip başlığındaki boyut yalan söylüyorsa (zip bombası): açma durur, tekerlek silinir, hiçbir şey kurulmaz."""
    import zipfile as zf
    gercek_open = zf.ZipFile.open

    def sisirilmis(self, bilgi, *a, **k):
        akis = gercek_open(self, bilgi, *a, **k)
        oku = akis.read
        akis.read = lambda n=-1: (oku(n) or b"") + b"FAZLA" if not getattr(akis, "_bitti", False) else b""
        return akis
    monkeypatch.setattr(zf.ZipFile, "open", sisirilmis)
    d = bitir(ortam())
    assert d["kod"] == "hata" and ("beklenmeyen veri" in d["mesaj"] or "boyut" in d["mesaj"])
    assert not (ortam.kok / "bin").exists() and not list(ortam.kok.rglob("*.whl"))


def test_eski_dll_kullanimdaysa_durust_mesaj(ortam, monkeypatch):
    (ortam.kok / "bin").mkdir(parents=True)
    (ortam.kok / "bin" / "eski.dll").write_bytes(b"x")
    gercek = gpu_indir.shutil.rmtree

    def rmtree(yol, *a, **k):
        if Path(yol).name == "bin" and not k.get("ignore_errors"):
            raise PermissionError("kullanımda")
        return gercek(yol, *a, **k)
    monkeypatch.setattr(gpu_indir.shutil, "rmtree", rmtree)
    d = bitir(ortam())
    assert d["kod"] == "hata" and "yeniden başlatıp" in d["mesaj"]
    assert (ortam.kok / "bin" / "eski.dll").exists()  # eski kurulum bozulmadı


def test_beklenmeyen_hata_lotusu_bozmaz_ve_islemcide_kalir(ortam, monkeypatch, caplog):
    g = ortam()
    monkeypatch.setattr(g, "_kur", lambda dosyalar: (_ for _ in ()).throw(RuntimeError("beklenmedik")))
    d = bitir(g)
    assert d["kod"] == "hata" and "işlemciyle çalışmaya devam" in d["mesaj"]
    assert not list((ortam.kok / "hazirlik").glob("*.tmp")) if (ortam.kok / "hazirlik").exists() else True
    assert "RuntimeError" in caplog.text and "beklenmedik" not in caplog.text  # log'a yalnız hata türü
