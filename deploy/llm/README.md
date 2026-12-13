# Yerel dil modeli sunucusu

İnce ayarlı model (`SifirKacak-4B`, tabanı Qwen3-4B), GGUF dosyası olarak [llama.cpp](https://github.com/ggml-org/llama.cpp) sunucusunda çalışır. API ona OpenAI uyumlu adresten bağlanır; yerel modelin isteği makineden dışarı çıkmaz. Model kapalıysa modelin aynı kanıta daha önce yazdığı metin kullanılır; o da yoksa ya da model yazamazsa ajan sıradaki moda geçer (kayıt, sonra kural planı) ve arayüz bunu gösterir.

## GGUF dosyası

Beklenen ad: `SifirKacak-4B-Q4_K_M.gguf` (yaklaşık 2,5 GB; `egitim/dil/birlestir.py` bu adla yazar). Başka ad için `LLM_DOSYA` kullanılır.

Dosya **depo klasörünün dışında** durur. `deploy/yayinla.sh` sunucudaki klasörü depoyla eşitler; depoda olmayan dosyayı siler. Depo içine konan GGUF her yayında yeniden kopyalanır.

Kopyaladıktan sonra iki tarafta da `sha256sum` (Mac: `shasum -a 256`) çalıştırıp özetleri karşılaştırın.

## Sunucuda (8 vCPU, 16 GB, GPU yok)

**Ölçüldü, sahne için yavaş:** aynı boyuttaki ham Qwen3-4B bu sunucuda saniyede 4,2 belirteç yazdı, bir iş emri 63 saniye sürdü (12.12.2026). Bu yüzden model sunum bilgisayarında çalışır; aşağıdaki kurulum GPU'lu ya da daha hızlı bir sunucu içindir.

Sunucudaki `.env` dosyasına eklenir:

```
COMPOSE_FILE=docker-compose.yml:deploy/llm/compose.llm.yml
LLM_MODEL_KLASORU=/srv/hackathon/modeller
YEREL_TIMEOUT_S=150
```

`COMPOSE_FILE` sayesinde `deploy/yayinla.sh` değişmeden iki dosyayı birlikte kullanır. Elle başlatmak için:

```bash
docker compose up -d --wait llm
docker compose logs --tail 20 llm
```

Model portu dışarıya açılmaz; `llm` adlı iç ağda yalnızca `api` görür. İmajın sürümü değişebilir: deneme bitince `docker compose images llm` ile kimliği alıp `.env` içinde `LLM_IMAJ=ghcr.io/ggml-org/llama.cpp@sha256:...` olarak sabitleyin.

| Ayar | Değer | Neden |
|---|---|---|
| `-t 6` | üretim iş parçacığı | iki çekirdek API'ye ve CP-SAT'a kalır; `LLM_IS_PARCACIGI` ile 4, 6 ve 8 denenip hızlısı seçilir |
| `-tb 8` | istem okuma | kısa sürer, bütün çekirdekler kullanılır |
| `-c 4096 -np 2` | iki eşzamanlı istek, her biri 2.048 belirteç | en uzun istem yaklaşık 500, yanıt sınırı 450 belirteç |
| `--reasoning off` | düşünme kapalı | model böyle eğitildi; açık kalırsa istem eğitimdekinden farklı olur. API her istekte `enable_thinking: false` da gönderir |

## Site ve model ayrı makinelerdeyse: tünel

Sunucuda ekran kartı yoksa model, ekran kartlı bir bilgisayarda çalışır ve siteye SSH tüneliyle bağlanır. Tünel sunucuda yalnızca bir unix soketi açar; ağda dinleyen port yoktur ve modelin bilgisayarına dışarıdan girilemez.

Sunucudaki `.env` dosyasına bir kez eklenir:

```
COMPOSE_FILE=docker-compose.yml:deploy/llm/compose.tunel.yml
LLM_SOKET_KLASORU=/srv/hackathon/llm
```

Modelin bilgisayarında (`hack`: SSH ayarındaki sunucu adı):

```bash
ssh hack 'mkdir -p -m 711 /srv/hackathon/llm && rm -f /srv/hackathon/llm/llm.sock'
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=5 -R /srv/hackathon/llm/llm.sock:127.0.0.1:8080 hack &
ssh hack 'chmod 666 /srv/hackathon/llm/llm.sock'
curl -s SITE_ADRESI/api/health      # "canli_yerel": true
```

| Durum | Site ne yapar? |
|---|---|
| Model bağlı | Metni model o anda yazar; anahtar gerekmez. Anahtarsız ziyaretçiler toplam dakikada 10 canlı koşu başlatabilir |
| Aynı anda ikiden çok koşu | Sonraki ziyaretçi, modelin aynı kanıta daha önce yazdığı metni görür; sunum anahtarlı koşu sıraya girer |
| Tünel ya da model kapalı | En çok 1 saniye beklenir, sonra daha önce yazılmış metin kullanılır; ekranda nedeni yazar |
| Yazarken koparsa | 15 saniye sessizlikten sonra hazır metne geçilir |

## Sahnede: M4 ya da RTX 5060

Yedek olarak model sunum yapılan bilgisayarda da çalışır. llama.cpp sürümünü [yayın sayfasından](https://github.com/ggml-org/llama.cpp/releases) indirin (Mac: `macos-arm64`, Windows: `win-cuda` ve yanındaki `cudart` paketi). İki makinede de komut aynıdır:

```bash
llama-server -m SifirKacak-4B-Q4_K_M.gguf --alias SifirKacak-4B \
  --host 127.0.0.1 --port 8080 -ngl 99 -c 4096 -np 2 --reasoning off --no-webui
```

Windows'ta komutu tek satırda, `llama-server.exe` ile yazın. `--port` her zaman verilir; varsayılan port sürüme göre değişir. API'yi aynı bilgisayarda başlatın:

```bash
LLM_URL=http://127.0.0.1:8080/v1 DEMO_KEY=sahne make calistir
```

Modeli salon ağına açmayın (`--host 0.0.0.0` kullanmayın); sunucuda parola yoktur.

## Çalışıyor mu, ne kadar hızlı?

```bash
curl -fsS http://127.0.0.1:8080/health
```

Hız testi (sunucuda `docker compose exec -T llm` önekiyle çalıştırın, `python3` dışarıda kalır):

```bash
curl -s http://127.0.0.1:8080/v1/chat/completions -H 'Content-Type: application/json' -d '{"max_tokens":200,"temperature":0,"chat_template_kwargs":{"enable_thinking":false},"messages":[{"role":"system","content":"Sen SIFIR KAÇAK iş emri asistanısın. Yalnızca verilen kanıtları kullanır, rakam yazmaz, istenen biçimde yanıt verirsin."},{"role":"user","content":"GÖREV: iş emri yaz\nTÜR: yakalama\nSAHA: Seymen\nKANITLAR:\nK1 | uydu ölçümlerinin medyanı | 5,1 t CH₄/saat\nK2 | boştaki motor gücü | 19,0 MW\nK3 | bütçe | 25 milyon TL"}]}' \
 | python3 -c 'import json,sys; y=json.load(sys.stdin); t=y["timings"]; print(y["choices"][0]["message"]["content"]); print("bitiş:", y["choices"][0]["finish_reason"], "| okuma", round(t["prompt_per_second"]), "bel/sn | yazma", round(t["predicted_per_second"], 1), "bel/sn | toplam", round((t["prompt_ms"]+t["predicted_ms"])/1000, 1), "sn")'
```

Bir koşuda iki çağrı vardır: yönlendirme (yaklaşık 80 belirteç okur, 40 yazar) ve yazım (yaklaşık 400 okur, 230 yazar; en çok 300). Koşunun tamamı `YEREL_TIMEOUT_S` süresini aşarsa sıradaki moda geçilir. Apple M4'te (Metal) saniyede 32 belirteç, bir iş emri 8–13 saniye ölçüldü.

`bitiş: length` görülüyorsa model durma belirtecini üretmiyor demektir. GGUF içindeki sohbet şablonu ve `<|im_end|>` ayarı kontrol edilir.

## Ortam değişkenleri (API tarafı)

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `LLM_URL` | boş: yerel model kullanılmaz | Sunucu adresi, ör. `http://127.0.0.1:8080/v1`; compose bunu `http://llm:8080/v1` yapar |
| `LLM_SOKET` | boş | Adres yerine unix soketi; `compose.tunel.yml` verir |
| `CEVAP_GOREVI` | `0` | `1` ise soruyu önce kendi modelimiz cevaplar (Görev 3): iş emri istenmeyen soruda tek cevap, iş emri isteğindeki soruda iş emrinden önce. Kod cevabı denetler (`app/agent/cevap_denetimi.py`); geçmezse, model bağlı değilse ya da süresinde yanıt vermezse kodun kanıttan derlediği cevap gösterilir ve ekranda nedeni yazar. `0` iken soruları her zaman kod cevaplar. Yalnızca bu görevle eğitilmiş modelde (SifirKacak-4B-v2) açılır; sunucuda `.env` dosyasına `CEVAP_GOREVI=1` yazılır |
| `LLM_CEVAP_S` | `25` | Soru cevabı için süre sınırı (saniye); aşılırsa kodun cevabı gösterilir |
| `YEREL_TIMEOUT_S` | `75` | Yerel koşunun toplam süresi (saniye): yönlendirme, araçlar, en çok iki taslak |
| `LLM_MODEL` | `SifirKacak-4B` | `--alias` ile aynı ad |
| `LLM_GRAMER` | `1` | Yanıt biçimini GBNF ile zorlar. llama.cpp dışındaki sunucuda `0` |
| `LLM_YONLENDIR_S`, `LLM_YAZ_S` | `30`, `75` | Çağrı başına süre sınırı (saniye) |
| `LLM_IMAJ`, `LLM_DOSYA`, `LLM_MODEL_KLASORU`, `LLM_IS_PARCACIGI` | — | Yalnızca compose dosyası okur |

Gramer açıkken model rakam yazamaz ve listede olmayan K numarasını kullanamaz. Kod aynı kuralları yanıt geldikten sonra yeniden denetler; cümlelerin tanık durumuyla ve değerin anlamıyla çelişip çelişmediğine de bakar (`api/app/agent/cumle_denetimi.py`). Reddedilen taslak aynı istemle bir kez daha istenir, yine olmazsa kural planı yazar. Modelin kendi başarısı ölçülürken gramer kapatılır; aksi hâlde biçim puanı modele değil gramere ait olur.
