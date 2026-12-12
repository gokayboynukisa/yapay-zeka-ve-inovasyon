#!/usr/bin/env python3
"""Canlı ajan denemesi: her sahada N koşu, süreleri CSV'ye yazar.

Kullanım (sunucuda):
  export DEMO_KEY=...            # .env'deki değer; dosyaya yazmayın
  python3 scripts/ajan_deneme.py --base http://127.0.0.1:8000 --sites seymen karabuk --n 5

Süreç içinde, doğruluk ölçmek için scripts/ajan_olc.py kullanılır; bu betik çalışan sunucuyu HTTP üzerinden dener.

Sözleşme: docs/SOZLESME.md (POST /api/agent/runs, SSE /events, POST /verify).
Yalnızca standart kütüphane kullanır.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
import time
import urllib.request
from datetime import datetime

# Sistem kartındaki örnek istemle aynı biçim. Ayrıntılı kanıtı olan sahalar: seymen, karabuk.
PROMPTS = {
    "seymen": "2027 bütçesi 25 milyon TL, Seymen için iş emri hazırla.",
    "karabuk": "Karabük için iş emri hazırla.",
}

DIL_MODELI = ("canli", "yerel")  # kayit ve kural modlarında dil modeli çalışmaz


def post(base: str, path: str, body: dict, headers: dict, timeout: float) -> dict:
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def sse(base: str, path: str, timeout: float):
    req = urllib.request.Request(base + path, headers={"Accept": "text/event-stream"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = []
        for raw in r:
            line = raw.decode("utf-8").rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
            elif line == "" and data:
                yield json.loads("\n".join(data))
                data = []


def one_run(base: str, site: str, key: str, timeout: float) -> dict:
    row = {"zaman": datetime.now().isoformat(timespec="seconds"), "saha": site, "mod": "", "ilk_arac_s": "",
           "is_emri_s": "", "toplam_s": "", "arac_sayisi": 0, "araclar": "", "ret": 0, "tip": "", "dogrulama": "",
           "sorun": ""}
    araclar = []
    t0 = time.monotonic()
    try:
        created = post(base, "/api/agent/runs", {"prompt": PROMPTS.get(site, PROMPTS["seymen"]), "site_id": site},
                       {"X-Demo-Key": key} if key else {}, timeout)
        run_id, row["mod"] = created["run_id"], created["mode"]
        wo = None
        for ev in sse(base, f"/api/agent/runs/{run_id}/events", timeout):
            el = round(time.monotonic() - t0, 1)
            typ = ev.get("type")
            if typ == "tool_call":
                row["arac_sayisi"] += 1
                row["ilk_arac_s"] = row["ilk_arac_s"] or el
                araclar.append(ev["data"].get("name", "?"))
            elif typ == "validator" and not ev["data"].get("ok", True):
                row["ret"] += 1
            elif typ == "work_order":
                wo = ev["data"].get("work_order", ev["data"])
                row["is_emri_s"], row["tip"] = el, wo.get("tip", "")
            elif typ == "fallback":
                row["sorun"] += f"fallback:{ev['data'].get('reason', '')} "
            elif typ == "error":
                row["sorun"] += f"hata:{ev['data'].get('message', ev['data'])} "
            if typ in ("done", "error"):
                break
        row["araclar"] = ">".join(araclar)
        row["toplam_s"] = round(time.monotonic() - t0, 1)
        if wo:
            v = post(base, f"/api/agent/runs/{run_id}/verify", wo, {}, timeout)
            row["dogrulama"] = "ok" if v.get("ok") else f"red({len(v.get('issues', []))})"
        else:
            row["sorun"] += "is_emri_yok "
        if row["mod"] not in DIL_MODELI:
            row["sorun"] += f"dil_modeli_calismadi:{row['mod']} "
    except Exception as e:  # deneme sürer, hata satıra yazılır
        row["toplam_s"] = round(time.monotonic() - t0, 1)
        row["sorun"] += f"istisna:{type(e).__name__}:{e}"
    row["sorun"] = row["sorun"].strip()
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--sites", nargs="+", default=["seymen", "karabuk"])
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--bekle", type=float, default=6, help="koşular arası saniye (dakikada 12 koşu sınırı var)")
    ap.add_argument("--out", default=f"ajan_deneme_{datetime.now():%Y%m%d_%H%M}.csv")
    a = ap.parse_args(argv)
    key = os.getenv("DEMO_KEY", "")
    if not key:
        print("UYARI: DEMO_KEY yok; sunucu canlı yerine kayit/kural moduna düşebilir.", file=sys.stderr)
    rows = []
    for site in a.sites:
        for i in range(a.n):
            r = one_run(a.base, site, key, a.timeout)
            rows.append(r)
            print(f"{site} #{i + 1}: mod={r['mod']} iş_emri={r['is_emri_s']}s toplam={r['toplam_s']}s "
                  f"doğrulama={r['dogrulama']} {r['sorun']}", flush=True)
            time.sleep(a.bekle)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nCSV: {a.out}\n\nÖZET")
    for site in a.sites:
        rs = [r for r in rows if r["saha"] == site]
        ok = [r for r in rs if r["mod"] in DIL_MODELI and r["dogrulama"] == "ok" and not r["sorun"]]
        ts = [r["toplam_s"] for r in rs if isinstance(r["toplam_s"], float)]
        ret = sum(r["ret"] for r in rs)
        line = f"{site}: {len(ok)}/{len(rs)} temiz dil modeli koşusu, doğrulayıcı reddi {ret}"
        if ts:
            line += f", toplam süre min {min(ts)} / medyan {statistics.median(ts)} / maks {max(ts)} s"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
