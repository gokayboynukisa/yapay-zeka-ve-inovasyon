# Veri kaynakları ve lisansları

Bu klasördeki türetilmiş dosyaları `scripts/snapshot.py` üretir. Çekim zamanı ve rakam kartıyla karşılaştırma
`data/meta.json` içindedir. Kodun lisansı bu verileri kapsamaz; her veri kendi kaynağının koşullarına tabidir.

| Kaynak | Bu depoda nerede | Koşul | Atıf |
|---|---|---|---|
| [Carbon Mapper](https://data.carbonmapper.org) ([şartlar](https://carbonmapper.org/terms)) | `sites.json` (saha konumu, salım hızı, tespit ve gözlem günü), `plumes.json`, `plumes/*.png` | Ticari olmayan kullanım; atıf zorunlu; türetilen veri aynı koşullarla paylaşılır | Data by Carbon Mapper® |
| [Climate TRACE](https://climatetrace.org) v6 | `rakam_karti.json` (Seymen ve Karabük model değerleri) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Climate TRACE |
| [OpenStreetMap](https://www.openstreetmap.org/way/150290579) | `sites.json` (Seymen saha sınırı, Karabük harita noktası) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) | © OpenStreetMap katkıcıları |
| [İBB Açık Veri Portalı](https://data.ibb.gov.tr/dataset/ibb-mudurlukleri-enerji-uretim-bilgisi) | `rakam_karti.json` (Seymen brüt elektrik üretimi) | [İBB Açık Veri Lisansı](https://data.ibb.gov.tr/license) | İstanbul Büyükşehir Belediyesi |
| [EPİAŞ Şeffaflık Platformu](https://seffaflik.epias.com.tr) | `rakam_karti.json` (donmuş PTF günlük ortalaması) | Platformun kullanım koşulları | EPİAŞ Şeffaflık Platformu |

## Yapılan değişiklikler

- Carbon Mapper tüy görsellerinde siyah zemin şeffaf yapıldı; sahne görselleri yalnızca yeniden sıkıştırıldı.
- Carbon Mapper'ın salım değeri yayımlamadığı tüylerde değer boş bırakıldı, tahmin eklenmedi.
- Saha adları Carbon Mapper'dan gelmez; OpenStreetMap, Climate TRACE ve Nominatim kayıtlarıyla eşlendi.
- `emission_t_h`, Carbon Mapper'ın kalıcılık ağırlıklı kaynak değeridir. Anlık ölçümlerden türer, yıllık envanter değildir.

Ticari kullanım için uydu verisinin Carbon Mapper'dan ayrıca lisanslanması gerekir.
