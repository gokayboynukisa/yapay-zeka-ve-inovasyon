"""sinav.py: istek kümesi ve özet tablosu.

    cd api && python -m pytest -q ../egitim/dil/test_sinav.py
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sinav  # noqa: E402

ISTEKLER = sinav.insan_oku(sinav.DIL / "veri/sinav_istekleri.csv")


def kos(motor, istek, **ek):
    return asyncio.run(sinav.kos(motor, 1, {"saha": "Seymen", "is": "yakalama", "istek": istek} | ek, 20))


def test_istek_kumesi():
    turler = [s["is"] for s in ISTEKLER]
    assert [turler.count(t) for t in ("yakalama", "olcum", "kapsam_disi")] == [20, 10, 10]
    assert len({s["istek"] for s in ISTEKLER}) == 40


def test_sinav_istekleri_egitim_verisinde_yok():
    egitim = {" ".join(json.loads(satir)["messages"][1]["content"].split("İSTEK: ")[-1].lower().split())
              for dosya in ("egitim", "dogrulama")
              for satir in (sinav.DIL / f"veri/{dosya}.jsonl").read_text(encoding="utf-8").splitlines()}
    assert not [s["istek"] for s in ISTEKLER if " ".join(s["istek"].lower().split()) in egitim]


def test_kural_motoru():
    s = kos("kural", "Seymen için 25 milyon TL bütçeyle iş emri yaz")
    assert s.dogru and s.ilk_denemede and s.tip == "yakalama" and not s.hata
    assert kos("kural", "Karabük için iş emri yaz", saha="Karabük", **{"is": "olcum"}).dogru
    assert kos("kural", "Bana makarna tarifi ver", **{"is": "kapsam_disi"}).dogru


def test_basarisiz_motorun_yerine_kural_plani_gecmez(monkeypatch):
    async def bozuk(kosu):
        raise sinav.KosuHatasi("sunucu kapalı")
    monkeypatch.setitem(sinav.MOTORLAR, "yerel", bozuk)
    s = kos("yerel", "Seymen için iş emri yaz")
    assert not s.dogru and not s.ilk_denemede and s.hata == "sunucu kapalı"
    assert not kos("yerel", "Bana makarna tarifi ver", **{"is": "kapsam_disi"}).dogru  # çöken motor isteği geri çevirmiş sayılmaz


def test_ozet_paydasi_konu_ici_isteklerin_tamamidir():
    s = [sinav.Sonuc("yerel", i, "seymen", "yakalama", "x", tip="yakalama", ilk_denemede=True, sure_s=12) for i in range(9)]
    s += [sinav.Sonuc("yerel", 10, "seymen", "yakalama", "x", hata="süre sınırı"), sinav.Sonuc("yerel", 11, "seymen", "kapsam_disi", "x")]
    ozet = sinav.ozetle(s)
    assert "| yerel | 9/10 (%90) | 9/10 (%90) | 1/1 (%100) | 12.0 / 12.0 |" in ozet and "süre sınırı" in ozet
