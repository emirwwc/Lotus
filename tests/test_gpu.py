"""Ekran kartı (Bölüm 2): alt süreçte zaman sınırlı deneme, takılma/hata -> işlemci, önbellek, ayarlar, exe.
Gerçek ekran kartı ya da gerçek Whisper modeli kullanılmaz; önbellek tmp klasörde."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lotus import config, gpu

KOK = Path(__file__).resolve().parent.parent
MODELLER = ["small", "tiny"]
GERCEK_KULLANIM = gpu.gpu_kullanimi  # fikstür sahtesiyle değiştirmeden önceki gerçek fonksiyon


def _basarili(*_a, **_k):
    return {"ok": True, "modeller": {m: {"ok": True, "cpu_ms": 2000, "gpu_ms": 500} for m in MODELLER}}


class Sayac:
    def __init__(self, sonuc=None):
        self.cagri = 0
        self.sonuc = sonuc or _basarili()

    def __call__(self, modeller):
        self.cagri += 1
        return self.sonuc


def _sec(tmp_path, ayar="otomatik", dene_=None, sayi=1, kutuphane=True, paket=False, modeller=MODELLER):
    return gpu.secim_yap(modeller, ayar=ayar, onbellek=tmp_path / "gpu_denemesi.json", paket=paket,
                         cihaz_sayisi=lambda: sayi, kutuphane=kutuphane, dene_=dene_ or Sayac())


@pytest.fixture(autouse=True)
def _sabit_ortam(monkeypatch):
    """Parmak izi gerçek sürücüye/kütüphanelere bakmasın; DLL klasörü eklenmesin."""
    monkeypatch.setattr(gpu, "surucu_surumu", lambda: "600.00")
    monkeypatch.setattr(gpu, "dll_yollarini_ekle", lambda: [])
    monkeypatch.setattr(gpu, "gpu_kullanimi", lambda: None)  # gerçek ekran kartı kullanımı okunmasın


# ---------------------------------------------------------------- ayarlar


def test_varsayilan_ayar_otomatik():
    assert config.WHISPER_DEVICE == "otomatik"


def test_cpu_ayari_hic_denemez(tmp_path):
    d = Sayac()
    secim = _sec(tmp_path, ayar="cpu", dene_=d)
    assert d.cagri == 0 and all(s.cihaz == "cpu" and s.hesap == "int8" for s in secim.values())
    assert not (tmp_path / "gpu_denemesi.json").exists()


def test_cuda_ayari_denemeden_ekran_karti(tmp_path):
    d = Sayac()
    secim = _sec(tmp_path, ayar="cuda", dene_=d)
    assert d.cagri == 0 and all(s.cihaz == "cuda" and s.hesap == gpu.CUDA_HESAP for s in secim.values())


def test_otomatik_basariliysa_iki_model_de_ekran_kartinda(tmp_path):
    secim = _sec(tmp_path)
    assert {m: s.cihaz for m, s in secim.items()} == {"small": "cuda", "tiny": "cuda"}
    assert gpu.CUDA_HESAP == "int8_float16"  # GTX 16xx'te float16 işlemciden bile yavaş (ölçüldü)


def test_sadece_bir_model_basariliysa_digeri_islemcide(tmp_path):
    sonuc = {"ok": False, "modeller": {"small": {"ok": False}, "tiny": {"ok": True}}}
    secim = _sec(tmp_path, dene_=Sayac(sonuc))
    assert secim["small"].cihaz == "cpu" and secim["tiny"].cihaz == "cuda"


# ---------------------------------------------------------------- ekran kartı / kütüphane yok: deneme yok


def test_ekran_karti_yoksa_deneme_yok(tmp_path):
    d = Sayac()
    bas = time.monotonic()
    secim = _sec(tmp_path, dene_=d, sayi=0)
    assert d.cagri == 0 and all(s.cihaz == "cpu" for s in secim.values())
    assert time.monotonic() - bas < 1  # gecikme yok
    assert not (tmp_path / "gpu_denemesi.json").exists()


def test_kutuphane_yoksa_deneme_yok_cihaz_bile_sorulmaz(tmp_path):
    d = Sayac()
    secim = gpu.secim_yap(MODELLER, ayar="otomatik", onbellek=tmp_path / "x.json", paket=False,
                          cihaz_sayisi=lambda: pytest.fail("kütüphane yokken ekran kartı sorulmamalı"),
                          kutuphane=False, dene_=d)
    assert d.cagri == 0 and all(s.cihaz == "cpu" for s in secim.values())


def test_exe_her_zaman_islemci(tmp_path):
    for ayar in ("otomatik", "cuda", "cpu"):
        d = Sayac()
        secim = _sec(tmp_path, ayar=ayar, dene_=d, paket=True)
        assert d.cagri == 0 and all(s.cihaz == "cpu" for s in secim.values()), ayar


# ---------------------------------------------------------------- önbellek


def test_sonuc_onbellege_yazilir_ikinci_acilista_denenmez(tmp_path):
    d = Sayac()
    _sec(tmp_path, dene_=d)
    _sec(tmp_path, dene_=d)
    assert d.cagri == 1
    kayit = json.loads((tmp_path / "gpu_denemesi.json").read_text(encoding="utf-8"))
    assert kayit["sonuc"]["ok"] is True and kayit["parmak_izi"]


def test_basarisiz_sonuc_da_onbelleklenir_her_acilista_30_sn_beklenmez(tmp_path):
    d = Sayac({"ok": False, "neden": "takıldı"})
    assert _sec(tmp_path, dene_=d)["small"].cihaz == "cpu"
    assert _sec(tmp_path, dene_=d)["small"].cihaz == "cpu"
    assert d.cagri == 1


def test_surucu_degisince_yeniden_denenir(tmp_path, monkeypatch):
    d = Sayac()
    _sec(tmp_path, dene_=d)
    monkeypatch.setattr(gpu, "surucu_surumu", lambda: "610.00")
    _sec(tmp_path, dene_=d)
    assert d.cagri == 2


def test_kutuphane_surumu_degisince_yeniden_denenir(tmp_path, monkeypatch):
    d = Sayac()
    _sec(tmp_path, dene_=d)
    gercek = gpu._surum
    monkeypatch.setattr(gpu, "_surum", lambda p: "9.99" if p == "nvidia-cudnn-cu12" else gercek(p))
    _sec(tmp_path, dene_=d)
    assert d.cagri == 2


def test_model_degisince_yeniden_denenir(tmp_path):
    d = Sayac()
    _sec(tmp_path, dene_=d)
    _sec(tmp_path, dene_=d, modeller=["medium", "tiny"])
    assert d.cagri == 2


def test_bozuk_onbellek_yeniden_dener(tmp_path):
    (tmp_path / "gpu_denemesi.json").write_text("{bozuk", encoding="utf-8")
    d = Sayac()
    assert _sec(tmp_path, dene_=d)["small"].cihaz == "cuda" and d.cagri == 1


def test_varsayilan_onbellek_veri_klasorunde(monkeypatch, tmp_path):
    """Yol verilmezse config.VERI altına yazılır (testte conftest geçici klasöre yönlendirdi)."""
    monkeypatch.setattr(config, "VERI", tmp_path / "veri")
    gpu.secim_yap(MODELLER, ayar="otomatik", paket=False, cihaz_sayisi=lambda: 1, kutuphane=True, dene_=Sayac())
    assert (tmp_path / "veri" / "gpu_denemesi.json").exists()


# ---------------------------------------------------------------- alt süreç: zaman aşımı ve hata


def test_takilan_alt_surec_sure_dolunca_oldurulur_islemciye_gecilir(tmp_path, monkeypatch):
    """Gerçek bir alt süreç sonsuza dek takılır; süre dolunca öldürülür, sonuç işlemci."""
    pid_dosyasi = tmp_path / "pid.txt"
    takilan = [sys.executable, "-c",
               f"import os, time; open(r'{pid_dosyasi}', 'w').write(str(os.getpid())); time.sleep(600)"]
    monkeypatch.setattr(gpu, "alt_surec_komutu", lambda m, o: takilan)
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    bas = time.monotonic()
    sonuc = gpu.dene(MODELLER, sure=2)
    assert time.monotonic() - bas < 15
    assert sonuc["ok"] is False and "takıldı" in sonuc["neden"]
    pid = int(pid_dosyasi.read_text())
    cikti = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                           timeout=30).stdout
    assert str(pid) not in cikti  # alt süreç öldürüldü, arkada kalmadı


def test_takilma_secimde_islemciye_duser(tmp_path, monkeypatch):
    def takilan(komut, **k):
        assert k["timeout"] == gpu.DENEME_SURESI
        raise subprocess.TimeoutExpired(komut, k["timeout"])
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    secim = _sec(tmp_path, dene_=lambda m: gpu.dene(m, calistir=takilan))
    assert all(s.cihaz == "cpu" and "takıldı" in s.neden for s in secim.values())


def test_alt_surec_hata_verirse_islemci(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    hatali = lambda komut, **k: subprocess.CompletedProcess(  # noqa: E731
        komut, 1, stdout="", stderr="Traceback...\nRuntimeError: cuDNN failed")
    sonuc = gpu.dene(MODELLER, calistir=hatali)
    assert sonuc["ok"] is False and "cuDNN failed" in sonuc["neden"]
    assert _sec(tmp_path, dene_=lambda m: sonuc)["small"].cihaz == "cpu"


def test_alt_surec_cokerse_gercek_surecle_islemci(monkeypatch):
    monkeypatch.setattr(gpu, "alt_surec_komutu", lambda m, o: [sys.executable, "-c", "raise SystemExit(3)"])
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    sonuc = gpu.dene(MODELLER, sure=20)
    assert sonuc["ok"] is False and "çıkış 3" in sonuc["neden"]


def test_alt_surec_baslatilamazsa_islemci(monkeypatch):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")

    def yok(komut, **k):
        raise FileNotFoundError("python yok")
    assert gpu.dene(MODELLER, calistir=yok)["ok"] is False


def test_bozuk_cikti_islemci(monkeypatch):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    sonuc = gpu.dene(MODELLER, calistir=lambda komut, **k: subprocess.CompletedProcess(komut, 0, stdout="{yarım"))
    assert sonuc["ok"] is False


def test_basarili_alt_surec_ciktisi_okunur(monkeypatch):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    cikti = "uyarı satırı\n" + json.dumps(_basarili())
    sonuc = gpu.dene(MODELLER, calistir=lambda komut, **k: subprocess.CompletedProcess(komut, 0, stdout=cikti))
    assert sonuc["ok"] is True and sonuc["modeller"]["small"]["gpu_ms"] == 500


def test_alt_surec_komutu_ayri_python_sureci():
    komut = gpu.alt_surec_komutu(MODELLER, "ornek.wav")
    assert komut[:3] == [sys.executable, "-m", "lotus.gpu"] and komut[3:] == ["--dene", "small,tiny", "ornek.wav"]


def test_alt_surec_config_ice_aktarmaz():
    """Alt süreç lotus.config'i içe aktarmamalı (anahtar taşıma vb. yan etki başlamasın)."""
    kaynak = (KOK / "lotus" / "gpu.py").read_text(encoding="utf-8")
    alt = kaynak[kaynak.index("def _alt_surec"):kaynak.index("def _vram_mb")]
    assert "config" not in alt


# ---------------------------------------------------------------- kulak entegrasyonu


def test_kulak_secimi_kullanir():
    kaynak = (KOK / "lotus" / "kulak.py").read_text(encoding="utf-8")
    assert "gpu.secim_yap(modeller)" in kaynak
    assert 'device="cpu"' not in kaynak  # uyandırma modeli de seçime uyar


# ---------------------------------------------------------------- exe: NVIDIA kütüphaneleri pakete girmez


def test_spec_nvidia_kutuphanelerini_disarida_birakir():
    spec = (KOK / "paket" / "lotus.spec").read_text(encoding="utf-8")
    assert '"nvidia",' in spec and "a.binaries = [b for b in a.binaries if not nvidia_mi(b[0], b[1])]" in spec
    ns = {"Path": Path}
    kod = spec[spec.index("NVIDIA_DLL_ONEKLERI"):spec.index("binaries = [")]
    exec(kod, ns)  # noqa: S102  (spec'teki süzgecin kendisi)
    nvidia_mi = ns["nvidia_mi"]
    assert nvidia_mi("ctranslate2/cudnn64_9.dll", r"C:\v\Lib\site-packages\ctranslate2\cudnn64_9.dll")
    assert nvidia_mi("cublas64_12.dll", r"C:\v\Lib\site-packages\nvidia\cublas\bin\cublas64_12.dll")
    assert nvidia_mi("x.dll", r"C:\v\Lib\site-packages\nvidia\cudnn\bin\x.dll")
    assert not nvidia_mi("ctranslate2/ctranslate2.dll", r"C:\v\Lib\site-packages\ctranslate2\ctranslate2.dll")
    assert not nvidia_mi("ctranslate2/libiomp5md.dll", r"C:\v\Lib\site-packages\ctranslate2\libiomp5md.dll")


def test_requirements_gpu_ayri_ana_listede_yok():
    gpu_liste = (KOK / "requirements-gpu.txt").read_text(encoding="utf-8")
    assert "nvidia-cudnn-cu12==9.10.2.21" in gpu_liste and "nvidia-cublas-cu12" in gpu_liste
    assert "nvidia-cu" not in (KOK / "requirements.txt").read_text(encoding="utf-8")


def test_derle_nvidia_kontrolunu_cagirir():
    derle = (KOK / "paket" / "derle.ps1").read_text(encoding="utf-8-sig")
    assert '"nvidia_kontrolu.ps1") -Klasor dist\\Lotus' in derle
    assert derle.index("nvidia_kontrolu.ps1") < derle.index("Compress-Archive")  # zip'ten önce durur


NVIDIA_BETIK = KOK / "paket" / "nvidia_kontrolu.ps1"


def _nvidia_kontrol(klasor):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", str(NVIDIA_BETIK), "-Klasor", str(klasor)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)


@pytest.fixture
def sahte_paket(notr_klasor):
    kok = notr_klasor / "Lotus"
    (kok / "_internal" / "ctranslate2").mkdir(parents=True)
    (kok / "Lotus.exe").write_bytes(b"MZ")
    (kok / "_internal" / "ctranslate2" / "ctranslate2.dll").write_bytes(b"MZ")
    (kok / "_internal" / "ctranslate2" / "libiomp5md.dll").write_bytes(b"MZ")
    return kok


@pytest.mark.skipif(shutil.which("powershell") is None, reason="Windows PowerShell yok")
def test_nvidia_kontrolu_temiz_paket_gecer(sahte_paket):
    r = _nvidia_kontrol(sahte_paket)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.skipif(shutil.which("powershell") is None, reason="Windows PowerShell yok")
@pytest.mark.parametrize("goreli", [
    r"_internal\ctranslate2\cudnn64_9.dll",
    r"_internal\cublas64_12.dll",
    r"_internal\cublasLt64_12.dll",
    r"_internal\nvidia\cudnn\bin\cudnn_ops64_9.dll",
])
def test_nvidia_kontrolu_dll_bulursa_durdurur(sahte_paket, goreli):
    hedef = sahte_paket / goreli
    hedef.parent.mkdir(parents=True, exist_ok=True)
    hedef.write_bytes(b"MZ")
    r = _nvidia_kontrol(sahte_paket)
    assert r.returncode != 0 and "NVIDIA" in (r.stdout + r.stderr)


# ---------------------------------------------------------------- belgeler


def test_readme_gpu_bolumu_ve_ayar():
    readme = (KOK / "README.md").read_text(encoding="utf-8")
    assert "### NVIDIA ekran kartı" in readme and "requirements-gpu.txt" in readme
    assert "| `WHISPER_DEVICE` | `otomatik` |" in readme
    assert "WHISPER_DEVICE=otomatik" in (KOK / ".env.example").read_text(encoding="utf-8")


# ---------------------------------------------------------------- ısınma ve hız denetimi


def test_isinma_olcumden_once_her_iki_cihazda():
    kaynak = (KOK / "lotus" / "gpu.py").read_text(encoding="utf-8")
    alt = kaynak[kaynak.index("def _alt_surec"):kaynak.index("def karar")]
    assert gpu.GPU_TUR[0] >= 1 and gpu.CPU_TUR[0] >= 1  # ısınma çalıştırması var
    assert "olc(cpu_model, CPU_TUR)" in alt and "olc(gpu_model, GPU_TUR)" in alt
    i_isinma, i_olcum = alt.index("for _ in range(isinma)"), alt.index("for _ in range(olcum)")
    assert i_isinma < i_olcum and alt.index("perf_counter", i_isinma) > i_olcum  # ısınma süreye girmez


def test_alt_surec_isinma_cagrilarini_olcmez(monkeypatch, capsys):
    """Sahte Whisper: ilk çağrılar çok yavaş (ısınma). Ölçülen süreye ısınma girmemeli."""
    import types
    cagrilar = {"cpu": 0, "cuda": 0}

    class SahteModel:
        def __init__(self, ad, device, **k):
            self.cihaz = device

        def transcribe(self, ses, **k):
            cagrilar[self.cihaz] += 1
            time.sleep(0.3 if cagrilar[self.cihaz] == 1 else 0.0)  # ilk çalıştırma: ısınma
            return iter([types.SimpleNamespace(text="merhaba ben lotus")]), None
    fw = types.ModuleType("faster_whisper")
    fw.WhisperModel = SahteModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    monkeypatch.setattr(gpu, "_vram_mb", lambda: None)
    gpu._alt_surec(["small"], "-")
    sonuc = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    m = sonuc["modeller"]["small"]
    assert m["gpu_ms"] < 100 and m["cpu_ms"] < 100 and m["ok"] is True
    assert cagrilar == {"cpu": sum(gpu.CPU_TUR), "cuda": sum(gpu.GPU_TUR)}


@pytest.mark.parametrize("cpu_ms, gpu_ms, ok", [
    (1912, 3956, False),   # gerçekte görülen: ısınmasız ölçüm, ekran kartı 2 kat yavaş
    (2242, 572, True),
    (364, 179, True),
    (1000, 1200, True),    # biraz yavaş: sınırın içinde
    (1000, 1300, False),
])
def test_karar_hizi_da_denetler(cpu_ms, gpu_ms, ok):
    k = gpu.karar("Merhaba Emir, ben Lotus.", "Merhaba Emir, ben Lotus.", cpu_ms, gpu_ms)
    assert k["ok"] is ok and k["yavas"] is (not ok)
    if not ok:
        assert "yavaş" in k["neden"]


def test_karar_yanlis_metin_hizli_olsa_da_reddedilir():
    k = gpu.karar("Merhaba Emir, ben Lotus.", "!!!!", 2000, 500)
    assert k["ok"] is False and k["yavas"] is False and "farklı" in k["neden"]


def test_yavas_sonucu_yarin_yeniden_denenir(tmp_path):
    yavas = {"ok": False, "modeller": {
        "small": gpu.karar("ben lotus", "ben lotus", 1912, 3956), "tiny": gpu.karar("ben lotus", "ben lotus", 364, 179)}}
    d = Sayac(yavas)
    simdi = 1_000_000.0
    secim = gpu.secim_yap(
        MODELLER, ayar="otomatik", onbellek=tmp_path / "g.json", paket=False, cihaz_sayisi=lambda: 1,
        kutuphane=True, dene_=d, simdi=simdi)
    assert secim["small"].cihaz == "cpu" and "yavaş" in secim["small"].neden and secim["tiny"].cihaz == "cuda"
    kwargs = dict(ayar="otomatik", onbellek=tmp_path / "g.json", paket=False, cihaz_sayisi=lambda: 1,
                  kutuphane=True, dene_=d)
    gpu.secim_yap(MODELLER, simdi=simdi + 3600, **kwargs)
    assert d.cagri == 1  # aynı gün tekrar denenmez
    gpu.secim_yap(MODELLER, simdi=simdi + gpu.YAVAS_YENIDEN_DENE + 1, **kwargs)
    assert d.cagri == 2  # ertesi gün yeniden


def test_yanlis_metin_kalici_onbellek(tmp_path):
    kotu = {"ok": False, "modeller": {m: gpu.karar("ben lotus", "xx", 2000, 500) for m in MODELLER}}
    d = Sayac(kotu)
    kwargs = dict(ayar="otomatik", onbellek=tmp_path / "g.json", paket=False, cihaz_sayisi=lambda: 1,
                  kutuphane=True, dene_=d)
    gpu.secim_yap(MODELLER, simdi=0, **kwargs)
    gpu.secim_yap(MODELLER, simdi=10 * 24 * 3600, **kwargs)
    assert d.cagri == 1


def test_deneme_yontemi_degisince_eski_onbellek_gecersiz(tmp_path, monkeypatch):
    d = Sayac()
    _sec(tmp_path, dene_=d)
    monkeypatch.setattr(gpu, "DENEME_SURUMU", gpu.DENEME_SURUMU + 1)
    _sec(tmp_path, dene_=d)
    assert d.cagri == 2


# ---------------------------------------------------------------- zaman aşımı / hata: yüke göre yeniden deneme


def _takilan(komut, **k):
    raise subprocess.TimeoutExpired(komut, k["timeout"])


@pytest.mark.parametrize("kullanim, yogun", [(77, True), (51, True), (50, False), (10, False), (None, False)])
def test_zaman_asiminda_kullanim_kaydedilir(monkeypatch, kullanim, yogun):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    sonuc = gpu.dene(MODELLER, calistir=_takilan, kullanim=lambda: kullanim)
    assert sonuc["ok"] is False and sonuc["kullanim"] == kullanim and sonuc["yogun"] is yogun


def test_kullanim_deneme_baslamadan_olculur(monkeypatch):
    """Kendi denememizin yükü karışmasın: kullanım alt süreç başlamadan okunur."""
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    sira = []
    gpu.dene(MODELLER, calistir=lambda komut, **k: sira.append("alt_surec") or _takilan(komut, **k),
             kullanim=lambda: sira.append("kullanim") or 90)
    assert sira == ["kullanim", "alt_surec"]


def _sec_zaman(tmp_path, d, simdi):
    return gpu.secim_yap(MODELLER, ayar="otomatik", onbellek=tmp_path / "g.json", paket=False,
                         cihaz_sayisi=lambda: 1, kutuphane=True, dene_=d, simdi=simdi)


def _zaman_asimi(kullanim):
    return lambda m: gpu.dene(m, calistir=_takilan, kullanim=lambda: kullanim)


@pytest.mark.parametrize("kullanim, bekleme", [(80, gpu.YOGUN_YENIDEN_DENE), (20, gpu.BOS_YENIDEN_DENE),
                                               (None, gpu.BOS_YENIDEN_DENE)])
def test_zaman_asimi_yogunken_ertesi_gun_bostayken_7_gun(tmp_path, monkeypatch, kullanim, bekleme):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    sayac = []
    d = lambda m: sayac.append(1) or _zaman_asimi(kullanim)(m)  # noqa: E731
    t0 = 1_000_000.0
    secim = _sec_zaman(tmp_path, d, t0)
    assert all(s.cihaz == "cpu" for s in secim.values())
    _sec_zaman(tmp_path, d, t0 + bekleme - 60)
    assert len(sayac) == 1  # süre dolmadan yeniden denenmez (her açılışta 30 sn beklenmez)
    _sec_zaman(tmp_path, d, t0 + bekleme + 1)
    assert len(sayac) == 2


def test_yogun_esigi_ve_sureler():
    assert gpu.YOGUN_ESIGI == 50
    assert gpu.YOGUN_YENIDEN_DENE == 24 * 3600 and gpu.BOS_YENIDEN_DENE == 7 * 24 * 3600


def test_hata_da_kalici_degil(monkeypatch):
    monkeypatch.setattr(gpu, "ornek_ses_yolu", lambda: "")
    hatali = lambda komut, **k: subprocess.CompletedProcess(komut, 1, stdout="", stderr="cuDNN failed")  # noqa
    for kullanim, beklenen in ((90, gpu.YOGUN_YENIDEN_DENE), (5, gpu.BOS_YENIDEN_DENE)):
        sonuc = gpu.dene(MODELLER, calistir=hatali, kullanim=lambda k=kullanim: k)
        assert gpu.yeniden_deneme_suresi(sonuc) == beklenen
    yok = lambda komut, **k: (_ for _ in ()).throw(FileNotFoundError())  # noqa: E731
    assert gpu.yeniden_deneme_suresi(gpu.dene(MODELLER, calistir=yok, kullanim=lambda: 0)) == gpu.BOS_YENIDEN_DENE


def test_kalici_ret_sadece_yanlis_metin():
    yanlis = {"ok": False, "modeller": {m: gpu.karar("ben lotus", "xx", 2000, 500) for m in MODELLER}}
    assert gpu.yeniden_deneme_suresi(yanlis) is None
    assert gpu.yeniden_deneme_suresi(_basarili()) is None  # başarılı: yeniden deneme gerekmez
    yavas = {"ok": False, "modeller": {"small": gpu.karar("ben lotus", "ben lotus", 1000, 3000), "tiny": {"ok": True}}}
    assert gpu.yeniden_deneme_suresi(yavas) == gpu.YAVAS_YENIDEN_DENE


def test_gpu_kullanimi_okunamazsa_none(monkeypatch):
    import builtins
    gercek = builtins.__import__

    def bozuk(ad, *a, **k):
        if ad == "pynvml":
            raise ImportError("yok")
        return gercek(ad, *a, **k)
    monkeypatch.setattr(builtins, "__import__", bozuk)
    assert GERCEK_KULLANIM() is None  # ekran kartı/sürücü yok: çökmez, "bilinmiyor" (boşta sayılır)
