"""Mod seçimi ve yedek zinciri: yerel -> canlı -> kayıt -> kural. Arayüze her zaman gerçek mod bildirilir."""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from ..config import AGENT_TIMEOUT_S, MODEL_ADI, YEREL_TIMEOUT_S
from .canli import canli_kosu, istemci_olustur
from .kayit import kaydet, kayit_bul, kayittan_oynat
from .kosu import BosPlan, KapsamDisi, Kosu, KosuHatasi
from .kural import kural_kosusu
from .yerel import yerel_kosu

log = logging.getLogger(__name__)


def mod_sec(istem: str, saha_id: str, *, yerel: bool = False, canli: bool = False) -> str:
    if yerel:
        return "yerel"
    if canli:
        return "canli"
    return "kayit" if kayit_bul(istem, saha_id) else "kural"


async def _dil_modeli(kosu: Kosu, istemci: Any) -> None:
    sure = YEREL_TIMEOUT_S if kosu.mod == "yerel" else AGENT_TIMEOUT_S
    try:
        async with asyncio.timeout(sure):
            await (yerel_kosu(kosu, istemci) if kosu.mod == "yerel" else canli_kosu(kosu, istemci or istemci_olustur()))
    except TimeoutError:
        raise KosuHatasi("Dil modeli süre sınırında bitiremedi.") from None
    if os.getenv("AGENT_KAYDET") == "1":
        await asyncio.to_thread(kaydet, kosu)


async def yurut(kosu: Kosu, istemci: Any = None, *, canli_yedek: bool = False) -> None:
    """Koşuyu baştan sona yürütür. Hata fırlatmaz; her durumda 'done' olayıyla biter.

    canli_yedek: yerel model başaramazsa Claude denenebilir. istemci: testlerin sahte istemcisi, yalnızca ilk mod kullanır.
    """
    kosu.yay("run_started", mode=kosu.mod, site_id=kosu.saha_id, prompt=kosu.istem, model=MODEL_ADI.get(kosu.mod))
    try:
        while kosu.mod in MODEL_ADI:
            try:
                await _dil_modeli(kosu, istemci)
                break
            except KapsamDisi:
                raise
            except Exception as e:
                if not isinstance(e, KosuHatasi):
                    log.exception("%s koşusu beklenmedik biçimde durdu", kosu.mod)
                if kosu.is_emri:  # iş emri hazır, yalnızca kaydı yazılamadı
                    break
                neden = str(e) if isinstance(e, KosuHatasi) else "Dil modeli koşusu beklenmedik biçimde durdu."
                claude = canli_yedek and kosu.mod == "yerel" and not isinstance(e, BosPlan)
                _yedege_gec(kosu, "kural" if isinstance(e, BosPlan) else mod_sec(kosu.istem, kosu.saha_id, canli=claude), neden)
                istemci = None
        if kosu.mod == "kayit" and kosu.is_emri is None:
            if kayit := kayit_bul(kosu.istem, kosu.saha_id):
                kosu.yay("progress", text=f"Kayıttan oynatılıyor ({kayit['kayit_zamani'][:10]}, {kayit['model']}).")
                await kayittan_oynat(kosu, kayit)
            else:
                _yedege_gec(kosu, "kural", "Kayıt okunamadı.")
        if kosu.mod == "kural" and kosu.is_emri is None:
            await kural_kosusu(kosu)
    except KapsamDisi as e:
        # arıza değil, kullanıcıya cevaptır
        kosu.yay("error", message=str(e), kapsam_disi=True, **({"modelden": True} if e.modelden else {}))
    except KosuHatasi as e:
        kosu.yay("error", message=str(e))
    except Exception:
        log.exception("Koşu tamamlanamadı")
        kosu.yay("error", message="Koşu tamamlanamadı.")
    kosu.yay("done", mode=kosu.mod, ok=kosu.is_emri is not None)


def _yedege_gec(kosu: Kosu, yeni_mod: str, neden: str) -> None:
    eski, kosu.mod, kosu.ret_sayisi = kosu.mod, yeni_mod, 0
    kosu.yay("fallback", **{"from": eski, "to": yeni_mod, "mode": yeni_mod, "reason": neden})
