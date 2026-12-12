import type { Plume } from "../contracts";
import type { Kaynak } from "../api";
import { sayi, tarih, VERI_YOK } from "../bicim";
import { useVeri } from "../useVeri";
import { Yukle } from "./Ortak";

interface ModelSatiri {
  name: string;
  mdape: number | null;
  mdape_ci95?: [number, number];
  within30: number | null;
  spearman: number | null;
  n: number | null;
}

const MODEL: Record<string, string> = {
  "Model 0": "yayımlanmış fizik formülü, ayar yok",
  "Model A": "tek katsayı öğrenir",
  "Model B": "dört özellikli Ridge regresyonu",
};

type Grup = "models" | "models_own_mask" | "models_provider_mask" | "external_test";

function modelleriOku(v: unknown, grup: Grup): ModelSatiri[] {
  const m = (v as Partial<Record<Grup, unknown>> | null)?.[grup];
  return Array.isArray(m) ? (m as ModelSatiri[]) : [];
}

/** "54 tüyde %2,5 / %3,5 / %6,7" */
function sapmaOzeti(m: ModelSatiri[]): string {
  return `${m[0].n ?? VERI_YOK} tüyde ${m.map((x) => yuzde(x.mdape)).join(" / ")}`;
}

const yuzde = (v: number | null) => (v == null ? VERI_YOK : `%${sayi(v, 1)}`);

function Karsilastirma({ tuyler }: { tuyler: Plume[] }) {
  const ust = Math.max(...tuyler.flatMap((t) => [(t.emission_kg_h ?? 0) + (t.uncertainty_kg_h ?? 0), t.own_high ?? 0, t.own_estimate_kg_h ?? 0])) * 1.04;
  const yer = (v: number) => `${Math.max(0, Math.min(100, (v / ust) * 100))}%`;
  const Iz = ({ sinif, deger, alt, usts }: { sinif: string; deger: number | null; alt: number | null; usts: number | null }) =>
    deger === null ? null : (
      <div className={`olcum ${sinif}`}>
        {alt !== null && usts !== null && <i className="olcum-bant" style={{ left: yer(alt), width: `calc(${yer(usts)} - ${yer(alt)})` }} />}
        <i className="olcum-nokta" style={{ left: yer(deger) }} />
      </div>
    );
  return (
    <ul className="olcumler">
      {tuyler.map((t) => {
        const u = t.uncertainty_kg_h;
        const e = t.emission_kg_h;
        return (
          <li key={t.id}>
            <p className="olcum-ad"><b>{tarih(t.date, true)}</b> {t.platform}</p>
            <div className="olcum-alan" aria-hidden="true">
              <Iz sinif="olcum-saglayici" deger={e} alt={e !== null && u !== null ? e - u : null} usts={e !== null && u !== null ? e + u : null} />
              <Iz sinif="olcum-bizim" deger={t.own_estimate_kg_h} alt={t.own_low} usts={t.own_high} />
            </div>
            <p className="olcum-sayi">
              <span><i className="im im-olculen im-yuvarlak" /> {e === null ? VERI_YOK : sayi(e)}{u !== null && <small> ± {sayi(u)}</small>}</span>
              <span>
                <i className="im im-bizim" /> {t.own_estimate_kg_h === null ? VERI_YOK : sayi(t.own_estimate_kg_h)}
                {t.own_low !== null && t.own_high !== null && <small> ({sayi(t.own_low)}–{sayi(t.own_high)})</small>}
              </span>
            </p>
          </li>
        );
      })}
    </ul>
  );
}

interface Sinav {
  mdape: number;
  mdape_ci95: [number, number];
  within30: number;
  no_mask: number;
  n: number;
}

interface Ag {
  training: { real_weak_labels: number; plumes: number; backgrounds: number };
  turkey_test: { threshold: Sinav; network: Sinav; n_sites: number };
  plumes: Record<string, { q_kg_h: number; date: string }>;
}

function IkinciGorus({ ag, tuyler }: { ag: Ag; tuyler: Plume[] }) {
  const { threshold, network, n_sites } = ag.turkey_test;
  const seymen = tuyler.filter((t) => ag.plumes[t.id] && t.emission_kg_h !== null);
  return (
    <>
      <h3>İkinci görüş: kendi ince ayar yaptığımız derin ağ</h3>
      <p>
        ImageNet ön eğitimli bir ResNet-18 U-Net'i, dünyadan {sayi(ag.training.real_weak_labels)} gerçek uydu görüntüsü ve{" "}
        {sayi(ag.training.plumes)} tüyle ince ayarladık. Türkiye'deki hiçbir görüntü eğitime girmedi.
      </p>
      <div className="tablo-kap" tabIndex={0} role="region" aria-label="Eşik yöntemi ve derin ağ">
        <table className="modeller">
          <thead>
            <tr>
              <th scope="col">Türkiye sınavı, {sayi(network.n)} görüntü, {sayi(n_sites)} saha</th>
              <th scope="col">Ortanca sapma, %95 aralık</th>
              <th scope="col">±%30 içinde</th>
              <th scope="col">Tüyü hiç bulamadığı</th>
            </tr>
          </thead>
          <tbody>
            {([["Eşik yöntemi", "üründe ana ölçüm", threshold], ["Derin ağ", "ikinci görüş", network]] as const).map(([ad, rol, s]) => (
              <tr key={ad}>
                <th scope="row">{ad}<small>{rol}</small></th>
                <td>{yuzde(s.mdape)}<small>{sayi(s.mdape_ci95[0], 1)}–{sayi(s.mdape_ci95[1], 1)}</small></td>
                <td>{yuzde(s.within30)}</td>
                <td>{sayi(s.no_mask)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="soluk kucuk">
        <p>
          Ağ tüyü her görüntüde buldu, ama ortanca sapması daha yüksek. Sonucu görmeden koyduğumuz kuralı geçemediği için ana ölçüm eşik
          yöntemi olarak kaldı; ağı, iki yöntemin ayrıştığı görüntüleri yakalamak için kullanıyoruz. Burada iki yöntem de sabit ayarla
          yarıştı; eşik yönteminin değeri bu yüzden üstteki tablodan biraz farklı.
        </p>
        {seymen.length > 0 && (
          <p>
            Bu sahada ağın bulduğu, kg/saat:{" "}
            {seymen.map((t) => `${tarih(t.date, true)} ${sayi(ag.plumes[t.id].q_kg_h)} (Carbon Mapper ${sayi(t.emission_kg_h!)})`).join(" · ")}
          </p>
        )}
      </div>
    </>
  );
}

export function TuyOlcer({ tuyler, api }: { tuyler: Plume[]; api: Kaynak }) {
  const [veri, tekrar] = useVeri(() => api.tuyolcer(), "tuyolcer");
  const nicel = tuyler.filter((t) => t.emission_kg_h !== null);
  return (
    <section className="bolum" aria-labelledby="tuyolcer-baslik">
      <h2 id="tuyolcer-baslik">TüyÖlçer: uydunun rakamını yeniden hesapladık</h2>
      <p className="bolum-giris">
        Sağlayıcının açık rasterinden aynı tüyün debisini kendi kodumuzla hesaplıyoruz. Bu bağımsız bir ölçüm değil, denetlenebilir bir yeniden hesaptır.
      </p>
      <ul className="lejant">
        <li><i className="im im-olculen im-yuvarlak" /> Carbon Mapper, belirsizliğiyle</li>
        <li><i className="im im-bizim" /> TüyÖlçer, bandıyla</li>
        <li>birim: kg metan/saat</li>
      </ul>
      {nicel.length > 0 ? <Karsilastirma tuyler={nicel} /> : <p className="durum-notu">Tüy ölçümü: {VERI_YOK}.</p>}
      <h3>Üç model, aynı sınav</h3>
      <Yukle veri={veri} tekrar={tekrar} ad="Model tablosu">
        {(v) => {
          const kendi = modelleriOku(v, "models_own_mask");
          const modeller = kendi.length > 0 ? kendi : modelleriOku(v, "models");
          const hazirMaske = modelleriOku(v, "models_provider_mask");
          const disSinama = modelleriOku(v, "external_test");
          if (modeller.length === 0) return <p className="durum-notu">Model karşılaştırması: {VERI_YOK}.</p>;
          const ag = (v as { network?: Ag | null }).network;
          return (
            <>
            <div className="tablo-kap" tabIndex={0} role="region" aria-label="Model karşılaştırması">
              <table className="modeller">
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col">Ortanca sapma, %95 aralık</th>
                    <th scope="col">±%30 içinde</th>
                    <th scope="col">Sıra uyumu (Spearman)</th>
                    <th scope="col">Tüy sayısı</th>
                  </tr>
                </thead>
                <tbody>
                  {modeller.map((m) => (
                    <tr key={m.name}>
                      <th scope="row">{m.name}<small>{MODEL[m.name]}</small></th>
                      <td>{yuzde(m.mdape)}{m.mdape_ci95 && <small>{sayi(m.mdape_ci95[0], 1)}–{sayi(m.mdape_ci95[1], 1)}</small>}</td>
                      <td>{yuzde(m.within30)}</td>
                      <td>{m.spearman == null ? VERI_YOK : sayi(m.spearman, 3)}</td>
                      <td>{m.n == null ? VERI_YOK : sayi(m.n)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="soluk kucuk">
                <p>
                  Sapma, Carbon Mapper değerine göredir; sahalar eğitim ve sınavda ayrı tutulur. Aralıklar örtüşüyor: öğrenme, yayımlanmış
                  fiziğin üzerine az şey ekliyor.
                </p>
                {kendi.length > 0 && <p>Bu tablo, sınırını kendimiz çizdiğimiz tüyleri gösterir; asıl sınama budur.</p>}
                {hazirMaske.length > 0 && <p>Sınırı hazır gelen {sapmaOzeti(hazirMaske)} (yalnızca aritmetiği doğrular).</p>}
                {disSinama.length > 0 && <p>Türkiye dışındaki {sapmaOzeti(disSinama)} (dış sınama; çoğunun sınırı hazır).</p>}
              </div>
            </div>
            {ag && <IkinciGorus ag={ag} tuyler={tuyler} />}
            </>
          );
        }}
      </Yukle>
    </section>
  );
}
