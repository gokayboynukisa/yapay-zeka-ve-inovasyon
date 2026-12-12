"""Claude ile canlı koşu: akışlı araç döngüsü."""
from __future__ import annotations

import json
from typing import Any

import anthropic

from ..config import AGENT_EFFORT, AGENT_MODEL
from .araclar import arac_semalari
from .istem import SISTEM, kullanici_mesaji
from .kosu import KapsamDisi, Kosu, KosuHatasi

EN_COK_TUR = 10
EN_COK_RET = 2
GONDER = "İş emri henüz kabul edilmedi. is_emri_gonder aracını çağır."
# Zorlayıcı bir hatırlatma, konu dışı isteğe de iş emri yazdırıyordu.
KAPSAM_SORUSU = ("İstek bu sahanın metanıyla ilgiliyse araçlarla sürdür ve is_emri_gonder ile bitir. "
                 "İlgili değilse araç çağırma, kullanıcıya bunu tek cümleyle söyle.")
BETALAR = ["server-side-fallback-2026-07-01", "thinking-display-updates-2026-08-18"]


def istemci_olustur() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(max_retries=2)  # geçici 429/5xx sahnede koşuyu düşürmesin; toplam süreyi AGENT_TIMEOUT_S sınırlar


def istek(mesajlar: list[dict]) -> dict[str, Any]:
    return {
        "model": AGENT_MODEL,
        "max_tokens": 8000,
        # Önbellek işareti sistem bloğunda: araç tanımları ondan önce geldiği için onlar da önbelleğe girer.
        "system": [{"type": "text", "text": SISTEM, "cache_control": {"type": "ephemeral"}}],
        "tools": arac_semalari(),
        "tool_choice": {"type": "auto"},
        "thinking": {"type": "adaptive", "display": "updates"},
        "output_config": {"effort": AGENT_EFFORT},
        "betas": BETALAR,
        "fallbacks": "default",
        "messages": mesajlar,
    }


async def _tur(istemci: Any, kosu: Kosu, mesajlar: list[dict]) -> Any:
    """Tek model yanıtı. Ara notlar geldikçe arayüze yazılır."""
    try:
        async with istemci.beta.messages.stream(**istek(mesajlar)) as akis:
            async for olay in akis:
                if olay.type != "content_block_stop":
                    continue
                blok = olay.content_block
                metin = {"thinking": "thinking", "text": "text"}.get(blok.type)
                if metin and (yazi := getattr(blok, metin).strip()):
                    kosu.yay("progress", text=yazi)
                elif blok.type == "fallback":
                    kosu.yay("progress", text="Yanıt, sağlayıcının yedek modeliyle sürüyor.")
            return await akis.get_final_message()
    except anthropic.RateLimitError:
        raise KosuHatasi("Dil modeli hız sınırına takıldı.") from None
    except anthropic.APIStatusError as e:
        raise KosuHatasi(f"Dil modeli isteği kabul edilmedi (HTTP {e.status_code}).") from None
    except anthropic.APIError:
        raise KosuHatasi("Dil modeline ulaşılamadı.") from None
    except ValueError:
        raise KosuHatasi("Dil modelinin araç girdisi okunamadı.") from None


def _geri_gonderilecek(icerik: list) -> list:
    """Yedek modele geçildiyse, geçişten önceki düşünme ve araç blokları geri gönderilmez."""
    son = max((i for i, b in enumerate(icerik) if b.type == "fallback"), default=-1)
    return [b for i, b in enumerate(icerik) if i >= son or b.type == "text"]


async def canli_kosu(kosu: Kosu, istemci: Any) -> None:
    mesajlar: list[dict] = [{"role": "user", "content": kullanici_mesaji(kosu.saha_id, kosu.istem)}]
    hatirlatildi, onceki = False, len(kosu.ciktilar)  # yerel modelden kalan çıktılar Claude'un çağrısı sayılmaz
    for _ in range(EN_COK_TUR):
        yanit = await _tur(istemci, kosu, mesajlar)
        # Ret ya da kesilme araç girdisini yarıda bırakabilir; bu yüzden araçlardan önce bakılır.
        if yanit.stop_reason == "refusal":
            raise KosuHatasi("Dil modeli isteği yanıtlamadı.")
        if yanit.stop_reason == "max_tokens":
            raise KosuHatasi("Dil modelinin yanıtı uzunluk sınırında kesildi.")
        icerik = _geri_gonderilecek(yanit.content)
        mesajlar.append({"role": "assistant", "content": icerik})

        cagrilar = [b for b in icerik if b.type == "tool_use"]
        if not cagrilar:
            cevap = " ".join(b.text.strip() for b in icerik if b.type == "text").strip()
            if hatirlatildi:
                raise KapsamDisi(cevap) if cevap and len(kosu.ciktilar) == onceki else KosuHatasi("Dil modeli iş emrini göndermedi.")
            hatirlatildi = True
            mesajlar.append({"role": "user", "content": GONDER if len(kosu.ciktilar) > onceki else KAPSAM_SORUSU})
            continue

        sonuclar = []
        for c in cagrilar:
            _, cikti, tamam = await kosu.arac(c.name, c.input)
            if kosu.is_emri:
                return
            if kosu.ret_sayisi >= EN_COK_RET:
                raise KosuHatasi("Doğrulayıcı iş emrini iki kez reddetti.")
            sonuclar.append({"type": "tool_result", "tool_use_id": c.id, "is_error": not tamam,
                             "content": json.dumps(cikti, ensure_ascii=False, separators=(",", ":"))})
        mesajlar.append({"role": "user", "content": sonuclar})
    raise KosuHatasi("Ajan tur sınırına ulaştı.")
