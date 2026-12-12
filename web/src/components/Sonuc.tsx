import { useState } from "react";
import type { LossResult, Num, SiteDetail } from "../contracts";
import type { Fiyat, FiyatTabani, Kaynak } from "../api";
import { duz, sayi, yaz } from "../bicim";
import { useVeri } from "../useVeri";
import { Deger, Metin, Yukle } from "./Ortak";
import { UretimGrafigi } from "./UretimGrafigi";

/** Üretilen metanın nereye gittiği: motor, atmosfer ve örtüde oksitlenen pay. */
function MetanDengesi({ r }: { r: Record<string, Num> }) {
  const { captured_t_h: motor, uncaptured_t_h: kacan, generated_t_h: toplam } = r;
  if (!motor || !kacan || !toplam) return null;
  const kalan = toplam.value - motor.value - kacan.value;
  const pay = (v: number) => `${Math.max((v / Math.max(toplam.value, motor.value + kacan.value)) * 100, 0)}%`;
  return (
    <figure className="denge">
      <figcaption>
        Sahada saatte yaklaşık <b>{duz({ ...toplam, unit: "ton" })}</b> metan oluşuyor
        {toplam.low != null && toplam.high != null && <span className="soluk"> (bant {yaz(toplam).bant}; hesap, uydu medyanı yıl boyunca sürerse: varsayım)</span>}
      </figcaption>
      <div className="denge-serit">
        <div className="denge-motor" style={{ width: pay(motor.value) }}>
          <b>{yaz(motor).sayi}</b> motora girdi
        </div>
        <div className="denge-kacan" style={{ width: pay(kacan.value) }}>
          <b>{yaz(kacan).sayi}</b> toplanamadı
        </div>
        {kalan / toplam.value > 0.02 && <div className="denge-kalan" style={{ width: pay(kalan) }} title={`Örtüde oksitlenen pay (hesap): ${sayi(kalan, 2)} t/saat`} />}
      </div>
      <p className="denge-not">
        Birim: ton metan/saat. Motora giren bant {yaz(motor).bant ?? "veri yok"}, toplanamayan bant {yaz(kacan).bant ?? "veri yok"}.
        {kalan / toplam.value > 0.02 && " Uçtaki dar dilim, örtü toprağında oksitlenen pay (hesap)."}
      </p>
    </figure>
  );
}

const TABAN: Record<FiyatTabani, { ad: string; aciklama: string }> = {
  ptf: { ad: "PTF", aciklama: "piyasa takas fiyatı" },
  yekdem: { ad: "YEKDEM", aciklama: "YEKDEM satış fiyatı" },
};

function CanliFiyat({ f }: { f: Fiyat }) {
  if (!f.frozen) return null;
  return (
    <p className="fiyat-notu">
      Hesapta donmuş PTF kullanılır: <b>{sayi(f.frozen.value, 2)} TL/MWh</b>.{" "}
      {f.live ? (
        <>
          Şu anki PTF{f.live_hour ? ` (${f.live_hour})` : ""}: <b>{sayi(f.live.value, 2)} TL/MWh</b>
          {f.stale ? ", son alınan değer" : ""}.
        </>
      ) : (
        "Canlı PTF: veri yok."
      )}
    </p>
  );
}

function Acik({ k, taban, onTaban, fiyat }: { k: LossResult; taban: FiyatTabani; onTaban: (t: FiyatTabani) => void; fiyat: Fiyat | null }) {
  const r = k.results;
  const net = yaz(r.net_tl);
  return (
    <div className="acik">
      <div className="acik-ust">
        <h3>Yılda kaçan net gelir</h3>
        <div className="secici" role="group" aria-label="Fiyat tabanı">
          {(Object.keys(TABAN) as FiyatTabani[]).map((t) => (
            <button key={t} type="button" aria-pressed={t === taban} title={TABAN[t].aciklama} onClick={() => onTaban(t)}>
              {TABAN[t].ad}
            </button>
          ))}
        </div>
      </div>
      <p className="acik-ana" aria-live="polite">
        <span className="acik-sayi">{net.sayi}</span> <span className="acik-birim">{net.birim}</span>
      </p>
      <p className="acik-senaryo">
        2023 üretimine dönüş senaryosu, {TABAN[taban].aciklama} ile, işletme gideri düşülmüş.
      </p>
      <dl className="acik-liste">
        <div>
          <dt>Brüt gelir</dt>
          <dd><Deger n={r.gross_tl} /></dd>
        </div>
        <div>
          <dt>Net elektrik</dt>
          <dd><Deger n={r.energy_net_mwh} /></dd>
        </div>
        <div>
          <dt>Önlenebilecek salım (varsayım)</dt>
          <dd><Deger n={r.co2e_t} /></dd>
        </div>
        <div>
          <dt>Mesken karşılığı</dt>
          <dd><Deger n={r.households} /></dd>
        </div>
      </dl>
      {fiyat && taban === "ptf" && <CanliFiyat f={fiyat} />}
      {k.notes[0] && <p className="acik-varsayim"><Metin>{k.notes[0]}</Metin></p>}
      {k.notes.length > 1 && (
        <details className="notlar">
          <summary>Diğer varsayımlar ({k.notes.length - 1})</summary>
          <ul>{k.notes.slice(1).map((n) => <li key={n}><Metin>{n}</Metin></li>)}</ul>
        </details>
      )}
    </div>
  );
}

/** Sonucu bant olan modelde bandın ortası yazılmaz; kimse o sayıyı hesaplamadı. */
function ModelDegeri({ n }: { n: Num }) {
  const y = yaz(n);
  return (
    <span className="deger">
      <span className="deger-sayi">{y.bant ?? y.sayi}</span>
      <span className="deger-birim"><Metin>{y.birim}</Metin></span>
    </span>
  );
}

function AcikYok({ detay }: { detay: SiteDetail }) {
  const konusan = detay.witnesses.filter((w) => w.status !== "eksik").length;
  const model = detay.witnesses.find((w) => w.key === "model");
  return (
    <div className="acik-yok">
      <p className="acik-yok-ana">TL açığı yazılmadı.</p>
      <p>
        {detay.witnesses.length} tanıktan {konusan} tanesi konuştu; para hesabı için en az 2 güvenilir tanık gerekir. Sistem rakam uydurmaz, önce ölçüm ister.
      </p>
      {model && model.details.length > 1 && (
        <>
          <h3>Tek tanık bile kendi içinde anlaşamıyor</h3>
          <ul className="model-dagilim">
            {model.details.map((d) => (
              <li key={d.id}>
                <ModelDegeri n={d} />
                <span>{d.source}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export function Sonuc({ detay, api }: { detay: SiteDetail; api: Kaynak }) {
  const [taban, setTaban] = useState<FiyatTabani>("ptf");
  const id = detay.summary.id;
  const olcum = detay.work_order_type === "olcum";
  const [kayip, tekrar] = useVeri<LossResult | null>(() => (olcum ? Promise.resolve(null) : api.kayip(id, taban)), `${id}|${taban}`);
  const [fiyat] = useVeri(() => api.fiyat(), "fiyat");
  return (
    <section className="bolum" aria-labelledby="sonuc-baslik">
      <h2 id="sonuc-baslik">{olcum ? "Sonuç: önce ölçüm" : "Sonuç: açığın bedeli"}</h2>
      <p className="bolum-giris">
        <Metin>{detay.verdict}</Metin>
      </p>
      {olcum ? (
        <AcikYok detay={detay} />
      ) : (
        <>
          <MetanDengesi r={detay.reconciliation} />
          <div className="sonuc-izgara">
            <Yukle veri={kayip} tekrar={tekrar} ad="Kayıp hesabı">
              {(k) => k && <Acik k={k} taban={taban} onTaban={setTaban} fiyat={fiyat.durum === "hazir" ? fiyat.veri : null} />}
            </Yukle>
            <UretimGrafigi yillar={detay.production} />
          </div>
        </>
      )}
    </section>
  );
}
