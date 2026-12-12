import { useEffect, useRef } from "react";
import type { Plume } from "../contracts";
import { sayi, tarih, VERI_YOK } from "../bicim";

/** Tarih seçici: her düğmenin çubuğu o günkü metan hızını gösterir. */
export function TuyTakvimi({ tuyler, secili, onSec }: { tuyler: Plume[]; secili: Plume; onSec: (id: string) => void }) {
  const ust = Math.max(...tuyler.map((t) => t.emission_kg_h ?? 0), 1);
  const kap = useRef<HTMLDivElement>(null);
  // Dar ekranda takvim yana kayar; seçili gün görünür başlasın.
  useEffect(() => {
    const dugme = kap.current?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (kap.current && dugme) kap.current.scrollLeft = dugme.offsetLeft - kap.current.clientWidth / 2;
  }, [secili.id]);
  return (
    <div ref={kap} className="takvim" role="group" aria-label="Uydu geçişi seç">
      {tuyler.map((t) => (
        <button
          key={t.id}
          type="button"
          aria-pressed={t.id === secili.id}
          aria-label={`${tarih(t.date)}, ${t.platform}, ${t.emission_kg_h === null ? "nicel değer yok" : `${sayi(t.emission_kg_h)} kg/saat`}`}
          onClick={() => onSec(t.id)}
        >
          <span className="takvim-cubuk">
            {t.emission_kg_h === null ? <i className="takvim-bos" /> : <i style={{ height: `${(t.emission_kg_h / ust) * 100}%` }} />}
          </span>
          <span className="takvim-tarih">{tarih(t.date, true).replace(/ \d{4}$/, "")}<br />{t.date.slice(0, 4)}</span>
        </button>
      ))}
    </div>
  );
}

export function TuyEtiketi({ t, saha }: { t: Plume; saha: string }) {
  return (
    <div className="tuy-etiketi" aria-live="polite">
      <h1>{saha}</h1>
      <p className="tuy-hiz">
        {t.emission_kg_h === null ? (
          <b>{VERI_YOK}</b>
        ) : (
          <>
            <b>{sayi(t.emission_kg_h)}</b> kg metan/saat
          </>
        )}
      </p>
      <p>
        {t.uncertainty_kg_h !== null && <>± {sayi(t.uncertainty_kg_h)} · </>}
        {tarih(t.date)} · {t.platform}
        {t.wind_ms !== null && <> · rüzgâr {sayi(t.wind_ms, 1)} m/sn</>}
      </p>
    </div>
  );
}
