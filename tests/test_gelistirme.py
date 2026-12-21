"""Geliştirme araçları: kapsam raporu (pytest-cov) yalnız geliştirmede; exe'ye girmez, CI'ı kırmaz."""
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent


def test_pytest_cov_yalniz_gelistirme_bagimliliginda():
    assert "pytest-cov" in (KOK / "requirements-dev.txt").read_text(encoding="utf-8")
    uygulama = (KOK / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pytest" not in uygulama and "coverage" not in uygulama


def test_exe_kapsam_ve_test_paketlerini_icermez():
    spec = (KOK / "paket" / "lotus.spec").read_text(encoding="utf-8")
    for ad in ('"pytest"', '"pytest_cov"', '"coverage"'):
        assert ad in spec[spec.index("excludes=["):spec.index("],", spec.index("excludes=["))]


def test_ci_kapsam_raporu_bilgi_amacli_esik_yok():
    ci = (KOK / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    komut = next(s for s in ci.splitlines() if "pytest" in s and "run:" in s)
    assert "--cov=lotus" in komut and "--cov-branch" in komut
    assert "fail-under" not in komut and "fail_under" not in ci
    ayar = "".join(p.read_text(encoding="utf-8") for p in (KOK / "pytest.ini", KOK / ".coveragerc") if p.exists())
    assert "fail_under" not in ayar and "--cov" not in ayar  # yerel testler kapsam olmadan da çalışır


def test_kapsam_dosyalari_git_disinda():
    gitignore = (KOK / ".gitignore").read_text(encoding="utf-8")
    assert ".coverage" in gitignore and "htmlcov/" in gitignore
