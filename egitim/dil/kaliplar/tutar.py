"""Türk Lirası tutarlarını insanların yazdığı biçimlerde üretir."""
from __future__ import annotations

from random import Random

BIRLER = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
ONLAR = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
SAYI_SOZCUKLERI = {*BIRLER, *ONLAR, "yüz", "bin", "milyon", "milyar", "buçuk", "yarım", "lira", "tl", "dolar", "avro", "euro"} - {""}

EKLER = {  # son sözcük -> (i, e, le, lik)
    "TL": ("TL'yi", "TL'ye", "TL ile", "TL'lik"), "lira": ("lirayı", "liraya", "lirayla", "liralık"),
    "milyon": ("milyonu", "milyona", "milyonla", "milyonluk"), "milyar": ("milyarı", "milyara", "milyarla", "milyarlık"),
    "bin": ("bini", "bine", "binle", "binlik"),
}
HALLER = ("i", "e", "le", "lik")


def yaziyla(n: int) -> str:
    """1..999 -> 'yirmi beş'"""
    y, o, b = n // 100, n // 10 % 10, n % 10
    return " ".join(p for p in (BIRLER[y] if y > 1 else "", "yüz" if y else "", ONLAR[o], BIRLER[b]) if p)


def virgullu(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def noktali(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def tutar_sec(rng: Random) -> int:
    z = rng.random()
    if z < 0.50:
        return 1_000_000 * rng.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15, 16, 18, 20, 22, 24, 25, 28, 30, 35, 40, 45,
                                       50, 55, 60, 65, 70, 75, 80, 90, 100, 110, 120, 150, 180, 200, 250, 300, 400, 500, 750])
    if z < 0.65:
        return 1_000_000 * rng.randint(1, 999)
    if z < 0.80:
        return 500_000 * rng.randrange(1, 120, 2)  # buçuklu tutarlar
    if z < 0.85:
        return 100_000 * rng.randint(11, 499)
    if z < 0.92:
        return 100_000_000 * rng.randint(10, 60)
    return 1000 * rng.choice([50, 75, 100, 150, 200, 250, 300, 350, 400, 450, 600, 650, 700, 750, 800, 850, 900])


def _yazimlar(deger: int) -> dict[str, list[str]]:
    """Tutarın para birimi yazılmamış biçimleri. 'ekli' kümesindekiler ek alabilir."""
    ekli, duz = [], []
    if deger >= 1_000_000_000:
        olcek, ad, kisalar = 1_000_000_000, "milyar", ["mlr", "Mr"]
    elif deger >= 1_000_000:
        olcek, ad, kisalar = 1_000_000, "milyon", ["mn", "mn", "mln", "mio", "M"]
    else:
        olcek, ad, kisalar = 1000, "bin", ["k", "k"]
    tam, kalan = divmod(deger, olcek)
    kat = deger / olcek
    if abs(kat * 100 - round(kat * 100)) < 1e-9:
        ekli += [f"{virgullu(kat)} {ad}"] * 4
        if kalan:
            duz.append(f"{virgullu(kat).replace(',', '.')} {ad}")  # 12.5 milyon
        duz += [f"{virgullu(kat)} {k}" for k in kisalar[:2]] + [f"{virgullu(kat)}{kisalar[-1]}"]
        if len(kisalar) > 2:
            duz += [f"{virgullu(kat)} {k}" for k in kisalar[2:]]
    if tam and not kalan:
        ekli += [f"{yaziyla(tam)} {ad}"] * 2
    if kalan * 2 == olcek and ad != "bin":
        ekli += [f"{tam} buçuk {ad}", f"{yaziyla(tam)} buçuk {ad}"] if tam else []
    if tam and kalan and kalan % (olcek // 1000) == 0 and ad != "bin":
        alt_ad = {"milyar": "milyon", "milyon": "bin"}[ad]
        ekli.append(f"{tam} {ad} {kalan // (olcek // 1000)} {alt_ad}")
    if deger == 500_000:
        ekli.append("yarım milyon")
    if deger == 500_000_000:
        ekli.append("yarım milyar")
    tamsayi = [noktali(deger)] * 2 + [str(deger)]
    return {"ekli": ekli, "duz": duz, "tamsayi": tamsayi}


def tutar_yaz(rng: Random, deger: int, hal: str = "", parasiz: bool = True) -> str:
    """hal: '' yalın, 'i' belirtme, 'e' yönelme, 'le' araç, 'lik' sıfat. parasiz: 'TL' hiç yazılmayabilir."""
    y = _yazimlar(deger)
    if hal:
        metin = rng.choice(y["ekli"])
        metin += rng.choice([" TL", " lira", " lira"] + [""] * 2 * parasiz)
        govde, _, son = metin.rpartition(" ")
        return f"{govde} {EKLER[son][HALLER.index(hal)]}"
    tur = rng.choices(["ekli", "duz", "tamsayi"], [0.6, 0.22, 0.18])[0]
    metin = rng.choice(y[tur])
    if tur == "tamsayi":
        return metin + rng.choice([" TL", " TL", " lira", "₺"])
    return metin + rng.choice([" TL", " TL", " lira", " ₺"] + [""] * parasiz)


def aralik_yaz(rng: Random) -> tuple[dict[str, str], int]:
    """Bütçe aralığı. Etiket üst sınırdır: harcanabilecek en yüksek tutar."""
    alt = rng.choice([2, 3, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100, 150, 200])
    ust = alt + rng.choice([1, 2, 5, 10, 20, 50])
    para = rng.choice([" TL", " lira", ""])
    birlesik = rng.choice([f"{alt}-{ust} milyon{para}", f"{alt} ila {ust} milyon{para}", f"{alt}–{ust} mn TL",
                           f"{yaziyla(alt)} ile {yaziyla(ust)} milyon{para}", f"{alt} - {ust} milyon{para}"])
    return {"alt": f"{alt} milyon{para}", "ust": f"{ust} milyon{para or ' TL'}", "alt_ust": birlesik}, ust * 1_000_000


def doviz_yaz(rng: Random) -> str:
    return rng.choice([f"{rng.choice([100, 250, 400, 500, 750])} bin {rng.choice(['dolar', 'avro', 'euro'])}",
                       f"{rng.choice([1, 2, 3, 5])} milyon {rng.choice(['dolar', 'avro', 'euro', 'USD'])}"])
