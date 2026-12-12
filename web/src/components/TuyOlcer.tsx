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
          return (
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
          );
        }}
      </Yukle>
    </section>
  );
}
