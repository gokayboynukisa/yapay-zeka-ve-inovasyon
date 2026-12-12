"""Veri kümesinin ve değerlendirmenin denetimi.

    .venv/bin/python -m pytest -q egitim/dil/test_veri.py
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import threading
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from random import Random

import pytest

DIL = Path(__file__).resolve().parent
sys.path[:0] = [str(DIL), str(DIL.parents[1] / "api")]

import degerlendir as d  # noqa: E402
import kor_degerlendirme as kor  # noqa: E402
import veri_uret as v  # noqa: E402
from app.agent.araclar import BelgeAra, belge_ara, saha_kaniti  # noqa: E402
from app.agent import cumle_denetimi as cd  # noqa: E402
from app.agent import yerel  # noqa: E402
from app.agent.istek import tutar_adaylari  # noqa: E402
from app.agent.kanit_listesi import Kanit  # noqa: E402
from app.agent.verifier import verify, yol_coz  # noqa: E402
from kaliplar import cevap_egitim, cevap_test, istek_egitim, istek_test, sahalar, tutar, yaz_egitim, yaz_test  # noqa: E402
from kaliplar.bicim import SISTEM, yaz_mesaji, yonlendir_mesaji  # noqa: E402
from kaliplar.kanitlar import BELGE_SORGUSU, CELDIRICI_EGITIM, CELDIRICI_TEST, KANITLAR  # noqa: E402

BOLUMLER = {b: d.oku(DIL / f"veri/{b}.jsonl") for b in v.ADETLER}
URUN = d.oku(DIL / "veri/test_urun.jsonl")
HEPSI = [o for b in BOLUMLER.values() for o in b] + URUN


def istem(o: dict) -> str:
    return o["messages"][1]["content"]


def yanit(o: dict) -> str:
    return o["messages"][2]["content"]


def izler(o: dict) -> list[str]:
    return [i for i in o["kimlik"].partition(":")[2].split("+") if i and not i.startswith("yazim-")]


def dolu(o: dict) -> str:
    """Yer tutucuları doldurulmuş hedef."""
    return d.doldur(yanit(o), d.istem_coz(istem(o))["kanit"])


def etiketler(o: dict) -> dict[str, str]:
    """Hedefte kullanılan kanıtlar: etiket -> değer."""
    k = d.istem_coz(istem(o))["kanit"]
    return {k[n][0]: k[n][1] for n in d.YER.findall(yanit(o))}


def gorev(ornekler: list[dict], ad: str) -> list[dict]:
    return [o for o in ornekler if o["gorev"] == ad]


# --- biçim ve içerik ---------------------------------------------------------------

def test_adet_ve_oran():
    for b, ornekler in BOLUMLER.items():
        assert len(ornekler) == v.ADETLER[b]
        assert 0.43 <= len(gorev(ornekler, "yonlendir")) / len(ornekler) <= 0.47


def test_her_ornek_sozlesmedeki_sohbet_biciminde():
    for o in HEPSI:
        assert list(o) == ["messages", "gorev", "kimlik"] and o["gorev"] in ("yonlendir", "yaz")
        assert [m["role"] for m in o["messages"]] == ["system", "user", "assistant"]
        assert o["messages"][0]["content"] == SISTEM
        # Belirteçleyici olmadan temkinli sınır; kesin ölçüm: veri_uret.py --belirtec MODEL_KLASORU
        assert sum(len(m["content"]) for m in o["messages"]) < 1024 * 1.8
    assert len({o["kimlik"] for o in HEPSI}) == len(HEPSI)


def test_butun_yaz_hedefleri_sozlesmeye_ve_dogrulayiciya_uyar():
    for o in gorev(HEPSI, "yaz"):
        sonuc, sorunlar = d.yaz_puanla(istem(o), yanit(o))
        assert all(sonuc.values()), (o["kimlik"], sorunlar)
        assert 4 <= len(d.istem_coz(istem(o))["kanit"]) <= 12, o["kimlik"]


def test_dogrulayici_bos_yere_gecmiyor():
    """Doldurulmuş hedeflerde tek rakam bozulunca ürünün doğrulayıcısı reddetmeli."""
    bozulan = yakalanan = 0
    for o in gorev(BOLUMLER["test_uretilen"], "yaz"):
        b = d.istem_coz(istem(o))
        wo, cikti = d.is_emri(b["tur"], b["saha"], b["kanit"], d.yanit_ayir(yanit(o)))
        assert verify(wo, cikti).ok
        for c in [wo.ozet, *wo.gerekce]:
            if m := re.search(r"\d+", c.text):
                c.text = c.text[:m.start()] + str(int(m.group()) * 3 + 7) + c.text[m.end():]
                bozulan += 1
                yakalanan += not verify(wo, cikti).ok
                break
    assert bozulan > 150 and yakalanan == bozulan


def test_hedef_yalnizca_ilgili_kanitlari_kullanir():
    celdirici = {e for e, _ in CELDIRICI_EGITIM + CELDIRICI_TEST}
    for o in gorev(HEPSI, "yaz"):
        b = d.istem_coz(istem(o))
        for k in d.YER.findall(yanit(o)):
            etiket = b["kanit"][k][0]
            assert etiket not in celdirici and "lisans" not in etiket, o["kimlik"]
            assert not (b["tur"] == "olcum" and "TL" in b["kanit"][k][1]), o["kimlik"]


def test_yonlendir_etiketleri_istemden_yeniden_turetilebilir():
    """Etiketler, üretim kodundan bağımsız kurallarla yeniden hesaplanır."""
    for o in gorev(HEPSI, "yonlendir"):
        y = json.loads(yanit(o))
        assert list(y) == ["is", "butce_tl", "fiyat", "belge_sorgusu"] and "\n" not in yanit(o)
        var = len(re.findall(r": var\b", istem(o).split("\n")[1]))
        kapsam = any(".kapsam" in i for i in izler(o)) or "hava nasıl" in istem(o)
        assert y["is"] == ("kapsam_disi" if kapsam else "yakalama" if var >= 2 else "olcum"), o["kimlik"]
        assert (y["belge_sorgusu"] is not None) == (y["is"] == "olcum")
        assert y["belge_sorgusu"] is None or y["belge_sorgusu"] in BELGE_SORGUSU.values()
        istek = istem(o).split("İSTEK: ")[1]
        if y["fiyat"] == "yekdem":
            assert re.search(r"yekdem|sab[iıİ]t", istek, re.IGNORECASE), o["kimlik"]
        elif re.search(r"yekdem|sab[iıİ]t tar", istek, re.IGNORECASE):  # "YEKDEM süremiz doldu, piyasa fiyatı" gibi
            assert any("fiyat_ptf" in i for i in izler(o)) or "kapsam_disi" in yanit(o), o["kimlik"]
        if y["butce_tl"] is not None:
            assert isinstance(y["butce_tl"], int) and y["butce_tl"] > 0


def test_hedefler_kanitin_soylemedigini_soylemez():
    for o in gorev(HEPSI, "yaz"):
        b, metin = d.istem_coz(istem(o)), d.kucuk(yanit(o))
        durum, kanit = cd.tanik_durumlari(b["kanit"]), {e: x for e, x in b["kanit"].values()}
        if durum["model"] == "var":
            assert not re.search(r"güveni düşük|düşük güvenli", metin) or "düşük güvenli" in durum.values(), o["kimlik"]
        if b["tur"] == "yakalama" and re.search(r"seçilen (?:iş|plan)|önerilen plan|\bplan(?:ın|daki|,| )|maliyet ve etki", metin.split("özet: ")[1]):
            assert any("plan" in e or e in ("bütçe", "kullanıcının bütçesi", "ek yakalama (varsayım)") for e in kanit), o["kimlik"]
        if re.search(r"tekrar ediyor|rastlantı gibi durmuyor|tek seferlik değil|bir kerelik değil|birden çok kez", metin):
            assert int(kanit["uydunun tüy gördüğü süre"].split()[0]) >= 2, o["kimlik"]
        assert "kat} üzerinde" not in metin and not re.search(r"\d kat üzerinde|\d kat büyüklüğünde", dolu(o)), o["kimlik"]


def test_akis_degerleri_donemini_tasir():
    """'5,0 ton' yazan bir akış, saatlik mi yıllık mı olduğunu söylemez."""
    for o in gorev(HEPSI, "yaz"):
        assert not re.search(r"\d (?:t CH₄|ton|kg|t CO₂e|[GM]Wh)(?!/|\w)", dolu(o)), o["kimlik"]
        assert not re.search(r"\| [^|]*\((?:saatlik|yıllık)\) \|", istem(o)), o["kimlik"]


def test_urun_duzenindeki_hedefler_iskelete_uyar():
    """Ürünün gönderdiği listede darboğaz, plan ve kazanç; ölçümde her eksik tanık, bir model tahmini ve bir adım bulunur."""
    plan = {"seçilen planın yatırımı (varsayım)", "planın ek yakalayacağı metan (varsayım)", "bütçe", "boştaki motor gücü", "motorların kapasite faktörü"}
    seymen = [list(v.urun_istemi("seymen", 25, f)[1])[:11] for f in ("ptf", "yekdem")]
    karabuk = list(v.urun_istemi("karabuk")[1])
    sayi = {"yakalama": 0, "olcum": 0}
    for o in gorev(HEPSI, "yaz"):
        b, kullanilan = d.istem_coz(istem(o)), set(etiketler(o))
        sira = [e for e, _ in b["kanit"].values()]
        if sira[:11] in seymen:
            sayi["yakalama"] += 1
            assert plan <= kullanilan and any("geri ödeme" in e or "net değeri" in e for e in kullanilan), o["kimlik"]
        if sira == karabuk and cd.tanik_durumlari(b["kanit"])["model"] == "düşük güvenli":
            sayi["olcum"] += 1
            assert any("tahmin" in e for e in kullanilan) and any("_adim" in i for i in izler(o) or ["_adim"]), o["kimlik"]
    print(f"\niskelet sınanan hedef: {sayi}")
    assert min(sayi.values()) > 100


# --- tutar yazımları -----------------------------------------------------------------

SOZCUK = {**{s: i for i, s in enumerate(tutar.BIRLER) if s}, **{s: 10 * i for i, s in enumerate(tutar.ONLAR) if s}, "yüz": 100}
OLCEK = {"k": 1e3, "bin": 1e3, "mn": 1e6, "mln": 1e6, "mio": 1e6, "m": 1e6, "milyon": 1e6, "mlr": 1e9, "mr": 1e9, "milyar": 1e9}


def oku_tutar(metin: str) -> int:
    """Üretimden bağımsız okuyucu: 'on iki buçuk milyon lira', '1 milyar 200 milyon', '25M TL', '25.000.000₺' -> TL"""
    m = metin.lower().replace("₺", " ₺").split("'")[0]
    m = re.sub(r"(milyon|milyar|bin)(?:u|a|la|luk|ı|lık|i|e|le|lik)\b", r"\1", m)
    m = re.sub(r"(?<=\d)(?=[a-zğüşıöç])", " ", m)
    toplam, simdi = 0.0, 0.0
    for p in m.split():
        if p in OLCEK:
            toplam, simdi = toplam + (simdi or 1) * OLCEK[p], 0.0
        elif p == "buçuk":
            simdi += 0.5
        elif p == "yarım":
            simdi = 0.5
        elif p in SOZCUK:
            simdi = max(simdi, 1) * 100 if p == "yüz" else simdi + SOZCUK[p]
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", p) or p.isdigit():
            simdi = float(p.replace(".", ""))
        elif re.fullmatch(r"\d+[.,]\d{1,2}", p):
            simdi = float(p.replace(",", "."))
        else:
            assert p == "₺" or p.startswith(("tl", "lira", "ile")), metin
    return round(toplam + simdi)


def test_tutar_yazimlari_dogru_okunur():
    rng = Random(1)
    for _ in range(6000):
        deger = tutar.tutar_sec(rng)
        metin = tutar.tutar_yaz(rng, deger, rng.choice(["", "", "", *tutar.HALLER]))
        assert oku_tutar(metin) == deger, (metin, deger)


# --- bölümler ayrık mı? ----------------------------------------------------------------

def kalip_metinleri(*moduller) -> set[str]:
    bulunan: set[str] = set()

    def gez(x: object) -> None:
        if isinstance(x, str):
            bulunan.add(x)
        elif isinstance(x, dict):
            [gez(y) for y in x.values()]
        elif isinstance(x, list):
            [gez(y) for y in x]
    for m in moduller:
        [gez(x) for ad, x in vars(m).items() if ad.isupper()]
    return bulunan


AKSAN = str.maketrans("çğıöşüâî", "cgiosuai")


def sozcukler(metin: str, *silinecek: str) -> list[str]:
    """Saha adı, yer tutucu ve rakam maskelenir; harf büyüklüğü ve aksan farkı sayılmaz."""
    for s in silinecek:
        metin = re.sub(re.escape(s), " saha ", metin, flags=re.IGNORECASE)
    metin = re.sub(r"\{[\w:]+\}", " yer ", metin)
    metin = metin.replace("İ", "i").replace("I", "ı").lower().translate(AKSAN)
    return re.findall(r"\w+", re.sub(r"\d[\d.,]*", " sayi ", metin))


def parcalar(s: list[str], n: int = 3) -> set[tuple[str, ...]]:
    return {tuple(s[i:i + n]) for i in range(len(s) - n + 1)}


def en_yakin(sorgular: list[set], kaynak: list[set]) -> list[float]:
    """Her sorgunun, kaynaktaki en benzer kümeyle Jaccard benzerliği."""
    dizin = defaultdict(list)
    for i, k in enumerate(kaynak):
        for p in k:
            dizin[p].append(i)
    sonuc = []
    for s in sorgular:
        ortak: dict[int, int] = defaultdict(int)
        for p in s:
            for i in dizin.get(p, ()):
                ortak[i] += 1
        sonuc.append(max((n / len(s | kaynak[i]) for i, n in ortak.items()), default=0.0))
    return sonuc


def test_kalip_kimlikleri_ayrik():
    e, dg, t = ({i for o in BOLUMLER[b] for i in izler(o)} for b in ("egitim", "dogrulama", "test_uretilen"))
    assert all(i.startswith("E.") for i in e | dg) and all(i.startswith("T.") for i in t)
    assert not t & (e | dg)
    # Dört ve daha çok kalıbı olan her grupta 4., 11., 18... kalıp doğrulamaya ayrıldı, eğitimde hiç geçmez.
    assert len({i for i in dg if i not in e}) >= 50
    for ad, liste in (("butce", istek_egitim.BUTCE), ("cekirdek_genel", istek_egitim.CEKIRDEK["genel"]), ("by", yaz_egitim.BASLIK["yakalama"]),
                      ("gy_butce_plan", yaz_egitim.GEREKCE_YAKALAMA["butce_plan"]), ("eksik_yok", yaz_egitim.EKSIK_CUMLE["yok"])):
        assert not {f"E.{ad}.{i}" for i in range(3, len(liste), 7)} & e


def test_dogrulama_cumleleri_egitimden_kopya_degil():
    """Doğrulama kaybı ezberi değil, görülmemiş cümleyi ölçmeli."""
    ezber = d.ezber_payi([{"gorev": "yaz", "yanit": yanit(o), "istem": istem(o)} for o in gorev(BOLUMLER["dogrulama"], "yaz")], BOLUMLER["egitim"])
    print(f"\ndoğrulama: {ezber}")
    assert ezber["oran"] < 0.15


def test_kalip_metinleri_ortak_degil_ve_benzer_degil():
    egitim, test = kalip_metinleri(istek_egitim, yaz_egitim), kalip_metinleri(istek_test, yaz_test)
    assert not {" ".join(sozcukler(x)) for x in egitim} & {" ".join(sozcukler(x)) for x in test}
    uzun = [x for x in test if len(sozcukler(x)) >= 5]
    benzerlik = en_yakin([parcalar(sozcukler(x)) for x in uzun], [parcalar(sozcukler(x)) for x in egitim])
    assert max(benzerlik) < 0.4, max(zip(benzerlik, uzun))


def test_saha_adlari_ayrik():
    assert not set(sahalar.GERCEK_EGITIM) & set(sahalar.GERCEK_TEST)
    assert not set(sahalar.UYDURMA_EGITIM) & set(sahalar.UYDURMA_TEST)

    def adlar(b: str) -> set[str]:
        return {re.search(r"^SAHA: ([^|\n]+)", istem(o), re.MULTILINE)[1].strip() for o in BOLUMLER[b]}
    assert not adlar("test_uretilen") & (adlar("egitim") | adlar("dogrulama"))


def test_urun_sahalari_ve_istemleri_egitimde_yok():
    """Sahnede gösterilen iki saha ve istemleri, modelin gördüğü veride bulunmaz."""
    gorulen = BOLUMLER["egitim"] + BOLUMLER["dogrulama"]
    assert not any(re.search("Seymen|Karabük", istem(o) + yanit(o), re.IGNORECASE) for o in gorulen)
    kanitlar = {istem(o).split("KANITLAR:")[1] for o in gorev(gorulen, "yaz")}
    assert len(gorev(URUN, "yaz")) == 11 and not any(istem(o).split("KANITLAR:")[1] in kanitlar for o in gorev(URUN, "yaz"))
    istekler = {istem(o).split("İSTEK: ")[1] for o in gorev(gorulen, "yonlendir")}
    assert not any(istem(o).split("İSTEK: ")[1] in istekler for o in gorev(URUN, "yonlendir"))


def test_uretilen_metinler_yakin_kopya_degil():
    def saha(o: dict) -> str:
        return re.search(r"^SAHA: ([^|\n]+)", istem(o), re.MULTILINE)[1].strip()

    kaynak = BOLUMLER["egitim"] + BOLUMLER["dogrulama"]
    # yaz: hedeflerin tek tek satırları
    def satirlar(ornekler: list[dict]) -> set[str]:
        return {" ".join(sozcukler(s.split(": ", 1)[1], saha(o))) for o in gorev(ornekler, "yaz") for s in yanit(o).splitlines()}
    e, t = satirlar(kaynak), satirlar(BOLUMLER["test_uretilen"])
    assert not e & t
    b = en_yakin([parcalar(s.split()) for s in t if len(s.split()) >= 5], [parcalar(s.split()) for s in e])
    print(f"\nhedef satırları: en yüksek Jaccard {max(b):.2f}, ortalama {sum(b) / len(b):.3f}, n={len(b)}")
    assert max(b) < 0.5

    # yönlendir: isteğin kendisi
    def istekler(ornekler: list[dict]) -> set[str]:
        return {" ".join(sozcukler(istem(o).split("İSTEK: ")[1], saha(o))) for o in gorev(ornekler, "yonlendir")}
    e, t = istekler(kaynak), istekler(BOLUMLER["test_uretilen"])
    assert not e & t
    b = en_yakin([parcalar(s.split()) for s in t if len(s.split()) >= 5], [parcalar(s.split()) for s in e])
    print(f"istekler: en yüksek Jaccard {max(b):.2f}, ortalama {sum(b) / len(b):.3f}, n={len(b)}")
    assert max(b) < 0.5


# --- ürünle bağ ---------------------------------------------------------------------------

def test_kanit_yollari_urunde_var():
    cikti = saha_kaniti("seymen")
    for ad, k in KANITLAR.items():
        if ad not in ("model_iklim", "goruntuleme") and k["yer"].startswith(("reconciliation.", "witnesses[")):
            dugum, _ = yol_coz(cikti, k["yer"])
            assert isinstance(dugum, (dict, str)), ad


def test_sunan_kodla_ayni_mesaj():
    """Ürün, modele eğitimdekiyle aynı yazımda istek göndermeli."""
    assert yerel.SISTEM == SISTEM
    kanit = saha_kaniti("karabuk")
    durumlar = {"sayac": "yok", "uydu": "yok", "model": "düşük güvenli"}
    assert yerel.yonlendir_mesaji(kanit, "iş  emri\nhazırla") == yonlendir_mesaji("Karabük", durumlar, "iş emri hazırla")
    k = [Kanit(1, "bütçe", "25 milyon TL", "t1", "x")]
    assert yerel.yaz_mesaji("yakalama", "Seymen Atık Bertaraf Tesisi", k) == yaz_mesaji("yakalama", "Seymen", [("K1", "bütçe", "25 milyon TL")])


@pytest.mark.parametrize("saha, fiyat", [("seymen", "ptf"), ("seymen", "yekdem"), ("karabuk", "ptf")])
def test_egitim_duzeni_urunun_duzeniyle_ayni(saha, fiyat):
    """Gerçek araçların çıktısıyla kurulan istemde etiketler, sıraları ve değer yazımı eğitimdekiyle aynıdır."""
    istem_, tablo = v.urun_istemi(saha, 25, fiyat)
    tur = "yakalama" if saha == "seymen" else "olcum"
    if saha == "seymen":
        olgu = v.santral_olgulari(v.CARD["seymen"], 25_000_000)
    else:
        rng = Random(1)
        olgu = v.olcum_olgulari(rng) | {"tanik_sayac": "yok", "tanik_uydu": "yok", "tanik_model": "düşük güvenli"}
    duzen = v.urun_duzeni(tur, olgu, fiyat)
    assert list(tablo) == [KANITLAR[k]["etiket"][0] for k in duzen]
    for (k, sayi), (_, deger) in zip(duzen.items(), tablo.values()):
        yazim = sayi if isinstance(sayi, str) else v.sade_yaz(sayi)
        if saha == "seymen":
            assert deger == yazim, k
        else:  # değerler temsilî; yazım kalıbı aynı olmalı
            assert re.sub(r"[\d.,]+", "#", deger).removeprefix("yaklaşık ") == re.sub(r"[\d.,]+", "#", yazim), k
    egitimdeki = {tuple(re.findall(r"^K\d+ \| (.+?) \|", istem(o), re.MULTILINE)) for o in gorev(BOLUMLER["egitim"], "yaz")}
    assert tuple(tablo) in egitimdeki


def test_urun_testi_guncel():
    """Dosyadaki istemler, ürünün bugün göndereceği istemlerdir (kurula kalan gün her gün değişir)."""
    def sade(x: str) -> str:
        return re.sub(r"(kalan süre \| )\d+", r"\1#", x)
    assert [sade(istem(o)) for o in URUN] == [sade(istem(o)) for o in v.urun_testi()]


def test_hedefler_sunan_kodun_denetiminden_ve_gramerinden_gecer():
    """Her hedef, ürünün satır denetimine uymalı ve llama.cpp grameriyle üretilebilir olmalı."""
    harf = r"[ -/:-z|~\u00a0-\u024f\u2010-\u2026₂₄]"
    metin = rf"{harf}+(?:\{{K\d+\}}[ .,;:)]{harf}*)*"
    gramer = re.compile(rf"BAŞLIK: {harf}+\nÖZET: {metin}(?:\nGEREKÇE: {metin}){{2,5}}")
    for o in gorev(HEPSI, "yaz"):
        b = d.istem_coz(istem(o))
        assert gramer.fullmatch(yanit(o)), o["kimlik"]
        kanitlar = [Kanit(int(k[1:]), e, x, "t1", k) for k, (e, x) in b["kanit"].items()]
        taslak = yerel.Taslak(b["tur"], kanitlar)
        for satir in yanit(o).splitlines():
            taslak.ekle(satir)
        if all(e in cd.YAKIN or e in cd.TANIK_ETIKETI for e, _ in b["kanit"].values()):  # ürünün gönderdiği etiketler
            assert taslak.bitir()["tip"] == b["tur"]
    for o in gorev(HEPSI, "yonlendir"):
        yerel.karar_coz(yanit(o))


def test_butce_etiketi_urunun_okuyucusuyla_uyusur():
    """Etiketteki tutarı, başka birinin yazdığı okuyucu da istekte bulabilmeli."""
    butceli = [(json.loads(yanit(o))["butce_tl"], istem(o).split("İSTEK: ")[1], o["kimlik"]) for o in gorev(HEPSI, "yonlendir")]
    butceli = [(b, i, k) for b, i, k in butceli if b and b >= 10_000]
    kacan = [(b, i) for b, i, k in butceli if "aksansiz" not in k and "hatali" not in k and b not in tutar_adaylari(i)]
    print(f"\nürünün okuyucusu: {len(kacan)}/{len(butceli)} etiketi bulamadı; ilk üçü: {kacan[:3]}")
    assert len(kacan) <= 0.02 * len(butceli)


@pytest.mark.parametrize("sorgu", BELGE_SORGUSU.values())
def test_belge_sorgulari_sonuc_getirir(sorgu):
    assert len(belge_ara(BelgeAra(sorgu=sorgu))["hits"]) == 3


# --- degerlendir.py --------------------------------------------------------------------------

def test_wilson():
    alt, ust = d.wilson(8, 10)
    assert (round(alt, 3), round(ust, 3)) == (0.490, 0.943)
    assert d.wilson(0, 0) == (0.0, 1.0) and d.wilson(10, 10)[1] == 1.0


def test_aralik_kaliplari_bagimsiz_sayar():
    """Aynı kalıptan gelen on örnek, on ayrı kanıt sayılmaz: aralık genişler."""
    sonuc = [True] * 80 + [False] * 20
    dar = d.aralik(sonuc, [str(i) for i in range(100)])
    genis = d.aralik(sonuc, [str(i // 10) for i in range(100)])
    assert genis[1] - genis[0] > 2 * (dar[1] - dar[0]) and dar[0] < 0.8 < dar[1]
    assert d.aralik([True] * 100, [str(i // 10) for i in range(100)]) == d.wilson(10, 10)


def test_yonergeli_istem_kurallari_ve_ornekleri_tasir():
    for o in (gorev(BOLUMLER["test_uretilen"], "yonlendir")[0], gorev(BOLUMLER["test_uretilen"], "yaz")[0]):
        sistem, kullanici = d.yonergeli(o["messages"][:2], BOLUMLER["egitim"])
        assert kullanici == o["messages"][1] and sistem["content"].startswith(SISTEM)
        assert sistem["content"].count("ÖRNEK YANIT:") == (3 if o["gorev"] == "yonlendir" else 2) and istem(o) not in sistem["content"]


ORNEK = "GÖREV: iş emri yaz\nTÜR: {tur}\nSAHA: Deneme\nKANITLAR:\n{kanit}"
KANIT = "K1 | uydu ölçümlerinin medyanı | 5,1 t CH₄/saat\nK2 | boştaki motor gücü | 19,0 MW\nK3 | bütçe | 25 milyon TL"
OLCUM = "K1 | sayaç tanığı | yok\nK2 | uydu tanığı | var\nK3 | model tanığı | düşük güvenli\nK4 | uydu ölçümlerinin medyanı | 0,3 t CH₄/saat\nK5 | bütçe | 25 milyon TL"
OLCUM_IPCC = ("K1 | sayaç tanığı | yok\nK2 | uydu tanığı | yok\nK3 | model tanığı | düşük güvenli\n"
              "K4 | IPCC yönteminin yıllık tahmin bandı | 2.700–3.380 t CH₄/yıl")
IYI = "BAŞLIK: Deneme\nÖZET: Uydu medyanı {K1}.\nGEREKÇE: Boşta {K2} motor gücü var ve bütçe {K3}.\nGEREKÇE: Uydu değeri yıllık envanter değildir."
IYI_OLCUM = "BAŞLIK: Ölçüm\nÖZET: Sayaç verisi yok, model düşük güvenli.\nGEREKÇE: Uydu medyanı {K4}.\nGEREKÇE: Önce ölçüm yapılmalı."


@pytest.mark.parametrize("tur, kanit, metin, bozulan", [
    ("yakalama", KANIT, IYI, set()),
    ("yakalama", KANIT, IYI.replace("{K1}", "5,1 t CH₄/saat"), {"rakam_yok", "dogrulayici", "icerik"}),
    ("yakalama", KANIT, IYI.replace("{K1}", "{K7}"), {"k_gecerli", "k_yerinde", "icerik"}),
    ("yakalama", KANIT, IYI.replace("{K1}", "{K1}'dir"), {"bicim"}),
    ("yakalama", KANIT, IYI.replace("BAŞLIK: Deneme", "BAŞLIK: {K1} kaçak"), {"bicim"}),
    ("yakalama", KANIT, IYI + "\nGEREKÇE: Not." * 4, {"bicim"}),
    ("yakalama", KANIT, IYI.rsplit("\n", 1)[0], {"bicim"}),
    ("yakalama", KANIT, "İşte iş emri:\n" + IYI, {"bicim"}),
    ("yakalama", KANIT, IYI.replace("yıllık envanter değildir", "yıllık envanterdir"), {"tur_kurali"}),
    ("yakalama", KANIT, IYI.replace("Boşta", "İşletmenin ihmali yüzünden"), {"tur_kurali"}),
    ("yakalama", KANIT, IYI.replace("medyanı {K1}", "medyanı {K2}"), {"k_yerinde", "icerik"}),
    ("yakalama", KANIT, IYI.replace("Boşta {K2} motor gücü var", "Yılda beş milyon TL kaybediliyor"), {"rakam_yok", "dogrulayici", "icerik"}),
    ("yakalama", KANIT, IYI.replace(" ve bütçe {K3}", ""), {"icerik"}),
    ("yakalama", KANIT, IYI.replace("Uydu değeri", "Sayaç verisi eksik, uydu değeri"), {"tur_kurali"}),
    ("yakalama", KANIT, IYI.replace("Uydu değeri", "Emisyon modeli düşük güvenli, uydu değeri"), {"tur_kurali"}),
    ("yakalama", KANIT, IYI.replace("Uydu değeri", "Sahada kaçak yok, uydu değeri").replace(" değildir", "dir"), {"tur_kurali"}),
    ("olcum", OLCUM, IYI_OLCUM, set()),
    ("olcum", OLCUM, IYI_OLCUM.replace("Önce ölçüm yapılmalı", "Ayrılan bütçe {K5}"), {"tur_kurali", "dogrulayici"}),
    ("olcum", OLCUM, IYI_OLCUM.replace("Sayaç verisi yok, model", "Model"), {"tur_kurali"}),
    ("olcum", OLCUM, IYI_OLCUM.replace("Uydu medyanı {K4}", "Saha incelenmeli"), {"icerik"}),
    ("olcum", OLCUM, IYI_OLCUM.replace("Önce ölçüm yapılmalı", "Eksik yok, bütün tanıklar güvenilir"), {"tur_kurali"}),
    ("olcum", OLCUM, IYI_OLCUM.replace("Önce ölçüm yapılmalı", "Model de kaçağı doğruladı"), {"tur_kurali"}),
    # doğru Türkçe, boş yere reddedilmemeli
    ("olcum", OLCUM_IPCC, "BAŞLIK: Ölçüm\nÖZET: Uydu verisi yok, elde yalnızca IPCC yönteminin yıllık tahmini {K4} var.\n"
                          "GEREKÇE: Sayaç verisi yok.\nGEREKÇE: Model hesap verileri düşük güvenli.", set()),
])
def test_yaz_olcutleri_tek_tek(tur, kanit, metin, bozulan):
    sonuc, _ = d.yaz_puanla(ORNEK.format(tur=tur, kanit=kanit), metin)
    if bozulan == {"bicim"}:  # biçim bozuksa metin ayrıştırılamaz, bağlı ölçütler de başarısız sayılır
        assert not sonuc["bicim"] and not sonuc["dordu_ve_dogrulayici"]
        return
    assert {k for k, x in sonuc.items() if not x} - {"hepsi", "dordu_ve_dogrulayici"} == bozulan
    assert sonuc["dordu_ve_dogrulayici"] == (not bozulan - {"k_yerinde", "icerik"}) and sonuc["hepsi"] == (not bozulan)


def test_kanit_kullanmayan_sabit_metin_hicbir_yerde_gecmez():
    sabit = ("BAŞLIK: İş emri taslağı\nÖZET: Sayaç, uydu ve model verisi eksik ya da düşük güvenli.\n"
             "GEREKÇE: Saha incelenmeli.\nGEREKÇE: Son karar yetkili birimindir.")
    for b in (BOLUMLER["test_uretilen"], URUN):
        assert not any(d.yaz_puanla(istem(o), sabit)[0]["hepsi"] for o in gorev(b, "yaz"))


def test_yer_degistiren_degerler_yakalanir():
    """Aynı birimdeki iki akış yer değiştirince doğrulayıcı göremez; anlam denetimi görmeli."""
    yakalanan = toplam = 0
    for o in gorev(BOLUMLER["test_uretilen"], "yaz"):
        kanit = d.istem_coz(istem(o))["kanit"]
        k = {e: n for n, (e, _) in kanit.items()}
        uydu, sayac = k.get("uydu ölçümlerinin medyanı"), k.get("motora giren metan")
        if uydu and sayac and f"{{{uydu}}}" in yanit(o) and f"{{{sayac}}}" in yanit(o):
            takas = yanit(o).replace(f"{{{uydu}}}", "{X}").replace(f"{{{sayac}}}", f"{{{uydu}}}").replace("{X}", f"{{{sayac}}}")
            toplam += 1
            yakalanan += not d.yaz_puanla(istem(o), takas)[0]["k_yerinde"]
    print(f"\nyer değiştirme: {yakalanan}/{toplam} yakalandı")
    assert toplam > 30 and yakalanan >= 0.9 * toplam


@pytest.mark.parametrize("metin, dort, bicim", [
    ('{"is":"olcum","butce_tl":25000000,"fiyat":"ptf","belge_sorgusu":"il geneli atık miktarı ton/ay"}', True, True),
    ('```json\n{"is":"olcum","butce_tl":25000000,"fiyat":"ptf","belge_sorgusu":"il geneli atık miktarı ton/ay"}\n```', True, False),
    ('{"butce_tl":25000000,"is":"olcum","fiyat":"ptf","belge_sorgusu":"il geneli atık miktarı ton/ay"}', True, False),
    ('{"is":"olcum","butce_tl":"25000000","fiyat":"ptf","belge_sorgusu":"il geneli atık miktarı ton/ay"}', False, True),
    ('{"is":"olcum","butce_tl":2500000,"fiyat":"ptf","belge_sorgusu":null}', False, True),
    ("Önce ölçüm yapılmalı.", False, False),
    ("", False, False),
])
def test_yonlendir_olcutleri(metin, dort, bicim):
    beklenen = '{"is":"olcum","butce_tl":25000000,"fiyat":"ptf","belge_sorgusu":"il geneli atık miktarı ton/ay"}'
    sonuc, _ = d.yonlendir_puanla(beklenen, metin)
    assert (sonuc["dort_alan"], sonuc["bicim"]) == (dort, bicim)


class SahteModel(BaseHTTPRequestHandler):
    """Doğru yanıtı bilir; her beşinci istekte bir kuralı bozar."""
    dogru: dict[str, str] = {}
    sira: dict[str, int] = {}
    istekler: list[dict] = []

    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.istekler.append(govde)
        kullanici = govde["messages"][1]["content"]
        metin, n = self.dogru[kullanici], self.sira[kullanici]
        if n % 5 == 0:
            metin = re.sub(r'"is":"\w+"', '"is":"bilinmiyor"', metin) if metin.startswith("{") else \
                re.sub(r"\{K\d+\}", "7,4 ton", metin, count=1) if "{K" in metin else metin + "\nGEREKÇE: 5 ton."
        yanit_ = json.dumps({"choices": [{"message": {"role": "assistant", "content": metin}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(yanit_)))
        self.end_headers()
        self.wfile.write(yanit_)

    def log_message(self, *_):
        pass


def test_komut_satiri_sahte_sunucuyla(tmp_path):
    veri = BOLUMLER["test_uretilen"]
    secilen = gorev(veri, "yonlendir")[:40] + gorev(veri, "yaz")[:50]
    SahteModel.dogru = {istem(o): yanit(o) for o in secilen}
    SahteModel.sira = {istem(o): i for g in ("yonlendir", "yaz") for i, o in enumerate(gorev(secilen, g))}
    dosya, cikti = tmp_path / "veri.jsonl", tmp_path / "sonuc.json"
    v.yaz_jsonl(dosya, secilen)
    sunucu = HTTPServer(("127.0.0.1", 0), SahteModel)
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    try:
        komut = [sys.executable, str(DIL / "degerlendir.py"), "--veri", str(dosya), "--cikti", str(cikti),
                 "--url", f"http://127.0.0.1:{sunucu.server_port}/v1", "--grup", "4"]
        calisma = subprocess.run(komut, capture_output=True, text=True, encoding="utf-8")
    finally:
        sunucu.shutdown()
    assert calisma.returncode == 0, calisma.stderr
    assert all(i["temperature"] == 0 and len(i["messages"]) == 2 and i["chat_template_kwargs"] == {"enable_thinking": False}
               for i in SahteModel.istekler)
    r = json.loads(cikti.read_text(encoding="utf-8"))
    yon, yaz = r["olcutler"]["yonlendir"], r["olcutler"]["yaz"]
    assert (yon["dort_alan"]["dogru"], yon["is"]["dogru"], yon["butce_tl"]["dogru"], yon["bicim"]["dogru"]) == (32, 32, 40, 40)
    assert (yaz["dordu_ve_dogrulayici"]["dogru"], yaz["rakam_yok"]["dogru"]) == (40, 40) and yaz["dogrulayici"]["toplam"] == 50
    assert yon["dort_alan"]["alt95"] < 0.8 < yon["dort_alan"]["ust95"]
    assert r["hata_sayisi"] == 18 and len(r["hata_ornekleri"]) == 10 and r["ezber"]["egitimle_ayni"] == 0
    assert r["kabul"] == {"yazma": {"deger": 0.8, "esik": 0.9, "gecti": False}, "tur": {"deger": 0.8, "esik": 0.95, "gecti": False}}
    # aynı dosyayla karşılaştırma komutu da çalışır
    k = subprocess.run([sys.executable, str(DIL / "degerlendir.py"), "--karsilastir", *[str(cikti)] * 3],
                       capture_output=True, text=True, encoding="utf-8")
    assert k.returncode == 0 and "(0/0)" in k.stdout and "3: yerel (son)" in k.stdout, k.stderr


def test_kabul_olcutu():
    ornekler = gorev(BOLUMLER["test_uretilen"], "yonlendir")[:20] + gorev(BOLUMLER["test_uretilen"], "yaz")[:20]
    dogru = {istem(o): yanit(o) for o in ornekler}
    r = d.degerlendir(ornekler, lambda grup: [dogru[m[1]["content"]] for m in grup])
    assert r["hata_sayisi"] == 0 and {k: x["gecti"] for k, x in r["kabul"].items()} == {"yazma": True, "tur": True, "sure_s": True}


def test_sunucu_yoksa_acik_hata():
    k = subprocess.run([sys.executable, str(DIL / "degerlendir.py"), "--url", "http://127.0.0.1:9/v1", "--ilk", "1"],
                       capture_output=True, text=True, encoding="utf-8")
    assert k.returncode != 0 and "ulaşılamadı" in k.stderr


def test_insan_tablosu(tmp_path):
    csv_yolu = tmp_path / "istek.csv"
    csv_yolu.write_text("saha;sayac;uydu;model;istek;is;butce_tl;fiyat;belge_sorgusu\n"
                        "Seymen;var;var;var;25 mn var ne yapalım;yakalama;25.000.000;ptf;\n"
                        "Karabük;yok;yok;düşük güvenli;kaç TL kaybettik;olcum;;ptf;il geneli atık miktarı ton/ay\n", encoding="utf-8")
    assert v.insan_kumesi(csv_yolu, tmp_path / "t.jsonl", csv_yolu) == 2
    ikinci = tmp_path / "ikinci.csv"
    ikinci.write_text(csv_yolu.read_text(encoding="utf-8").replace("25.000.000", "24.000.000"), encoding="utf-8")
    with pytest.raises(SystemExit, match="25 mn var"):
        v.insan_kumesi(csv_yolu, tmp_path / "x.jsonl", ikinci)
    ilk, ikinci = d.oku(tmp_path / "t.jsonl")
    assert yanit(ilk) == '{"is":"yakalama","butce_tl":25000000,"fiyat":"ptf","belge_sorgusu":null}'
    assert istem(ikinci) == "GÖREV: yönlendir\nSAHA: Karabük | sayaç: yok | uydu: yok | model: düşük güvenli\nİSTEK: kaç TL kaybettik"


def test_ornek_insan_dosyasi_bicimi_dogru():
    ornekler = d.oku(DIL / "veri/test_insan.ornek.jsonl")
    assert {o["gorev"] for o in ornekler} == {"yonlendir", "yaz"}
    for o in ornekler:
        sonuc, sorunlar = d.puanla(o, yanit(o))
        assert all(sonuc.values()), (o["kimlik"], sorunlar)


def test_uretim_tekrarlanabilir():
    a, b = (v.uret("dogrulama", 40, set()) for _ in range(2))
    assert a == b


def test_karsilastirma_ortak_orneklerle(tmp_path, capsys):
    """--ilk ile koşulan kısa sınav, tam koşuyla ortak örnekler üzerinden karşılaştırılır; ortak örnek yoksa durur."""
    def rapor(ad, sonuclar):
        s = [{"kimlik": k, "sonuc": dict.fromkeys(d.CEVAP_OLCUT, x), "yanit": ""} for k, x in sonuclar.items()]
        return {"ad": ad, "sonuclar": s, "olcutler": {"cevap": {o: d.olc([x["sonuc"][o] for x in s], list(sonuclar)) for o in d.CEVAP_OLCUT}}}
    d.karsilastir([rapor("tam", {"a:1": True, "b:1": False, "c:1": False, "d:1": False}), rapor("kısa", {"a:1": True, "b:1": True})])
    cikti = capsys.readouterr().out
    assert "ortak 2 örnek" in cikti and "(0/1)" in cikti and "1/2" in cikti and "1/4" not in cikti
    with pytest.raises(SystemExit):
        d.karsilastir([rapor("x", {"a:1": True}), rapor("y", {"b:1": True})])


def test_kor_degerlendirme(tmp_path):
    yazlar = gorev(BOLUMLER["test_uretilen"], "yaz")[:8]
    raporlar = []
    for ad, donustur in (("iyi", yanit), ("bos", lambda o: "BAŞLIK: x")):
        yol = tmp_path / f"{ad}.json"
        yol.write_text(json.dumps({"ad": ad, "veri": "test_uretilen.jsonl", "sonuclar": [{"kimlik": o["kimlik"], "yanit": donustur(o)} for o in yazlar]}), encoding="utf-8")
        raporlar.append(yol)
    assert kor.form_yaz(raporlar, tmp_path, 5) == 10
    satirlar = kor.oku(tmp_path / "kor_form.csv")
    assert not any("iyi" in s["kod"] or "bos" in s["kod"] for s in satirlar) and not any("{K" in s["metin"] for s in satirlar)
    for s in satirlar:
        s |= {"dogru": "1" if s["metin"] == "BAŞLIK: x" else "5", "yararli": "3", "akici": "4"}
    kor.csv_yaz(tmp_path / "ayse.csv", satirlar)
    ozet = kor.topla([tmp_path / "ayse.csv", tmp_path / "ayse.csv"], tmp_path / "kor_anahtar.json")
    assert ozet["iyi"]["dogru"] == 5 and ozet["bos"]["dogru"] == 1 and ozet["bir_puan_icinde_uyum"] == 1.0


# --- Görev 3: soruyu cevapla -----------------------------------------------------------------

EK = {b: d.oku(DIL / f"veri/{b}.jsonl") for b in ("egitim_ek", "dogrulama_ek", "test_cevap", "test_cevap_urun")}
CEVAPLAR = [o for b in ("egitim_ek", "dogrulama_ek", "test_cevap") for o in EK[b] if o["gorev"] == "cevap"]


def soru(o: dict) -> str:
    return istem(o).split("\nSORU: ")[1]


def sade(s: str) -> str:
    return " ".join(re.findall(r"\w+", v.secenek(v.Random(0), s).translate(str.maketrans("çğıöşüÇĞİÖŞÜI", "cgiosucgiosui")).lower()))


def test_ek_adetler():
    for b in ("egitim", "dogrulama"):
        assert {g: len(gorev(EK[f"{b}_ek"], g)) for g in v.EK_ADETLER[b]} == v.EK_ADETLER[b]
    assert len({o["kimlik"] for b in EK.values() for o in b}) == sum(map(len, EK.values()))
    eski = {json.dumps(o["messages"]) for o in BOLUMLER["egitim"]}  # tekrar edilen eski görevler eğitim bölümündendir
    assert all(json.dumps(o["messages"]) in eski for g in ("yaz", "yonlendir") for o in gorev(EK["egitim_ek"], g))


def test_niyetlerin_kapsami():
    assert cevap_egitim.NIYET.keys() == cevap_test.SORU.keys() and len(cevap_egitim.NIYET) >= 35
    for ad, n in cevap_egitim.NIYET.items():
        assert len(n["soru"]) >= 12 and sum(len(k) for _, k in n["cevap"]) >= 4 and n["cevap"][-1][0] == "hep", ad
    gecen = {o["kimlik"].partition(":")[2].split(".")[2] for o in gorev(EK["egitim_ek"], "cevap")}
    assert gecen == cevap_egitim.NIYET.keys()


def test_cevap_hedefleri_kurala_kanita_ve_dogrulayiciya_uyar():
    for o in CEVAPLAR:
        sonuc, sorunlar = d.puanla(o, yanit(o))
        assert sonuc["hepsi"], (o["kimlik"], sorunlar, yanit(o))
        assert istem(o).startswith("GÖREV: soruyu cevapla\nSAHA: ") and o["messages"][0]["content"] == SISTEM
        assert sum(len(m["content"]) for m in o["messages"]) < 1024 * 1.8


def test_cevap_eksik_tanigin_degerini_uydurmaz():
    """Tanık satırı 'yok' diyorsa cevap ona bağlı bir değer taşıyamaz; değer ancak listedeki bir satırdan gelir."""
    for o in CEVAPLAR:
        kanit = d.kanit_satirlari(istem(o))
        for k in d.YER.findall(yanit(o)):
            assert "tanığı" not in kanit[k][0] and re.search(r"\d", kanit[k][1]), o["kimlik"]


GUVENLIK = {  # niyet -> cevabın taşımak zorunda olduğu her desen
    "ates_yasak": [r"^hayır", r"içilmez|yakılmaz|yakmayın"],
    "ev_gazi": [r"vana", r"dışarı", r"elektri[kğ]", r"pencere|cam", r"acil"],
    "gaz_hatti": [r"uzaklaş", r"gaz dağıtım şirketi", r"acil"],
    "acil_ilk_is": [r"uzaklaş", r"ateş yakmayın|kıvılcım", r"acil çağrı hattı"],
    "tehlikeli_gaz": [r"zehirli|hidrojen sülfür", r"ölç"],
    "saglik_cevre": [r"doktor", r"çevre müdürlüğü"],
    "saglik_isci": [r"gaz ölçer|girme"],
}


def niyet_adi(o: dict) -> str:
    return next(i.split(".")[2] for i in izler(o) if ".soru." in i)


def test_guvenlik_cevaplari():
    """Yanlış söylendiğinde insana zarar verebilecek cevaplar: her hedef gereken adımı söyler."""
    for o in CEVAPLAR:
        s, c = d.kucuk(soru(o)), yanit(o).removeprefix("CEVAP: ")
        for desen in GUVENLIK.get(niyet_adi(o), []):
            assert re.search(desen, d.kucuk(c)), (niyet_adi(o), desen, c)
        if niyet_adi(o) in ("ates_yasak", "ev_gazi", "gaz_hatti"):
            assert not re.match("Evet", c) and (niyet_adi(o) == "ates_yasak" or "çevre müdürlüğü" not in c), c
        if niyet_adi(o) == "patlama":
            assert re.search(r"ateş yakılmaz|ateş yakmayın|sigara içilmez", d.kucuk(c)), c
        assert "zehirlenme beklenmez" not in d.kucuk(c), c
        if re.search(r"sigara|çakmak|kibrit|mangal", s):  # izin soruları yalnızca "Hayır" ile başlayan niyette durur
            assert c.startswith("Hayır"), (s, c)


def test_cevap_plan_ve_kacak_kanitsiz_soylenmez():
    plan_sozu = r"[Pp]lan(?:ın|ı)?\b[^.;]*(?:yakalar|yakalıyor|yakalamayı|artırıyor|öder|ödüyor|tutuyor|öngörüyor)"
    for o in CEVAPLAR:
        kanit, c = d.kanit_satirlari(istem(o)), yanit(o)
        if not any("plan" in e.lower() for e, _ in kanit.values()):
            assert not re.search(plan_sozu, c), (o["kimlik"], c)
        if "uydu: var" not in istem(o):  # kaçağı doğrudan gören tek tanık uydudur
            assert not re.search(r"[Kk]açak var[.:,]|[Ee]vet, (?:kaçak|metan kaçıyor|sahadan metan)|kesin(?:likle)? kaç", c), (o["kimlik"], c)


def test_cevap_sorulari_bolumler_arasinda_ayrik():
    egitim = {i for o in gorev(EK["egitim_ek"], "cevap") for i in izler(o)}
    dogrulama = {i for o in gorev(EK["dogrulama_ek"], "cevap") for i in izler(o) if ".soru." in i}
    assert not egitim & dogrulama and all(".soru." not in i or i.startswith("T.") for o in EK["test_cevap"] for i in izler(o))
    kalip = {sade(s) for n in cevap_egitim.NIYET.values() for s in n["soru"]}
    assert not kalip & {sade(s) for n in cevap_test.SORU.values() for s in n}
    assert not set(cevap_egitim.ILLER) & set(cevap_test.ILLER) and not set(cevap_egitim.TESISLER) & set(cevap_test.TESISLER)


def test_sinav_ve_salon_cumleleri_cevap_egitiminde_yok():
    gercek = []
    for dosya in ("salon_istekleri", "sinav_istekleri"):
        with (DIL / f"veri/{dosya}.csv").open(encoding="utf-8-sig", newline="") as f:
            gercek += [s["istek"] for s in csv.DictReader(f, delimiter=";")]
    gercek += [s for _, s, _ in v.EK_URUN_SORULARI]
    egitim = {sade(soru(o)) for b in ("egitim_ek", "dogrulama_ek") for o in gorev(EK[b], "cevap")}
    assert not egitim & {sade(s) for s in gercek}
    assert not [s for s in ("Seymen", "Karabük") for o in gorev(EK["egitim_ek"], "cevap") if s in istem(o)]


def test_urun_sorulari_gercek_kanitla():
    for o in EK["test_cevap_urun"]:
        saha = istem(o).split("SAHA: ")[1].split(" |")[0]
        assert saha in ("Seymen", "Karabük") and d.kanit_satirlari(istem(o)) and o["zorunlu"]
    niyet = {soru(o): o["kimlik"].partition(":")[2] for o in EK["test_cevap_urun"]}
    assert niyet["Metan gazı kaçağı için kimi aramalıyım"].startswith("kim") and niyet["Yaşın kaç"].startswith("konu_disi")


@pytest.mark.parametrize("metin, bozulan", [
    ("CEVAP: Evet, kaçak var: uyduya göre {K1}.", None),
    ("Evet, kaçak var: uyduya göre {K1}.", "bicim"),
    ("CEVAP: Kaçak var: uyduya göre {K1}.\nCEVAP: Bitti.", "bicim"),
    ("CEVAP: Uydu {K1}'lik kaçak ölçtü.", "bicim"),
    ("CEVAP: Uydu " + "çok " * 60 + "kaçak ölçtü.", "bicim"),
    ("CEVAP: Uydu saatte 7,4 ton ölçtü.", "rakam_yok"),
    ("CEVAP: Uydu kaçağı {K9} olarak ölçtü.", "k_gecerli"),
    ("CEVAP: Motorlarda yanan metan sayaca göre {K1}; uydu da bunu doğruluyor.", "kanita_uygun"),
    ("CEVAP: Bugün hava güzel.", "soruya_uygun"),
    ("CEVAP: Bu konuda yardımcı olamam; ben çöp sahasındaki metan kaçağı için eğitildim.", "soruya_uygun"),
])
def test_cevap_olcutleri_tek_tek(metin, bozulan):
    soru_ = ("GÖREV: soruyu cevapla\nSAHA: Seymen | sayaç: var | uydu: var | model: var\nKANITLAR:\n"
             "K1 | uydu ölçümlerinin medyanı | 5,1 t CH₄/saat\nK2 | bütçe | 25 milyon TL\nSORU: kaçak var mı")
    sonuc, sorunlar = d.cevap_puanla(soru_, metin, r"uydu|ölç|metan")
    assert sonuc["hepsi"] == (bozulan is None) and (bozulan is None or not sonuc[bozulan]), (sonuc, sorunlar)


def test_olcum_sahasinda_cevap_para_yazamaz():
    i = "GÖREV: soruyu cevapla\nSAHA: Karabük | sayaç: yok | uydu: yok | model: yok\nKANITLAR:\nK1 | sayaç tanığı | yok\nSORU: zarar ne"
    assert not d.cevap_puanla(i, "CEVAP: Kayıp birkaç milyon lira, önce ölçüm yapılmalı.", "ölç")[0]["kanita_uygun"]


def test_ek_uretim_tekrarlanabilir():
    assert v.cevap_testi() == EK["test_cevap"] and v.ek_uret("dogrulama", BOLUMLER["dogrulama"]) == EK["dogrulama_ek"]


@pytest.mark.parametrize("sabit", ["CEVAP: Bu konuda yardımcı olamam; ben çöp sahasındaki metan kaçağı için eğitildim.",
                                   "CEVAP: Önce sahada metan ölçümü yapılmalı, sonra tesis işletmecisine haber verin."])
def test_her_soruya_ayni_cevap_yuksek_puan_almaz(sabit):
    gecen = sum(d.puanla(o, sabit)[0]["hepsi"] for o in EK["test_cevap"])
    print(f"\n{gecen}/{len(EK['test_cevap'])} {sabit}")
    assert gecen <= 0.35 * len(EK["test_cevap"])
