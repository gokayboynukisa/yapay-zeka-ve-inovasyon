# Koşu kayıtları

Burada yalnızca **gerçek canlı koşuların** kayıtları durur. Klasör boşsa kayıt yoktur; uygulama o zaman `kural` modunda çalışır. Elle yazılmış ya da düzenlenmiş kayıt eklenmez.

## Kayıt almak

Sunucu `AGENT_KAYDET=1` ortam değişkeniyle ve `ANTHROPIC_API_KEY` + `DEMO_KEY` tanımlıyken başlatılır. Arayüzden canlı koşu yapılır. Doğrulayıcıdan geçen koşu bu klasöre yazılır; yedek moda düşen koşu yazılmaz.

Arayüzdeki dört hazır cümle tek komutla da kaydedilir: `python scripts/ajan_olc.py --hazir`.

Karabük kayıtlarında günün tarihi ve "kalan gün" yazar; bu iki kayıt sunum günü yeniden alınmalıdır.

## Biçim

Dosya adı: `<anahtar>.json`. Anahtar, saha kimliği ile sadeleştirilmiş istemin SHA-256 özetinin ilk 16 hanesidir. Büyük/küçük harf, noktalama ve boşluk farkları aynı anahtarı verir.

| Alan | İçerik |
|---|---|
| `surum` | Biçim sürümü (1) |
| `kayit_zamani` | UTC zaman damgası |
| `model` | Koşuyu yapan model |
| `istem`, `site_id` | Kullanıcının istemi ve saha |
| `olaylar` | Koşunun bütün `AgentEvent` olayları, özgün zamanlarıyla |
| `ciktilar` | Araç çıktıları (`t1`, `t2`, …) |
| `is_emri` | Kabul edilen `WorkOrder` |

Kayıt oynatılmadan önce iş emri, kendi araç çıktılarıyla yeniden doğrulanır. Doğrulamadan geçmeyen kayıt kullanılmaz. Arayüz bu koşularda modu "kayıt" olarak gösterir.
