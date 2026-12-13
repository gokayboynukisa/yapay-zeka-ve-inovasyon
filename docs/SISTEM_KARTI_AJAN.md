# Sistem kartı: iş emri ajanı ve doğrulayıcı

## Ne yapar

Kullanıcı tek cümle yazar ("2027 bütçesi 25 milyon TL, Seymen için iş emri hazırla"). Ajan sahanın üç tanığını okur, kaybı fiyatlar, bütçeye göre müdahale seçer ve Türkçe bir iş emri **taslağı** yazar. Tanık eksikse para hesabı yapmaz, ölçüm iş emri yazar.

Taslağı onaylayan her zaman yetkili kişidir. Sistem hiçbir işlemi kendiliğinden başlatmaz.

## Görev paylaşımı

| İş | Kim yapar |
|---|---|
| Türkçe metin; konusu açık olmayan isteği yorumlamak | Kendi modelimiz `SifirKacak-4B` (Qwen3-4B ince ayarı); yedeği Claude (`claude-opus-5-5`), sonra kural planı |
| Bütçeyi ve fiyat tabanını istekten okumak | Kod, `app/agent/istek.py`; belirsiz istekte model önerir, kod istekte geçtiğini denetler |
| İş emrinin türü (yakalama ya da ölçüm) | Sunucu, konuşan tanık sayısından |
| İsteğin konu dışı olduğu | Yerel modda kod (`app/agent/istek.py`); yalnızca konusu belirsiz istekte model karar verir |
| İsteğin soru mu, iş emri mi, geri çevrilecek mi olduğu | Kod, `app/agent/soru.py`. İş emri istenmeyen soruda iş emri yazılmaz; rakamı değiştirme ya da kuralı atlama isteği gerekçesiyle geri çevrilir |
| Soruyu cevaplamak | Kendi modelimizin modunda ve `CEVAP_GOREVI=1` iken önce model; kod cevabı denetler (`app/agent/cevap_denetimi.py`: biçim, rakam, yer tutucu, başka yapay zekâ adı, soruya uygunluk, İngilizce, yarım cümle, tekrar, çelişki, kanıt etiketiyle uyuşmayan ad, başka yerin adı). Geçmezse ya da model yoksa kod, `app/agent/soru.py`: cevap araç çıktılarından ve rakam kartındaki kaynaklı değerlerden derlenir. Ekranda cevabı kimin yazdığı ve modelin cevabı gösterilmediyse nedeni yazar. Claude soruya cevap yazmaz |
| Metan, TL ve tCO2e hesabı | `app/evidence.py`, `app/loss.py` |
| Müdahale seçimi | CP-SAT, `app/optimize.py` |
| Müdahale kalemleri, toplamlar, ölçüm adımları, uyarılar, güven | Sunucu, araç çıktılarından |
| Rakamların denetimi | `app/agent/verifier.py`, dil modeli yok |

## Araçlar

`saha_kaniti` · `kayip_fiyatla` · `mudahale_sec` · `olcum_planla` · `belge_ara` · `is_emri_gonder`

Koşu tek sahaya bağlıdır; saha kimliğini model değil sunucu verir. İstemde bütçe yazıyorsa araç istemde geçmeyen bir bütçeyle çalışmaz; kayıp, gelir ya da geçen yıl diye anılan tutar bütçe sayılmaz.

## Doğrulayıcı

Her iddia, rakamlarının kaynağını `{tool_call_id, json_path}` olarak taşır. Doğrulayıcı metindeki her sayıyı okur ve yalnızca o iddianın kaynaklarıyla karşılaştırır.

Reddettikleri:
- kaynağı olmayan ya da kaynağıyla uyuşmayan rakam (yazıldığı hassasiyetin yuvarlama payı kadar tolerans, en çok %5),
- uyumsuz birim, dönem ya da ölçek (`t/saat` yerine `t/yıl`, `TL/yıl` yerine `TL/ay`, `TL` yerine `dolar`, `milyon` yerine `milyar`); birim "5,11 (4,33–5,97) t/saat" yazımında ayracın arkasında da aranır,
- bandın ucunu merkez değer gibi yazmak,
- yazıyla yazılmış miktar ("beş milyon TL"),
- araç çıktılarında geçmeyen tarih ve iddianın kaynağında geçmeyen yıl,
- kaynaktan aynen aktarılan cümlede yeri değiştirilmiş rakam ("6 ölçüm" yerine "8 ölçüm"),
- optimizasyon çıktısından farklı kalem ve toplam,
- ölçüm iş emrinin herhangi bir yerinde para tutarı, değiştirilmiş iş emri tipi ya da "TASLAK" damgası,
- koşu bittikten sonra değiştirilen saha, tarih, güven, kalem ya da toplam listesi.

İlk ret sorun listesiyle modele döner. İkinci ret o modelin koşusunu bitirir ve sıradaki mod devreye girer.

**Ölçüm (12.12.2026):** Kural planının iş emri metnindeki her hane, öteki dokuz rakamla tek tek değiştirildi. Seymen'de 738 bozmanın 733'ü (%99,3), Karabük'te 378 bozmanın 374'ü (%98,9) reddedildi. Geçenlerin biri bütçenin 25 yerine 21 milyon TL yazılmasıdır (plan maliyeti 21,1 milyon TL); ötekiler yıl rakamıdır. Yeniden üretmek için: `pytest tests/test_agent.py -k bozma`.

**Yakalayamadıkları:**
- Serbest yazılmış bir cümlede, aynı iddianın kaynaklarındaki iki rakamın yer değiştirmesi (piyasa fiyatıyla 44,7 ile YEKDEM fiyatıyla 180,2). Bu yüzden istem ve kural planı iki fiyat tabanını ayrı iddialara yazar.
- Yılı, aynı iddianın kaynağında geçen başka bir yılla değiştirmek ("2023 üretimine dönüş" yerine "2025").
- Yılı yazılmamış tarih ("1 Ocak") ve rakamsız miktar ("milyonlarca lira").
- "varsayım" sözcüğünün silinmesi ya da "önlenebilir" yerine "önlendi" yazılması.
- Yuvarlama payı içindeki değişiklik (217.732 yerine 217.730; 21,1 yerine 21).
- Rakam içermeyen yanlış cümle. Anlamı doğrulayıcı değil, onaylayan kişi denetler.

## Çalışma modları

| Mod | Ne zaman | Arayüzde |
|---|---|---|
| `yerel` | Modelimiz bağlıysa metni o anda yazar; bağlı değilse ya da meşgulse aynı kanıta daha önce yazdığı metin (`data/yazilmis_metinler.json`) yeniden denetlenip kullanılır. Anahtar gerekmez, ekranda hangisi olduğu yazar | kendi modelimiz |
| `canli` | Yerel model yok ya da yazamadı; sunucuda API anahtarı var ve `X-Demo-Key` doğru | canlı |
| `kayit` | Aynı istem için gerçek bir dil modeli koşusunun kaydı var | kayıttan |
| `kural` | Diğer bütün durumlar | dil modeli yok |

Kural modu cümleyi yorumlamaz, yalnızca bütçeyi okur ve bunu ilk satırda söyler. Konu dışı ya da başka bir sahayı soran istekte iş emri yazmaz.

Sunum anahtarıyla saatte en çok 60 dil modeli koşusu yapılır; kota dolunca koşu `kayit` ya da `kural` moduyla sürer.

Sıra `yerel` → `canli` → `kayit` → `kural` biçimindedir. Bir mod süre sınırına, rete ya da ağ hatasına takılırsa aynı koşu sıradaki modla sürer; geçiş `fallback` olayıyla bildirilir. Konu dışı ve başka sahayı soran istekte yedeğe geçilmez, istek geri çevrilir.

Yerel modda model **rakam yazmaz**: `{K1}` gibi yer tutucu yazar, kod bunları araç çıktısındaki değerle doldurur ve kaynağını ekler. Üretim biçimi gramerle (GBNF) sınırlıdır; her satır, ekrana düşmeden önce kanıtla çelişki için de denetlenir.

## Belge arama (BelgeBul)

Dört resmî belge indekslidir: Karabük Çevre Durum Raporu 2023, Karabük İl Sıfır Atık Yönetim Sistemi Planı, YİDEP Yönetmeliği ve Yerel Sera Gazı Envanteri Kılavuzu. Toplam 340 parça. Yöntem BM25'tir; kelimeler Türkçe küçük harfe çevrilir, aksanlar sadeleşir ve ilk beş harf alınır.

**Ölçüm (21 soru):** doğru sayfa ilk 3 sonuçta 18 kez (Recall@3 = %85,7), ilk sonuçta 17 kez (%81,0). Beş harfe kırpma olmadan ilk sonuçta 15 kez.

Soruları geliştirici, belgeleri okuyarak yazdı; bağımsız bir soru kümesi değildir. Ayarlar sonuçlara bakılarak değiştirilmedi. Kaçan üç soru: ildeki düzenli depolama tesisi sayısı, eylem planı olan belediye, büyükşehir olmayan illerde planı hazırlayan kurum.

Sayfa numarası PDF sayfasıdır, belgenin altında basılı numara değildir. Yönetmelik web metni olduğu için sayfası yoktur; pasaj madde numarasıyla başlar. Çizelge olarak gömülü görseller aranamaz. Kişi adları ve iletişim bilgileri indekse alınmadı.

## Sınırlar

- Kendi modelimiz 400 soruluk testte yazmada %97,3, isteğin türünü bilmede %81,1 aldı; tür bu yüzden koda bırakıldı. Ekibin hazırladığı 40 istekte yazdığı 26 iş emrinin 26'sı ([sonuç](../egitim/dil/sonuclar/sinav_yerel.md)), salondaki insanlardan toplanan 13 cümlede 6'sının 6'sı ilk denemede geçti ([sonuç](../egitim/dil/sonuclar/sinav_salon.md)). Model, sorulan sorunun ayrıntısını iş emrinde yanıtlamaz: aynı kanıtla aynı iş emrini yazar. İkinci sürüm (SifirKacak-4B-v2) "soruyu cevapla" görevini öğrendi: 73 ürün sorusunun 48'inde (%66) cevabı tam doğru; zayıf yanı arada anlamsız ya da yanlış adlandırılmış bir cümle kurması. Bu yüzden cevabı kod denetler; denetim desen eşleştirmedir, her anlamsız cümleyi yakalamaz. Yazdığı cümlelerin %95'i eğitimdeki kalıplarla aynıdır.
- Claude yolu 12.12.2026'da gerçek Claude API'siyle, beklenen sonucu önceden yazılmış 20 istemle ölçüldü (`scripts/ajan_olc.py`). İlk tur 18/20: iki konu dışı isteğe iş emri yazıldı. Düzeltmeden sonra 20/20; iş emri beklenen 16 koşunun 12'sinde doğrulayıcı ilk denemede, 4'ünde tek düzeltmeyle kabul etti. İstemleri ekip yazdı; küme küçüktür ve bağımsız değildir. Birim testleri sahte ağ katmanı kullanır.
- Koşular bellekte tutulur; sunucu yeniden başlayınca silinir. En çok 200 koşu saklanır.
- Uydu değerleri anlık taramadır, yıllık envanter değildir. Müdahale maliyet ve etkileri varsayımdır.
- İstemdeki talimatlar rakamları değiştiremez: bütçe dışındaki istem rakamları kaynak sayılmaz.
