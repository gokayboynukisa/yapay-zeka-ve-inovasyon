import type { Num, SiteDetail, Witness } from "../contracts";
import { aralik, duz, sayi, tarih, VERI_YOK } from "../bicim";
import { Deger, DisBag, Metin } from "./Ortak";

const DURUM: Record<Witness["status"], string> = {
  ok: "ifade verdi",
  dusuk_guven: "zayıf ifade",
  eksik: "tanık yok",
};

/** Sayacın ve uydunun ölçtüğü şey farklıdır: biri motora giren, öbürü havaya çıkan gaz. */
const NE_OLCER: Record<Witness["key"], string> = {
  sayac: "motora giren gaz",
  uydu: "havaya çıkan gaz",
  model: "hesaplanan salım",
};

const BASLIK = ["Üç tanık da susuyor", "Üç tanıktan yalnızca biri konuştu", "Üç tanıktan ikisi konuştu", "Üç tanık da konuştu"];

const zaman = (s: string) => (/^\d{4}-\d{2}-\d{2}/.test(s) ? tarih(s, true) : s);

/** Tanığın tek bir değeri yoksa dayanaklarının en küçüğü ile en büyüğü yazılır. */
function Aralik({ sayilar }: { sayilar: Num[] }) {
  if (sayilar.length === 0) return <p className="tanik-deger">{VERI_YOK}</p>;
  const alt = Math.min(...sayilar.map((n) => n.low ?? n.value));
  const ust = Math.max(...sayilar.map((n) => n.high ?? n.value));
  return (
    <p className="tanik-deger">
      <span className="deger">
        <span className="deger-sayi deger-aralik">
          {sayi(alt)}–{sayi(ust)}
        </span>
        <span className="deger-birim">
          <Metin>{sayilar[0].unit}</Metin>
        </span>
      </span>
      <span className="tanik-ne">{sayilar.length} yöntem, ortak değer yok</span>
    </p>
  );
}

function Tanik({ t }: { t: Witness }) {
  return (
    <li className={`tanik tanik-${t.status}`} data-tanik={t.key}>
      <div className="tanik-ust">
        <h3>{t.title}</h3>
        <span className="tanik-durum">{DURUM[t.status]}</span>
      </div>
      {t.value ? (
        <p className="tanik-deger">
          <Deger n={t.value} />
          <span className="tanik-ne">{NE_OLCER[t.key]}</span>
        </p>
      ) : t.status === "eksik" ? (
        <p className="bos-koltuk">Boş koltuk</p>
      ) : (
        <Aralik sayilar={t.details} />
      )}
      <p className="tanik-ifade">
        <Metin>{t.statement}</Metin>
      </p>
      <div className="tanik-alt">
        {t.details.length > 0 && (
          <details>
            <summary>Dayanaklar ({t.details.length})</summary>
            <ul>
              {t.details.map((d) => (
                <li key={d.id}>
                  <b>
                    <Metin>{t.value ? duz(d) : aralik(d)}</Metin>
                  </b>{" "}
                  <Metin>{d.source}</Metin>
                </li>
              ))}
            </ul>
          </details>
        )}
        {t.source_url && (
          <p>
            <DisBag href={t.source_url}>Kaynağı aç</DisBag>
            {t.as_of && <> · {zaman(t.as_of)}</>}
          </p>
        )}
      </div>
    </li>
  );
}

export function Taniklar({ detay }: { detay: SiteDetail }) {
  const konusan = detay.witnesses.filter((w) => w.status !== "eksik").length;
  return (
    <section className="taniklar" aria-labelledby="taniklar-baslik">
      <h2 id="taniklar-baslik">{BASLIK[konusan]}</h2>
      <ol>
        {detay.witnesses.map((t) => (
          <Tanik key={t.key} t={t} />
        ))}
      </ol>
    </section>
  );
}
