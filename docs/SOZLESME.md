# Modül sözleşmesi

Veri tipleri: `api/app/contracts.py` (Python) ve `web/src/contracts.ts` (TypeScript). Biri değişirse diğeri de değişir.
Sabit rakamlar yalnızca `data/rakam_karti.json`'dan okunur; koda rakam gömülmez.

## HTTP uçları

| Yol | Dönüş | Dosya |
|---|---|---|
| `GET /api/health` | `{ok, model, llm, canli_yerel, yazilmis}`: kendi dil modelimizin adı, model şu an bağlı mı (`llm` ve `canli_yerel` aynı değerdir; `llm` arayüzle uyum için durur), hazır metni olan kanıt sayısı | `app/main.py` |
| `GET /api/sites` | `SiteSummary[]` | `routers/sahalar.py` |
| `GET /api/sites/{id}` | `SiteDetail` (`seymen`, `karabuk`) | `routers/sahalar.py` |
| `POST /api/loss` | `LossRequest` → `LossResult` | `routers/sahalar.py` |
| `POST /api/optimize` | `OptimizeRequest` → `OptimizeResult` | `routers/optimize.py` |
| `GET /api/price` | `{frozen: Num, live: Num\|null, live_hour, stale}` | `routers/fiyat.py` |
| `GET /api/tuyolcer` | model karşılaştırma tablosu + Seymen tüyleri | `routers/tuyolcer.py` |
| `GET /api/belgeler?q=` | `DocHit[]` | `routers/belgeler.py` |
| `GET /api/eyidep/{id}` , `.csv` | YSEPA AT1 uyumlu taslak satır | `routers/eyidep.py` |
| `POST /api/agent/runs` | `AgentRunRequest` → `AgentRunCreated`; `X-Demo-Key` yalnızca dil modeli için | `routers/agent.py` |
| `GET /api/agent/runs/{id}/events` | SSE, her `data` bir `AgentEvent` | `routers/agent.py` |
| `POST /api/agent/runs/{id}/verify` | `WorkOrder` → `VerifyResult` (jüri rakamı bozunca reddeder) | `routers/agent.py` |
| `GET /api/agent/runs/{id}/is-emri.pdf` | PDF | `routers/agent.py` |

## Python fonksiyonları (modüller arası)

```python
# app/evidence.py
def list_sites() -> list[SiteSummary]
def get_site(site_id: str) -> SiteDetail            # bilinmeyen saha: KeyError
# app/loss.py
def price_loss(req: LossRequest) -> LossResult      # sayaç yoksa results boş, notes açıklar
# app/optimize.py
def optimize(req: OptimizeRequest) -> OptimizeResult
# app/belgebul.py
def search(q: str, k: int = 3) -> list[DocHit]
# app/eyidep.py
def draft_row(site_id: str) -> dict
# app/pdf.py
def work_order_pdf(wo: WorkOrder) -> bytes
# app/agent/verifier.py
def verify(wo: WorkOrder, tool_outputs: dict[str, dict]) -> VerifyResult
```

`LossResult.results` anahtarları: `energy_gross_mwh`, `energy_net_mwh`, `gross_tl`, `net_tl`, `co2e_t`, `ch4_t_h`, `households`.
`SiteDetail.reconciliation` anahtarları: `captured_t_h`, `uncaptured_t_h`, `generated_t_h`, `captured_share`, `capacity_factor`, `idle_mw`, `idle_mw_90`.

## Ajan

- Araçlar: `saha_kaniti`, `kayip_fiyatla`, `mudahale_sec`, `olcum_planla`, `belge_ara`, `is_emri_gonder`.
- 2'den az `ok` tanık varsa yakalama iş emri ve TL açığı üretilmez; `tip = "olcum"` olur.
- Dil modeli rakam hesaplamaz. Metindeki her rakam bir araç çıktısına bağlanır; bağlanmayanı doğrulayıcı reddeder.
- Modlar, denenme sırasıyla: `yerel` (kendi ince ayarlı modelimiz), `kayit` (önceki gerçek koşunun tekrarı), `kural` (dil modeli yok; aynı araçlar sabit sırayla). Arayüz modu her zaman gösterir.
