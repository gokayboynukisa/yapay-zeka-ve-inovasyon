"""Ajan döngüsü, yedek zinciri ve HTTP uçları.

Claude'a gerçek istek atılmaz: gerçek SDK istemcisi, SSE baytları üreten sahte bir taşıma katmanıyla çalışır.
Bu testler gerçek API'nin davranışını kanıtlamaz.
"""
import asyncio
import json

import anthropic
import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent import canli, kayit, yurut
from app.agent.araclar import arac_semalari, istem_butcesi, olcum_planla
from app.agent.kosu import Depo, Kosu
from app.agent.sayilar import tr_sayi
from app.routers import agent as uc

ISTEM = "2027 bütçesi 25 milyon TL. Seymen için iş emri hazırla."


# --- sahte Claude ---------------------------------------------------------------

def arac_blogu(no, ad, girdi):
    return {"type": "tool_use", "id": f"toolu_{no}", "name": ad, "input": girdi}


def sse(bloklar, stop_reason="tool_use"):
    """Messages API'nin akış biçiminde tek yanıt."""
    olaylar = [{"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}}]
    for i, b in enumerate(bloklar):
        if b["type"] == "tool_use":
            bas = b | {"input": {}}
            ham = json.dumps(b["input"], ensure_ascii=False)
            parcalar = [{"type": "input_json_delta", "partial_json": ham[j:j + 40]} for j in range(0, len(ham), 40)]
        elif b["type"] == "thinking":
            bas = {"type": "thinking", "thinking": "", "signature": ""}
            parcalar = [{"type": "thinking_delta", "thinking": b["thinking"]}, {"type": "signature_delta", "signature": "imza"}]
        elif b["type"] == "text":
            bas, parcalar = {"type": "text", "text": ""}, [{"type": "text_delta", "text": b["text"]}]
        else:
            bas, parcalar = b, []
        olaylar.append({"type": "content_block_start", "index": i, "content_block": bas})
        olaylar += [{"type": "content_block_delta", "index": i, "delta": p} for p in parcalar]
        olaylar.append({"type": "content_block_stop", "index": i})
    olaylar += [{"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                 "usage": {"output_tokens": 20}}, {"type": "message_stop"}]
    return "".join(f"event: {o['type']}\ndata: {json.dumps(o, ensure_ascii=False)}\n\n" for o in olaylar).encode()


class SahteClaude:
    """Sırayla verilen yanıtları döner, gelen istekleri saklar."""

    def __init__(self, *yanitlar):
        self.yanitlar, self.istekler, self.basliklar = list(yanitlar), [], []
        self.istemci = anthropic.AsyncAnthropic(
            api_key="test", max_retries=0,
            http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(self._yanitla)))

    async def _yanitla(self, istek):
        self.istekler.append(json.loads(istek.content))
        self.basliklar.append(istek.headers)
        yanit = self.yanitlar.pop(0)
        if isinstance(yanit, int):
            return httpx2.Response(yanit, json={"type": "error", "error": {"type": "x", "message": "gizli ayrıntı"}})
        if isinstance(yanit, float):
            await asyncio.sleep(yanit)
            yanit = sse([], "end_turn")
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=yanit)


def kos(saha="seymen", mod="canli", sahte=None, istem=ISTEM):
    async def _kos():
        kosu = Kosu(istem, saha, mod)
        await yurut.yurut(kosu, sahte and sahte.istemci)
        return kosu
    return asyncio.run(_kos())


def tipler(kosu):
    return [o.type for o in kosu.olaylar]


def veri(kosu, tip):
    return [o.data for o in kosu.olaylar if o.type == tip]


ILK_TUR = sse([{"type": "thinking", "thinking": "Önce üç tanığı okuyorum."}, arac_blogu(1, "saha_kaniti", {})])
IKINCI_TUR = sse([arac_blogu(2, "kayip_fiyatla", {"scenario": "geri_donus_2023", "price_basis": "ptf"}),
                  arac_blogu(3, "mudahale_sec", {"budget_tl": 25000000, "idle_case": "kullanilabilir"})])


def teslim(ozet, no=4):
    return sse([arac_blogu(no, "is_emri_gonder", {
        "tip": "yakalama", "baslik": "Seymen gaz toplama iş emri",
        "ozet": {"text": ozet, "refs": [{"tool_call_id": "t2", "json_path": "results.net_tl"}]}, "gerekce": []})])


DOGRU, YANLIS = "Net gelir 44,7 milyon TL/yıl.", "Net gelir 74,7 milyon TL/yıl."


# --- canlı yol (sahte taşıma) ----------------------------------------------------

def test_canli_kosu_kabul_edilir():
    sahte = SahteClaude(ILK_TUR, IKINCI_TUR, teslim(DOGRU))
    kosu = kos(sahte=sahte)
    assert kosu.is_emri and kosu.mod == "canli" and veri(kosu, "done") == [{"mode": "canli", "ok": True}]
    assert veri(kosu, "progress") == [{"text": "Önce üç tanığı okuyorum."}]
    assert [d["name"] for d in veri(kosu, "tool_call")] == ["saha_kaniti", "kayip_fiyatla", "mudahale_sec", "is_emri_gonder"]
    # Kalemleri model değil sunucu doldurur.
    assert [k.model_dump() for k in kosu.is_emri.kalemler] == kosu.ciktilar["t3"]["items"] != []


def test_istek_bicimi():
    sahte = SahteClaude(ILK_TUR, IKINCI_TUR, teslim(DOGRU))
    kos(sahte=sahte)
    ilk, ikinci = sahte.istekler[0], sahte.istekler[1]
    assert ilk["model"] == "claude-opus-5-5" and ilk["tool_choice"] == {"type": "auto"}
    assert ilk["thinking"] == {"type": "adaptive", "display": "updates"} and ilk["fallbacks"] == "default"
    assert ilk["output_config"]["effort"] and not {"temperature", "top_p", "top_k"} & ilk.keys()
    assert ilk["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert set(canli.BETALAR) <= set(sahte.basliklar[0]["anthropic-beta"].split(","))
    assert ilk["tools"] == ikinci["tools"] and ilk["system"] == ikinci["system"]  # önbellek öneki değişmez
    # Düşünme bloğu imzasıyla geri gönderilir, sonuç doğru araca bağlanır ve kısa kimliği içerir.
    asistan, sonuc = ikinci["messages"][1:3]
    assert asistan["content"][0] == {"type": "thinking", "thinking": "Önce üç tanığı okuyorum.", "signature": "imza"}
    assert sonuc["content"][0]["tool_use_id"] == "toolu_1"
    assert json.loads(sonuc["content"][0]["content"])["kaynak_id"] == "t1"


def test_ilk_ret_modele_hata_olarak_doner_ikincide_duzelir():
    sahte = SahteClaude(ILK_TUR, IKINCI_TUR, teslim(YANLIS), teslim(DOGRU, 5))
    kosu = kos(sahte=sahte)
    assert kosu.mod == "canli" and kosu.is_emri.ozet.text == DOGRU
    assert [(d["attempt"], d["ok"]) for d in veri(kosu, "validator")] == [(1, False), (2, True)]
    geri = sahte.istekler[3]["messages"][-1]["content"][0]
    assert geri["is_error"] and "74,7" in geri["content"]


def test_ikinci_ret_kural_planina_gecer():
    kosu = kos(sahte=SahteClaude(ILK_TUR, IKINCI_TUR, teslim(YANLIS), teslim(YANLIS, 5)))
    gecis = veri(kosu, "fallback")[0]
    assert (gecis["from"], gecis["to"]) == ("canli", "kural") and "iki kez" in gecis["reason"]
    assert kosu.is_emri and kosu.mod == "kural" and "74,7" not in kosu.is_emri.model_dump_json()


@pytest.mark.parametrize("yanitlar, parca", [
    ([sse([arac_blogu(1, "saha_kaniti", {})], "refusal")], "yanıtlamadı"),
    ([sse([arac_blogu(1, "saha_kaniti", {})], "max_tokens")], "kesildi"),
    ([429], "hız sınırına"),
    ([401], "HTTP 401"),
    ([sse([{"type": "text", "text": "Merhaba"}], "end_turn")] * 2, "göndermedi"),
])
def test_canli_hata_kural_planina_gecer(yanitlar, parca):
    kosu = kos(sahte=SahteClaude(*yanitlar))
    assert parca in veri(kosu, "fallback")[0]["reason"] and "gizli" not in str(kosu.olaylar)
    assert kosu.is_emri and veri(kosu, "done") == [{"mode": "kural", "ok": True}]
    # Ret ya da kesilmeyle gelen araç çağrısı çalıştırılmaz; ilk çağrı kural planınındır.
    assert tipler(kosu).index("fallback") < tipler(kosu).index("tool_call")


def test_sure_siniri(monkeypatch):
    monkeypatch.setattr(yurut, "AGENT_TIMEOUT_S", 0.05)
    kosu = kos(sahte=SahteClaude(5.0))
    assert "süre" in veri(kosu, "fallback")[0]["reason"] and kosu.is_emri


def test_bozuk_arac_girdisi_calistirilmaz():
    kotu = sse([arac_blogu(1, "mudahale_sec", {"budget_tl": "çok"})])
    baska_butce = sse([arac_blogu(2, "mudahale_sec", {"budget_tl": 90000000, "idle_case": "kagit"})])
    sahte = SahteClaude(kotu, baska_butce, ILK_TUR, 500)
    sonuclar = veri(kos(sahte=sahte), "tool_result")
    assert not sonuclar[0]["ok"] and "şemaya uymuyor" in sonuclar[0]["output"]["hata"]
    assert not sonuclar[1]["ok"] and "25 milyon TL" in sonuclar[1]["output"]["hata"]


def test_arac_cagirmayan_yanit_bir_kez_hatirlatilir():
    sahte = SahteClaude(sse([{"type": "text", "text": "Başlıyorum."}], "end_turn"), ILK_TUR, IKINCI_TUR, teslim(DOGRU))
    kosu = kos(sahte=sahte)
    assert kosu.mod == "canli" and kosu.is_emri
    asistan, hatirlatma = sahte.istekler[1]["messages"][1:]
    assert asistan["content"] == [{"type": "text", "text": "Başlıyorum."}] and "is_emri_gonder" in hatirlatma["content"]


def test_yedek_modele_gecis_bloklari():
    class B:
        def __init__(self, tip):
            self.type = tip
    once = [B("thinking"), B("text"), B("tool_use"), B("fallback"), B("thinking"), B("tool_use")]
    assert [b.type for b in canli._geri_gonderilecek(once)] == ["text", "fallback", "thinking", "tool_use"]


def test_arac_semalari_strict_sinirlarina_uyar():
    metin = json.dumps(arac_semalari())
    assert len(arac_semalari()) == 6 and all(a["strict"] and a["eager_input_streaming"] for a in arac_semalari())
    assert not any(f'"{y}"' in metin for y in ("minimum", "maximum", "minLength", "maxLength", "default", "$ref", "title"))
    assert all(a["input_schema"]["additionalProperties"] is False for a in arac_semalari())


# --- kural modu --------------------------------------------------------------------

def test_seymen_yakalama_is_emri():
    kosu = kos(mod="kural")
    wo = kosu.is_emri
    assert wo.tip == "yakalama" and wo.kalemler and "25 milyon TL" in wo.model_dump_json()
    assert wo.durum == "TASLAK – onay yetkilide" and not any("varsayım olarak seçildi" in u for u in wo.uyarilar)


def test_karabuk_olcum_is_emri():
    wo = kos("karabuk", "kural", istem="Karabük için iş emri hazırla").is_emri
    assert wo.tip == "olcum" and wo.guven == "dusuk" and wo.olcum_adimlari
    assert not wo.kalemler and not wo.toplamlar and "milyon TL" not in wo.model_dump_json()


def test_istemdeki_rakam_kaynak_sayilmaz():
    kosu = kos(mod="kural", istem="Seymen için saatte 9,9 ton yaz")
    assert "9,9" in veri(kosu, "progress")[0]["text"] and "9,9" not in kosu.is_emri.model_dump_json()
    assert any("varsayım olarak seçildi" in u for u in kosu.is_emri.uyarilar)


@pytest.mark.parametrize("butce", ["1 TL", "250 bin TL", "60 milyon TL", "2,5 milyar TL"])
def test_her_butcede_gecerli_is_emri(butce):
    assert kos(mod="kural", istem=f"Bütçe {butce}").is_emri


@pytest.mark.parametrize("istem, beklenen", [
    ("2027 bütçesi 25 milyon TL", 25e6),
    ("1.500.000 TL ile plan yap", 1.5e6),
    ("60 milyon bütçeyle", 60e6),
    ("Yılda 500 milyon TL kaçan değeri çıkar, bütçe 40 milyon TL", 40e6),
    ("Yılda 500 milyon TL kayıp yaz", None),
    ("Bütçe 1 milyon dolar", None),
    ("2027 planı", None),
])
def test_istem_butcesi(istem, beklenen):
    assert istem_butcesi(istem) == beklenen


def test_olcum_plani_kalan_gun():
    from datetime import date
    plan = olcum_planla("karabuk", date(2026, 12, 12))
    assert plan["kurul"]["kalan_gun"]["value"] == 19 and len(plan["adimlar"]) == len(plan["eksik_taniklar"])


@pytest.mark.parametrize("saha", ["seymen", "karabuk"])
def test_tek_hane_bozma_taramasi(saha):
    """İş emri metnindeki her hane, öteki dokuz rakamla tek tek değiştirilir. Ölçülen: Seymen %97,6, Karabük %98,9 ret."""
    kosu = kos(saha, "kural")
    deneme = ret = 0
    for iddia in [kosu.is_emri.ozet, *kosu.is_emri.gerekce]:
        asil = iddia.text
        for i, harf in enumerate(asil):
            for yeni in "0123456789" if harf in "0123456789" else "":
                if yeni != harf:
                    iddia.text = asil[:i] + yeni + asil[i + 1:]
                    deneme, ret = deneme + 1, ret + (not kosu.dogrula(kosu.is_emri).ok)
        iddia.text = asil
    assert deneme > 300 and ret / deneme >= 0.95


def test_geri_donus_sorusu_yanitsiz_kalmaz():
    """Arayüzdeki ilk hazır cümle "en hızlı geri dönen" müdahaleyi sorar."""
    toplam = kos("seymen", "kural").is_emri.toplamlar
    metin = " ".join(c.text for c in kos("seymen", "kural").is_emri.gerekce)
    assert toplam["cost_tl"].value / toplam["cash_ptf_tl"].value == pytest.approx(toplam["payback_ptf_years"].value, rel=1e-3)
    assert f"geri ödeme süresi {tr_sayi(toplam['payback_ptf_years'].value, 2)} yıl (varsayım)" in metin


# --- kayıt ---------------------------------------------------------------------------

def test_yalnizca_gercek_canli_kosu_kaydedilir_ve_oynatilir(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        kayit.kaydet(kos(mod="kural"), tmp_path)
    canli_kosu = kos(sahte=SahteClaude(ILK_TUR, IKINCI_TUR, teslim(DOGRU)))
    kayit.kaydet(canli_kosu, tmp_path)
    monkeypatch.setattr(yurut, "kayit_bul", lambda i, s: kayit.kayit_bul(i, s, tmp_path))

    benzer = "  2027 BÜTÇESİ 25 milyon TL; Seymen için iş emri hazırla"
    assert yurut.mod_sec(False, benzer, "seymen") == "kayit" and yurut.mod_sec(False, benzer, "karabuk") == "kural"
    tekrar = kos(mod="kayit", istem=benzer)
    assert tekrar.is_emri == canli_kosu.is_emri and tekrar.mod == "kayit"
    assert "Kayıttan oynatılıyor" in veri(tekrar, "progress")[0]["text"]
    assert [o.id for o in tekrar.olaylar] == list(range(1, len(tekrar.olaylar) + 1))
    assert veri(tekrar, "done") == [{"mode": "kayit", "ok": True}]


def test_bozulmus_kayit_kullanilmaz(tmp_path):
    yol = kayit.kaydet(kos(sahte=SahteClaude(ILK_TUR, IKINCI_TUR, teslim(DOGRU))), tmp_path)
    yol.write_text(yol.read_text(encoding="utf-8").replace("44,7 milyon", "94,7 milyon"), encoding="utf-8")
    assert kayit.kayit_bul(ISTEM, "seymen", tmp_path) is None


# --- HTTP ------------------------------------------------------------------------------

@pytest.fixture
def http(monkeypatch):
    monkeypatch.setattr(uc, "depo", Depo())
    uc._istekler.clear()
    app = FastAPI()
    app.include_router(uc.router, prefix="/api")
    with TestClient(app) as c:
        yield c


def baslat(http, saha="seymen", **ek):
    return http.post("/api/agent/runs", json={"prompt": ISTEM, "site_id": saha}, **ek)


def sse_oku(yanit):
    return [json.loads(s[6:]) for s in yanit.text.splitlines() if s.startswith("data: ")]


def test_http_kosu_dogrulama_ve_yeniden_baglanma(http):
    yanit = baslat(http)
    assert yanit.status_code == 201 and yanit.json()["mode"] == "kural" and len(yanit.json()["run_id"]) >= 20
    yol = f"/api/agent/runs/{yanit.json()['run_id']}"
    akis = http.get(f"{yol}/events")
    olaylar = sse_oku(akis)
    assert akis.headers["content-type"].startswith("text/event-stream") and "no-transform" in akis.headers["cache-control"]
    assert olaylar[0]["type"] == "run_started" and olaylar[-1]["type"] == "done"
    assert sse_oku(http.get(f"{yol}/events", headers={"Last-Event-ID": "3"}))[0]["id"] == 4
    assert http.get(f"{yol}/events", headers={"Last-Event-ID": str(olaylar[-1]["id"])}).status_code == 204

    wo = next(o for o in olaylar if o["type"] == "work_order")["data"]["work_order"]
    assert http.post(f"{yol}/verify", json=wo).json()["ok"]
    wo["gerekce"][4]["text"] = wo["gerekce"][4]["text"].replace("44,7", "84,7")
    sonuc = http.post(f"{yol}/verify", json=wo).json()
    assert not sonuc["ok"] and [(s["where"], s["number"]) for s in sonuc["issues"]] == [("gerekce[4]", "84,7")]


def test_http_pdf(http):
    kimlik = baslat(http, "karabuk").json()["run_id"]
    http.get(f"/api/agent/runs/{kimlik}/events")
    pdf = http.get(f"/api/agent/runs/{kimlik}/is-emri.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    uc.depo.getir(kimlik).is_emri = None
    assert http.get(f"/api/agent/runs/{kimlik}/is-emri.pdf").status_code == 409


def test_http_hatalari(http):
    assert baslat(http, "yok").status_code == 404
    assert http.get("/api/agent/runs/yok/events").status_code == 404
    assert http.post("/api/agent/runs", json={"prompt": "x" * 601}).status_code == 422


def test_hiz_siniri(http):
    kodlar = [baslat(http).status_code for _ in range(uc.DAKIKADA_KOSU + 1)]
    assert kodlar[:-1] == [201] * uc.DAKIKADA_KOSU and kodlar[-1] == 429


def test_sunum_anahtari_hiz_sinirina_takilmaz(http, monkeypatch):
    async def bos(kosu):
        pass
    monkeypatch.setattr(uc, "HAS_LLM", True)
    monkeypatch.setattr(uc, "DEMO_KEY", "anahtar")
    monkeypatch.setattr(uc, "yurut", bos)
    for _ in range(uc.DAKIKADA_KOSU + 1):
        baslat(http)
    assert baslat(http, headers={"X-Demo-Key": "yanlış".encode()}).status_code == 429
    assert baslat(http, headers={"X-Demo-Key": "anahtar"}).json()["mode"] == "canli"


def test_canli_mod_yalnizca_dogru_anahtarla(monkeypatch):
    monkeypatch.setattr(uc, "HAS_LLM", True)
    monkeypatch.setattr(uc, "DEMO_KEY", "ğ-anahtar")
    assert uc._canli_izinli("ğ-anahtar") and not uc._canli_izinli("yanlış") and not uc._canli_izinli(None)
    monkeypatch.setattr(uc, "DEMO_KEY", "")
    assert not uc._canli_izinli("")


def test_depo_siniri():
    async def _dene():
        depo, kosular = Depo(sinir=2), [Kosu("x", "seymen", "kural") for _ in range(3)]
        for k in kosular:
            depo.ekle(k)
        return [depo.getir(k.id) is not None for k in kosular]
    assert asyncio.run(_dene()) == [False, True, True]
