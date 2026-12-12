import type { Num, SiteDetail, Witness } from "../contracts";
import { aralik, duz, sayi, tarih, VERI_YOK, yaz } from "../bicim";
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

/** Sayaç ile uydu ekranda aynı rakama yuvarlanıyorsa okuyan bunu teyit sanabilir. */
function tesadufNotu(taniklar: Witness[]): string {
  const deger = (key: Witness["key"]) => taniklar.find((t) => t.key === key)?.value;
  const [sayac, uydu] = [deger("sayac"), deger("uydu")];
  return sayac && uydu && duz(sayac) === duz(uydu)
    ? `Sayaçtaki ${yaz(sayac).sayi} ile aynı çıkması tesadüftür: biri yakalanan, öbürü kaçan gazdır.`
    : "";
}

function Tanik({ t, not }: { t: Witness; not: string }) {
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
      {not && <p className="tanik-not">{not}</p>}
    </li>
  );
}

export function Taniklar({ detay, onAjan }: { detay: SiteDetail; onAjan?: () => void }) {
  const konusan = detay.witnesses.filter((w) => w.status !== "eksik").length;
  const olcum = detay.work_order_type === "olcum";
  const not = tesadufNotu(detay.witnesses);
  return (
    <section className="taniklar" aria-labelledby="taniklar-baslik">
      <h2 id="taniklar-baslik">{BASLIK[konusan]}</h2>
      <div className="taniklar-giris">
        <p>
          {olcum
            ? "Para hesabı için iki güvenilir tanık gerekir. Sistem rakam uydurmaz, ajan ölçüm iş emri yazar."
            : "Sayaç, uydu ve model aynı sahayı anlatıyor. Sistem farkı fiyatlar, ajan iş emrini yazar."}
        </p>
        {onAjan && <button type="button" className="dugme dugme-ana" onClick={onAjan}>İş emrini yazdır ↓</button>}
      </div>
      <ol>
        {detay.witnesses.map((t) => (
          <Tanik key={t.key} t={t} not={t.key === "uydu" ? not : ""} />
        ))}
      </ol>
    </section>
  );
}
