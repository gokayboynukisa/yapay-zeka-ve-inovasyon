import type { Kaynak } from "../api";
import { sayi, VERI_YOK } from "../bicim";
import { useVeri } from "../useVeri";
import { DisBag, Metin, Yukle } from "./Ortak";

interface Taslak {
  baslik: string;
  durum: string;
  yil: number | null;
  arac: string;
  satirlar: Record<string, string | number | null>[];
  toplam: { co2e_t_yil: number | null; co2e_t_yil_alt?: number; co2e_t_yil_ust?: number };
  uyarilar: string[];
  kaynaklar: string[];
}

// Resmî tablonun 21 sütunundan okunması gerekenler; tamamı CSV dosyasındadır.
const SUTUNLAR: [string, string][] = [
  ["Faaliyet", "Faaliyet"],
  ["Miktar", "Miktar"],
  ["Birim", "Birim"],
  ["EF CH4 (CO2e)", "Emisyon faktörü"],
  ["Toplam (ton CO2e)", "Toplam, t CO2e"],
  ["Veri Kalitesi", "Veri kalitesi"],
  ["Faaliyet Veri Kaynağı", "Veri kaynağı"],
];

const KALITE: Record<string, string> = { Y: "yüksek", O: "orta", D: "düşük" };

function hucre(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === "") return VERI_YOK;
  if (typeof v === "string") return v;
  return sayi(v, Number.isInteger(v) ? 0 : Math.abs(v) < 100 ? 3 : 1);
}

const bin = (v: number) => sayi(v / 1000);

function satirHucresi(sutun: string, v: string | number | null): string {
  if (sutun === "Veri Kalitesi") return KALITE[String(v)] ?? hucre(v);
  return sutun === "Toplam (ton CO2e)" && typeof v === "number" ? `${bin(v)} bin` : hucre(v);
}

/** Ekranda yuvarlak toplam ve bandı yazılır; tam değer CSV dosyasındadır. */
function toplamYaz(t?: Taslak["toplam"]): string {
  if (t?.co2e_t_yil == null) return VERI_YOK;
  const bant = t.co2e_t_yil_alt != null && t.co2e_t_yil_ust != null ? `, bant ${bin(t.co2e_t_yil_alt)}–${bin(t.co2e_t_yil_ust)} bin` : "";
  return `yaklaşık ${bin(t.co2e_t_yil)} bin${bant}`;
}

/** Yerel iklim planı (YİDEP) envanteri için taslak satır. */
export function Envanter({ sahaId, api, csv }: { sahaId: string; api: Kaynak; csv: string | null }) {
  const [veri, tekrar] = useVeri(() => api.envanter(sahaId) as Promise<Partial<Taslak>>, sahaId);
  return (
    <section className="bolum" aria-labelledby="envanter-baslik">
      <h2 id="envanter-baslik">Envantere girecek taslak satır</h2>
      <Yukle veri={veri} tekrar={tekrar} ad="Envanter satırı">
        {(t) =>
          !t.satirlar?.length ? (
            <p className="durum-notu">Envanter satırı: {VERI_YOK}.</p>
          ) : (
            <>
              <p className="bolum-giris">
                {t.baslik}, {t.yil ?? "yıl belirtilmemiş"}. {t.arac}. <b>{t.durum}</b>
              </p>
              <div className="tablo-kap" tabIndex={0} role="region" aria-label="Envanter satırları">
                <table className="envanter">
                  <thead>
                    <tr>{SUTUNLAR.map(([k, ad]) => <th key={k} scope="col"><Metin>{ad}</Metin></th>)}</tr>
                  </thead>
                  <tbody>
                    {t.satirlar.map((s, i) => (
                      <tr key={i}>
                        {SUTUNLAR.map(([k]) => (
                          <td key={k} className={typeof s[k] === "number" ? "sayisal" : undefined}><Metin>{satirHucresi(k, s[k])}</Metin></td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <th scope="row" colSpan={4}>Toplam</th>
                      <td className="sayisal">{toplamYaz(t.toplam)}</td>
                      <td colSpan={2} />
                    </tr>
                  </tfoot>
                </table>
              </div>
              {!!t.uyarilar?.length && <ul className="uyari-listesi">{t.uyarilar.map((u) => <li key={u}><Metin>{u}</Metin></li>)}</ul>}
              <p className="envanter-alt">
                {csv && <a className="dugme" href={csv}>CSV indir</a>}
                {t.kaynaklar?.map((k, i) => <DisBag key={k} href={k}>Kaynak {i + 1}</DisBag>)}
              </p>
            </>
          )
        }
      </Yukle>
    </section>
  );
}
