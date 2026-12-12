import type { YearPoint } from "../contracts";
import { sayi, VERI_YOK } from "../bicim";

const REFERANS_YILI = 2023;
const gwh = (mwh: number) => sayi(mwh / 1000, 1);

/** Sütun: sayacın ölçtüğü brüt üretim. Sarı: 2023 düzeyine göre eksik kalan üretim. */
export function UretimGrafigi({ yillar }: { yillar: YearPoint[] }) {
  if (yillar.length === 0) return <p className="durum-notu">Üretim serisi: {VERI_YOK}.</p>;
  const referans = yillar.find((y) => y.year === REFERANS_YILI)?.gross_mwh ?? null;
  const ust = Math.max(...yillar.map((y) => y.gross_mwh)) * 1.14;
  const oran = (v: number) => `${(v / ust) * 100}%`;
  return (
    <figure className="grafik">
      <figcaption>
        <h3>Motor gücü arttı, üretim düştü</h3>
        <p>Brüt elektrik üretimi, GWh/yıl. Beklenen düzey: 2023 üretimi (varsayım).</p>
        <ul className="lejant">
          <li><i className="im im-olculen" /> sayacın ölçtüğü</li>
          <li><i className="im im-eksik" /> 2023 düzeyine göre eksik</li>
        </ul>
      </figcaption>
      <div className="grafik-alan" aria-hidden="true">
        {referans !== null && (
          <div className="grafik-ref" style={{ bottom: oran(referans) }}>
            <span>beklenen {gwh(referans)}</span>
          </div>
        )}
        {yillar.map((y) => {
          const eksik = referans !== null && y.year > REFERANS_YILI ? Math.max(referans - y.gross_mwh, 0) : 0;
          return (
            <div key={y.year} className="sutun" title={`${y.year}: ${gwh(y.gross_mwh)} GWh brüt`}>
              {eksik > 0 && (
                <div className="sutun-eksik" style={{ height: oran(eksik), bottom: oran(y.gross_mwh) }}>
                  <span>−{gwh(eksik)}</span>
                </div>
              )}
              <div className="sutun-olculen" style={{ height: oran(y.gross_mwh) }}>
                <span>{gwh(y.gross_mwh)}</span>
              </div>
            </div>
          );
        })}
      </div>
      <table className="grafik-tablo">
        <thead>
          <tr>
            <th scope="row">Yıl</th>
            {yillar.map((y) => <th key={y.year} scope="col">{y.year}</th>)}
          </tr>
        </thead>
        <tbody>
          <tr className="gizli">
            <th scope="row">Brüt GWh</th>
            {yillar.map((y) => <td key={y.year}>{gwh(y.gross_mwh)}</td>)}
          </tr>
          <tr>
            <th scope="row">Net GWh</th>
            {yillar.map((y) => <td key={y.year}>{y.net_mwh == null ? "–" : gwh(y.net_mwh)}</td>)}
          </tr>
          <tr>
            <th scope="row">Motor MW</th>
            {yillar.map((y) => <td key={y.year}>{y.capacity_mw == null ? "–" : sayi(y.capacity_mw, 1)}</td>)}
          </tr>
        </tbody>
      </table>
      <p className="soluk kucuk">– : veri yok</p>
    </figure>
  );
}
