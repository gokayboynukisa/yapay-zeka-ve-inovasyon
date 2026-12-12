# Sistem kartı: iş emri ajanı ve doğrulayıcı

## Ne yapar

Kullanıcı tek cümle yazar ("2027 bütçesi 25 milyon TL, Seymen için iş emri hazırla"). Ajan sahanın üç tanığını okur, kaybı fiyatlar, bütçeye göre müdahale seçer ve Türkçe bir iş emri **taslağı** yazar. Tanık eksikse para hesabı yapmaz, ölçüm iş emri yazar.

Taslağı onaylayan her zaman yetkili kişidir. Sistem hiçbir işlemi kendiliğinden başlatmaz.

## Görev paylaşımı

| İş | Kim yapar |
|---|---|
| Hangi aracın çağrılacağı, Türkçe metin | Claude (`claude-opus-5-5`) ya da kural planı |
| Metan, TL ve tCO2e hesabı | `app/evidence.py`, `app/loss.py` |
| Müdahale seçimi | CP-SAT, `app/optimize.py` |
| Müdahale kalemleri, toplamlar, ölçüm adımları, uyarılar, güven | Sunucu, araç çıktılarından |
| Rakamların denetimi | `app/agent/verifier.py`, dil modeli yok |

## Araçlar

`saha_kaniti` · `kayip_fiyatla` · `mudahale_sec` · `olcum_planla` · `belge_ara` · `is_emri_gonder`

Koşu tek sahaya bağlıdır; saha kimliğini model değil sunucu verir. İstemde bütçe yazıyorsa araç başka bir bütçeyle çalışmaz.

## Doğrulayıcı

Her iddia, rakamlarının kaynağını `{tool_call_id, json_path}` olarak taşır. Doğrulayıcı metindeki her sayıyı okur ve yalnızca o iddianın kaynaklarıyla karşılaştırır.

Reddettikleri:
- kaynağı olmayan ya da kaynağıyla uyuşmayan rakam (yazıldığı hassasiyetin yuvarlama payı kadar tolerans, en çok %5),
- uyumsuz birim ya da ölçek (`t/saat` yerine `t/yıl`, `milyon` yerine `milyar`),
- bandın ucunu merkez değer gibi yazmak,
- yazıyla yazılmış miktar ("beş milyon TL"),
- araç çıktılarında geçmeyen tarih ve yıl,
- optimizasyon çıktısından farklı kalem ve toplam,
- ölçüm iş emrinde TL tutarı, değiştirilmiş iş emri tipi ya da "TASLAK" damgası.

İlk ret sorun listesiyle modele döner. İkinci ret canlı koşuyu bitirir ve kural planı devreye girer.

**Ölçüm (12.12.2026):** Kural planının iş emri metnindeki her hane, öteki dokuz rakamla tek tek değiştirildi. Seymen'de 828 bozmanın 808'i (%97,6), Karabük'te 378 bozmanın 374'ü (%98,9) reddedildi. Yeniden üretmek için: `pytest tests/test_agent.py -k bozma`.

**Yakalayamadıkları:**
- Rakamı aynı iddianın kaynağındaki başka bir rakamla değiştirmek ("6 ölçüm" yerine "8 ölçüm").
- Yılı, araç çıktısında geçen başka bir yılla değiştirmek ("2023 üretimi" yerine "2024 üretimi").
- Yuvarlama payı içindeki değişiklik (217.732 yerine 217.730; 21,1 yerine 21).
- Rakam içermeyen yanlış cümle. Anlamı doğrulayıcı değil, onaylayan kişi denetler.

## Çalışma modları

| Mod | Ne zaman | Arayüzde |
|---|---|---|
| `canli` | Sunucuda API anahtarı var ve istek doğru `X-Demo-Key` taşıyor | canlı |
| `kayit` | Aynı istem için gerçek bir canlı koşunun kaydı var | kayıttan |
| `kural` | Diğer bütün durumlar | dil modeli yok |

Canlı koşu süre sınırına, hız sınırına, rete ya da ağ hatasına takılırsa aynı koşu `kayit` ya da `kural` moduyla sürer. Geçiş `fallback` olayıyla bildirilir.

## Belge arama (BelgeBul)

Dört resmî belge indekslidir: Karabük Çevre Durum Raporu 2023, Karabük İl Sıfır Atık Yönetim Sistemi Planı, YİDEP Yönetmeliği ve Yerel Sera Gazı Envanteri Kılavuzu. Toplam 340 parça. Yöntem BM25'tir; kelimeler Türkçe küçük harfe çevrilir, aksanlar sadeleşir ve ilk beş harf alınır.

**Ölçüm (21 soru):** doğru sayfa ilk 3 sonuçta 18 kez (Recall@3 = %85,7), ilk sonuçta 17 kez (%81,0). Beş harfe kırpma olmadan ilk sonuçta 15 kez.

Soruları geliştirici, belgeleri okuyarak yazdı; bağımsız bir soru kümesi değildir. Ayarlar sonuçlara bakılarak değiştirilmedi. Kaçan üç soru: ildeki düzenli depolama tesisi sayısı, eylem planı olan belediye, büyükşehir olmayan illerde planı hazırlayan kurum.

Sayfa numarası PDF sayfasıdır, belgenin altında basılı numara değildir. Yönetmelik web metni olduğu için sayfası yoktur; pasaj madde numarasıyla başlar. Çizelge olarak gömülü görseller aranamaz. Kişi adları ve iletişim bilgileri indekse alınmadı.

## Sınırlar

- Canlı yol, gerçek SDK ile ama **sahte bir ağ katmanına** karşı test edildi. Gerçek Claude API'siyle sonuç bu kartın yazıldığı anda ölçülmedi.
- Koşular bellekte tutulur; sunucu yeniden başlayınca silinir. En çok 200 koşu saklanır.
- Uydu değerleri anlık taramadır, yıllık envanter değildir. Müdahale maliyet ve etkileri varsayımdır.
- İstemdeki talimatlar rakamları değiştiremez: bütçe dışındaki istem rakamları kaynak sayılmaz.
