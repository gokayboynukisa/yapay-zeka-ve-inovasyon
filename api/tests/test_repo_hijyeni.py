"""Depo herkese açık: adres, anahtar ve imzalı bağlantı sızmamalı, iki sözleşme dosyası ayrışmamalı."""
import inspect
import json
import os
import re
import subprocess
from pathlib import Path
from statistics import median

import pytest
from pydantic import BaseModel

from app import contracts
from app.card import tr
from app.contracts import OptimizeRequest
from app.evidence import get_site
from app.optimize import optimize, toplamasiz_ha

KOK = Path(__file__).resolve().parents[2]
ATLANAN_KLASORLER = {".git", ".venv", "node_modules", "dist", "__pycache__", ".pytest_cache"}

OKTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
IPV4 = re.compile(rf"(?<![\d.]){OKTET}(?:\.{OKTET}){{3}}(?![\d.]*\d)")
# Son ikisi bir makinenin adresi değil, Docker'ın iç ağlarına ayrılmış genel aralıklardır (api/Dockerfile).
IZINLI_ADRESLER = {"127.0.0.1", "0.0.0.0", "172.16.0.0", "192.168.0.0"}
SIRLAR = {
    "Anthropic anahtarı": re.compile(r"sk-ant-[\w-]{8,}"),
    "imzalı bağlantı": re.compile(r"Expires=\d"),
    "özel anahtar": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"),
}


def sizintilar(metin: str) -> list[str]:
    bulunan = [f"IP adresi {ip}" for ip in IPV4.findall(metin) if ip not in IZINLI_ADRESLER]
    return bulunan + [ad for ad, kalip in SIRLAR.items() if kalip.search(metin)]


def metin_dosyalari() -> list[Path]:
    """Git'e girebilecek metin dosyaları: yok sayılan klasörler, .env ve ikili dosyalar dışarıda."""
    dosyalar = []
    for klasor, altlar, adlar in os.walk(KOK):
        altlar[:] = [a for a in altlar if a not in ATLANAN_KLASORLER]
        if Path(klasor) == KOK / "data":
            altlar[:] = [a for a in altlar if a != "raw"]
        for ad in adlar:
            yol = Path(klasor) / ad
            gizli_env = ad.startswith(".env") and ad != ".env.example"
            if not gizli_env and b"\0" not in yol.read_bytes()[:8192]:
                dosyalar.append(yol)
    return dosyalar


def test_depoda_adres_anahtar_ve_imzali_baglanti_yok():
    sorunlar = {
        str(yol.relative_to(KOK)): bulunan
        for yol in metin_dosyalari()
        if (bulunan := sizintilar(yol.read_text(encoding="utf-8", errors="replace")))
    }
    assert not sorunlar


# Örnekler parça parça yazılır; yoksa tarama bu dosyayı da yakalar.
@pytest.mark.parametrize("ornek", [
    "ssh root@" + ".".join(["203", "0", "113", "7"]),
    "adres: " + ".".join(["10", "20", "30", "40"]) + ".",
    "ANTHROPIC_API_KEY=sk-" + "ant-api03-abcdefgh",
    "https://ornek.org/a.png?Expires" + "=1799999999&Signature=x",
])
def test_tarama_sizintiyi_yakalar(ornek):
    assert sizintilar(ornek)


@pytest.mark.parametrize("ornek", [
    "http://127.0.0.1:8000", "--host 0.0.0.0", "sürüm 9.15.6755", "1.234.567,8 TL", "ANTHROPIC_API_KEY=",
])
def test_tarama_zararsiz_metni_gecer(ornek):
    assert not sizintilar(ornek)


def test_env_ve_ssh_anahtari_gite_eklenmemis():
    if not (KOK / ".git").exists():
        pytest.skip("git deposu değil")
    cikti = subprocess.run(
        ["git", "ls-files", "--", ".env", "*/.env", "*.pem"], cwd=KOK, capture_output=True, text=True, check=True
    )
    assert cikti.stdout == ""


def ts_alanlari() -> dict[str, set[str]]:
    kaynak = (KOK / "web/src/contracts.ts").read_text(encoding="utf-8")
    govdeler = re.findall(r"export interface (\w+)\s*\{([^}]*)\}", kaynak)
    return {ad: set(re.findall(r"(?:^|[;\n])\s*(\w+)\??\s*:", govde)) for ad, govde in govdeler}


def py_alanlari() -> dict[str, set[str]]:
    return {
        ad: set(sinif.model_fields)
        for ad, sinif in inspect.getmembers(contracts, inspect.isclass)
        if issubclass(sinif, BaseModel) and sinif is not BaseModel
    }


def test_python_ve_typescript_sozlesmeleri_ayni():
    py, ts = py_alanlari(), ts_alanlari()
    # İstek gövdelerinin TypeScript karşılığı yazılmadı; yalnızca dönen tipler karşılaştırılır.
    donen = {ad: alanlar for ad, alanlar in py.items() if not ad.endswith("Request")}
    assert donen == ts


def test_readme_rakamlari_kartla_ayni():
    kart = json.loads((KOK / "data/rakam_karti.json").read_text(encoding="utf-8"))
    seymen, karabuk, beklenen = (kart[k] for k in ("seymen", "karabuk", "beklenen"))
    yakalanan = beklenen["M01_yakalanan_t_saat"]
    uydu = median(seymen["uydu_kg_saat"]) / 1000
    model = seymen["climate_trace_t_yil"] / 8760
    pay = get_site("seymen").reconciliation["captured_share"]
    plan = optimize(OptimizeRequest(budget_tl=25e6)).totals
    alan = toplamasiz_ha("seymen")
    olmasi_gereken = [
        tr(seymen["brut_uretim_mwh"]["2025"], 0) + " MWh",
        f"{tr(yakalanan['deger'], 2)} t/saat ({tr(yakalanan['alt'], 2)}–{tr(yakalanan['ust'], 2)})",
        f"{tr(uydu, 2)} t/saat",
        f"{tr(model, 2)} t/saat",
        f"{tr(uydu / model, 1)} kat",
        f"%{tr(100 * pay.value, 0)}",
        f"%{tr(100 * pay.low, 0)}–{tr(100 * pay.high, 0)}",
        tr(beklenen["A01n_mwh"], 0) + " MWh",
        tr(beklenen["A02n_mtl"], 1) + " milyon TL",
        tr(beklenen["A03_net_mtl"], 1) + " milyon TL",
        f"{tr(beklenen['A04_tco2e']['alt'], 0)}–{tr(beklenen['A04_tco2e']['ust'], 0)} t CO₂e",
        f"{tr(karabuk['climate_trace_t_yil'], 0)} t/yıl",
        f"{tr(karabuk['ysepa_at1_t_yil'], 0)} t/yıl",
        f"{tr(karabuk['ipcc_tier1_t_yil']['alt'], 0)}–{tr(karabuk['ipcc_tier1_t_yil']['ust'], 0)} t/yıl",
        f"{tr(seymen['S01_isletmedeki_guc_mw']['deger'], 3)} MW",
        f"%{tr(100 * beklenen['S05_kf_2025'], 1)}",
        f"metanın {tr(plan['captured_t_h'].value, 2)} t/saat",
        f"yaklaşık {tr(plan['co2e_t'].value / 1000, 0)} bin t CO₂e",
        f"{tr(alan.mid, 1)} hektar", f"{tr(alan.low, 0)}–{tr(alan.high, 0)} hektar",
        f"CO₂'nin {kart['sabitler']['K_GWP100']['deger']} katı",
    ]
    readme = (KOK / "README.md").read_text(encoding="utf-8")
    assert [r for r in olmasi_gereken if r not in readme] == []


YASAK_IFADELER = ["dijital ikiz", "52 MW kurulu", "27 MW boşta", "7,4 t/saat", "COP31'de kabul edildi"]


def test_belgelerde_yasak_ifade_yok():
    sorunlar = [
        (yol.name, ifade)
        for yol in [KOK / "README.md", *(KOK / "docs").glob("*.md")]
        for ifade in YASAK_IFADELER
        if ifade.lower() in yol.read_text(encoding="utf-8").lower()
    ]
    assert not sorunlar


def test_belgelerdeki_dosya_baglantilari_gecerli():
    kirik = [
        f"{belge.name}: {hedef}"
        for belge in [KOK / "README.md", *(KOK / "docs").glob("*.md")]
        for hedef in re.findall(r"\]\((?!https?://|#)([^)#\s]+)", belge.read_text(encoding="utf-8"))
        if not (belge.parent / hedef).exists()
    ]
    assert not kirik
