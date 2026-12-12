# Dil modeli sözleşmesi

Ürünün ana motoru, aşağıdaki ölçüt sağlanana kadar Claude API'dir. Bu klasör onun yerini alabilecek yerel modeli hazırlar: **`Qwen/Qwen3-4B` ince ayarı.**

| Konu | Qwen3-4B |
|---|---|
| Mimari | Qwen3ForCausalLM, yalnızca standart dikkat katmanları; özel çekirdek derlemesi gerekmez, Windows'ta çalışır |
| Erişim, lisans | kapısız, Apache-2.0 |
| Boyut | 8,0 GB (BF16); 4 bitte yaklaşık 2,5–3 GB |
| Eğitim donanımı | Windows dizüstü, RTX 5060 Laptop 8 GB, 32 GB RAM. nf4, bf16, gradient checkpointing, en çok 1.024 belirteç; tahmini 5–6 GB, ilk adımda ölçülür |
| Sohbet şablonu | Modelin kendi şablonu, düşünme kapalı (`enable_thinking=False`); eğitim, GGUF ve sunucu aynı şablonu kullanır |
| Çalışma anı | Q4_K_M ya da Q8_0 GGUF; sahnede dizüstü ekran kartında |

Betikler taban modeli yol olarak alır (`--taban <klasör ya da HF adı>`). Aynı mimarideki `BILGEM-AI/Bilge-9B-base` de denenebilir; kullanılırsa "Bilge ile geliştirilmiştir — https://bilge.gov.tr/license" yazılır ve TÜBİTAK onayı izlenimi verilmez.

İnce ayarlı modelin adı: `SifirKacak-4B`.

Ürüne girme ölçütü: test kümesinde yazma görevinin en az %90'ı doğrulayıcıdan ilk denemede geçer, yönlendirmede tür doğruluğu en az %95'tir ve bir iş emri sahne donanımında 20 saniyeyi geçmez.

Örnekler 1.024 belirteci geçmez.
Model **rakam yazmaz**. Rakamların yerine `{K1}` gibi yer tutucu yazar; kod bunları kanıt değeriyle doldurur, doğrulayıcı sonucu yine denetler.

Her örnek bir sohbettir: `{"messages":[{"role":"system"},{"role":"user"},{"role":"assistant"}], "gorev": "...", "kimlik": "..."}` (JSONL).
Sistem mesajı sabittir: `Sen SIFIR KAÇAK iş emri asistanısın. Yalnızca verilen kanıtları kullanır, rakam yazmaz, istenen biçimde yanıt verirsin.`

## Görev 1: yönlendir

Kullanıcı mesajı:

    GÖREV: yönlendir
    SAHA: Seymen | sayaç: var | uydu: var | model: var
    İSTEK: 2027 için 25 milyon lira ayırdık, en hızlı dönen işler hangileri?

Yanıt, tek satır JSON, anahtar sırası sabit:

    {"is":"yakalama","butce_tl":25000000,"fiyat":"ptf","belge_sorgusu":null}

- `is`: `yakalama` (en az 2 tanık var) · `olcum` (2'den az tanık var; istek TL istese bile) · `kapsam_disi` (konu çöp sahası metanı değil)
- `butce_tl`: istekte geçen bütçe, tam sayı; yoksa `null`
- `fiyat`: `ptf` (varsayılan) · `yekdem` (istek açıkça YEKDEM ya da sabit tarife diyorsa)
- `belge_sorgusu`: ölçüm işlerinde resmî belgede aranacak kısa Türkçe sorgu; diğerlerinde `null`

## Görev 2: iş emri yaz

Kullanıcı mesajı:

    GÖREV: iş emri yaz
    TÜR: yakalama
    SAHA: Seymen
    KANITLAR:
    K1 | uydu ölçümlerinin medyanı | 5,1 t CH₄/saat
    K2 | boştaki motor gücü | 19,0 MW

Yanıt:

    BAŞLIK: ...
    ÖZET: ...{K1}...
    GEREKÇE: ...
    GEREKÇE: ...

- 1 başlık, 1 özet (en çok 2 cümle), 2–5 gerekçe (her biri 1 cümle). Başlıkta yer tutucu yok.
- Yer tutucu birimi de içerir. Ek gelmeyecek biçimde kullanılır: "saatte {K1} metan" doğru, "{K1}'ye" yanlış.
- Yalnızca listedeki K numaraları kullanılır. Yanıtta hiçbir rakam bulunmaz.
- Ölçüm iş emrinde TL'den söz edilmez; eksik tanık açıkça söylenir.
- Uydu değeri yıllık envanter diye sunulmaz; kurum suçlanmaz.

## Görev 3: soruyu cevapla

İlk modelin bilmediği, ikinci eğitimle (`SifirKacak-4B-v2`) öğretilen görev. Kullanıcı mesajı:

    GÖREV: soruyu cevapla
    SAHA: Seymen | sayaç: var | uydu: var | model: var
    KANITLAR:
    K1 | uydu ölçümlerinin medyanı | 5,1 t CH₄/saat
    SORU: kaçak ne kadar

Kanıt satırları, aynı koşuda iş emri yazılırken gönderilenlerin tamamıdır. Yanıt tek satırdır:

    CEVAP: Uydu ölçümlerine göre havaya {K1} kaçıyor.

- En çok 3 cümle ve 60 sözcük; önce soruya doğrudan cevap verir.
- Rakam yazılmaz, değer yalnızca `{K1}` ile verilir ve yer tutucuya ek gelmez. Acil durumda numara yerine "acil çağrı hattı" denir.
- "yok" ya da "düşük güvenli" tanık sağlam gösterilmez; ölçüm sahasında para tutarı yazılmaz; veride olmayan bilgi için "elimdeki veride yok" denir.
- Çöp sahası olmayan yer, başka il ve konu dışı soru kibarca geri çevrilir ve ne sorulabileceği söylenir.

Ölçüt: biçim, rakam yok, geçerli K, kanıtla çelişmeme, doğrulayıcı ve sorunun niyetine uygun söz (`zorunlu` deseni); **altısı birden**.
Test: `test_cevap.jsonl` (256 soru, eğitimde geçmeyen söyleyiş ve sahalar) ve `test_cevap_urun.jsonl` (Seymen ve Karabük'ün gerçek kanıtıyla salon ve sınav cümleleri; yalnızca kurallarla puanlanır).

## Ölçütler (ince ayar öncesi ve sonrası, aynı test kümesi)

Yönlendirme: dört alanın tamamı doğru (%), alan bazında doğruluk.
Yazma: biçim geçerli (%), rakam sızıntısı yok (%), geçersiz K yok (%), tür kuralına uygun (%), **dördü birden ve doğrulayıcıdan geçti (%)**.
Test kümesi: `test_uretilen.jsonl` (eğitimde hiç geçmeyen kalıplar ve sahalar) ve `test_insan.jsonl` (ekip üyelerinin elle yazdığı istekler). İkisi ayrı raporlanır.
