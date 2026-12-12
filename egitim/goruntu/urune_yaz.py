"""İkinci eğitimin Türkiye sınavı sonucunu ve Seymen hesaplarını data/tuy_agi.json'a yazar.

    python egitim/goruntu/degerlendir.py --model egitim/goruntu/cikti/zayif/tuy_unet.onnx
    python egitim/goruntu/urune_yaz.py
"""
import json

from degerlendir import debi
from egit import CIKTI
from veri import HAM, KOK, yukle
from tuyolcer.ag import bolutle_ag

KLASOR = CIKTI / "zayif"


def main() -> None:
    rapor = json.loads((KLASOR / "degerlendirme.json").read_text(encoding="utf-8"))
    egitim = json.loads((KLASOR / "egitim.json").read_text(encoding="utf-8"))
    seymen = json.loads((KOK / "data" / "tuyolcer.json").read_text(encoding="utf-8"))["plumes"]
    tuyler = {}
    for t in yukle(HAM):
        # Maskesi sağlayıcıdan hazır gelen rasterde bölütleme yapılmaz; ağın söyleyeceği bir şey yoktur.
        if t.kayit["id"] in seymen and not t.raster.hazir_maskeli:
            q = debi(t.raster, bolutle_ag(t.raster, KLASOR / "tuy_unet.onnx"), t.kayit["ruzgar_ms"])
            tuyler[t.kayit["id"]] = {"q_kg_h": round(q), "date": t.kayit["tarih"]}

    def satir(ad: str) -> dict:
        s = rapor["gercek_ham"][ad]
        return {a: s["model_a"][a] for a in ("mdape", "mdape_ci95", "within30", "n")} | {"no_mask": s["maske_cikmayan"]}

    (KOK / "data" / "tuy_agi.json").write_text(json.dumps({
        "accepted": rapor["karar"]["ag_kazandi"],
        "training": {"real_weak_labels": egitim["n_zayif_etiket"], "plumes": egitim["n_tuy"], "backgrounds": egitim["n_zemin"]},
        "turkey_test": {"threshold": satir("esik"), "network": satir("ag"), "n_sites": rapor["gercek_ham"]["n_saha"]},
        "plumes": tuyler, "source": "Data by Carbon Mapper®"}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
