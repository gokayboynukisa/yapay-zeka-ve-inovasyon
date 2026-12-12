import type { SiteSummary } from "../contracts";
import { sayi, VERI_YOK } from "../bicim";

/** Türkiye görünümü: uydunun gördüğü atık sahaları, büyükten küçüğe. */
export function Ulusal({ sahalar, onSec }: { sahalar: SiteSummary[]; onSec: (id: string) => void }) {
  const sirali = [...sahalar].sort((a, b) => (b.emission_t_h ?? -1) - (a.emission_t_h ?? -1));
  const ust = sirali[0]?.emission_t_h ?? 1;
  const tuylu = sahalar.filter((s) => (s.detections ?? 0) > 0).length;
  return (
    <section className="taniklar ulusal" aria-labelledby="ulusal-baslik">
      <h2 id="ulusal-baslik">Uydunun tüy gördüğü {tuylu} atık sahası{tuylu < sahalar.length && " ve Karabük"}</h2>
      <p className="hukum">Carbon Mapper kaynak ortalaması, tespit sıklığıyla ağırlıklı, t/saat. Yıllık envanter değildir. Seymen sayfasındaki değer ölçümlerin medyanıdır; buradaki ortalama, 25 Kasım 2025'teki yüksek ölçüm yüzünden daha büyüktür.</p>
      {sirali.length === 0 ? (
        <p className="durum-notu">Kaynak listesi: {VERI_YOK}.</p>
      ) : (
        <ol className="kaynak-listesi" tabIndex={0} aria-label="Kaynaklar">
          {sirali.map((s) => (
            <li key={s.id}>
              <div className="kaynak-ad">
                {s.has_detail ? (
                  <button type="button" onClick={() => onSec(s.id)}>{s.name}</button>
                ) : (
                  <span>{s.name}</span>
                )}
                <small>
                  {s.province}
                  {s.detections != null && s.observations != null && `${s.province ? " · " : ""}${s.observations} günün ${s.detections} tanesinde tüy`}
                </small>
              </div>
              <i className="kaynak-cubuk" style={{ width: `${((s.emission_t_h ?? 0) / ust) * 100}%` }} />
              <b>{s.emission_t_h == null ? VERI_YOK : sayi(s.emission_t_h, 2)}</b>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
