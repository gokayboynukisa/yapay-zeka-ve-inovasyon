import { createContext, useContext, useId, useRef, useState, type KeyboardEvent } from "react";
import type { VerifyIssue, VerifyResult, WorkOrder } from "../contracts";
import { GUVEN, sayi, tarih, yaz } from "../bicim";
import { coz, itirazBul, parcala, rakamYaz, type Yer } from "../rakam";
import { Metin } from "./Ortak";

// Formda bu sırayla yazılır; ilk ANA_TOPLAM tanesi açık, kalanı katlı durur.
const TOPLAM: Record<string, string> = {
  cost_tl: "Yatırım",
  budget_tl: "Bütçe",
  captured_t_h: "Ek yakalanan metan",
  energy_net_mwh: "Net elektrik",
  co2e_t: "Önlenebilecek salım (varsayım)",
  cash_ptf_tl: "Yıllık nakit, PTF",
  payback_ptf_years: "Geri ödeme, PTF",
  used_mw: "Doldurulan motor gücü",
  gross_tl: "Brüt gelir, PTF",
  net_tl: "Motor işletme gideri sonrası, PTF",
  collection_opex_tl: "Toplama işletme gideri",
  cash_yekdem_tl: "Yıllık nakit, YEKDEM",
  payback_yekdem_years: "Geri ödeme, YEKDEM",
  energy_gross_mwh: "Brüt elektrik",
  idle_mw: "Boş motor gücü",
};
const ANA_TOPLAM = 8;

interface Duzen {
  sonuc: VerifyResult | null;
  degistir: (yer: Yer, sira: number, yeni: string) => void;
}
const DuzenBaglami = createContext<Duzen>({ sonuc: null, degistir: () => {} });

/** Sunucu tablo rakamını 5000000.0 diye yazar; ekranda 5.000.000 görünür. */
const sayiGoster = (n: string) => (/^-?\d+\.\d+$/.test(n) ? Number(n).toLocaleString("tr-TR") : n);

/** İtirazın okunur hali: sondaki teknik kaynak yolu iz panelinde zaten var, burada yazılmaz. */
const gerekceYaz = (s: VerifyIssue) => s.problem.replace(/\s*\([a-z]\w*:[^)]*\)/g, "");

/** Tıklanınca düzenlenen rakam. Doğrulayıcı itiraz ederse üstü kırmızı çizilir. */
function Rakam({ yazi, yer, sira, carpan = 1 }: { yazi: string; yer: Yer; sira?: number; carpan?: number }) {
  const { sonuc, degistir } = useContext(DuzenBaglami);
  const [acik, setAcik] = useState(false);
  const vazgec = useRef(false);
  const id = useId();
  const itiraz = sonuc && !sonuc.ok ? itirazBul(sonuc.issues, yer, yazi) : undefined;

  if (acik) {
    const bitir = (yeni: string) => {
      setAcik(false);
      const v = coz(yeni);
      if (!vazgec.current && yeni.trim() !== yazi && v !== null)
        degistir(yer, sira ?? 0, carpan === 1 ? yeni.trim() : String(v * carpan).replace(".", ","));
      vazgec.current = false;
    };
    const tus = (e: KeyboardEvent<HTMLInputElement>) => {
      if (e.key === "Enter") e.currentTarget.blur();
      if (e.key === "Escape") {
        vazgec.current = true;
        e.currentTarget.blur();
      }
    };
    return (
      <input
        className="rakam-giris"
        autoFocus
        inputMode="decimal"
        aria-label="Yeni rakam"
        defaultValue={yazi}
        size={Math.max(yazi.length, 4)}
        onFocus={(e) => e.currentTarget.select()}
        onBlur={(e) => bitir(e.currentTarget.value)}
        onKeyDown={tus}
      />
    );
  }
  return (
    <>
      <button
        type="button"
        className={itiraz ? "rakam rakam-ret" : "rakam"}
        aria-describedby={itiraz && sira === undefined ? id : undefined}
        title="Değiştirmek için tıklayın"
        onClick={() => setAcik(true)}
      >
        {yazi}
      </button>
      {itiraz && sira === undefined && <span id={id} className="itiraz"><Metin>{gerekceYaz(itiraz)}</Metin></span>}
    </>
  );
}

function Satir({ metin, yer }: { metin: string; yer: Yer }) {
  const { sonuc } = useContext(DuzenBaglami);
  const itirazlar = sonuc?.issues.filter((s) => s.where === yer) ?? [];
  return (
    <>
      {parcala(metin).map((p, i) =>
        p.tur === "rakam" ? <Rakam key={i} yazi={p.deger} yer={yer} sira={p.sira} /> : <Metin key={i}>{p.deger}</Metin>,
      )}
      {itirazlar.map((s, i) => (
        <span key={i} className="itiraz"><Metin>{gerekceYaz(s)}</Metin></span>
      ))}
    </>
  );
}

function Toplamlar({ adlar, wo }: { adlar: string[]; wo: WorkOrder }) {
  return (
    <dl className="toplamlar">
      {adlar.map((ad) => {
        const n = wo.toplamlar[ad];
        const y = yaz(n);
        return (
          <div key={ad}>
            <dt>{TOPLAM[ad] ?? ad}</dt>
            <dd>
              <Rakam yazi={y.sayi} carpan={y.carpan} yer={`toplamlar.${ad}`} /> <span><Metin>{y.birim}</Metin></span>
              {y.bant && <small className="toplam-bant">bant {y.bant}</small>}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function Denetim({ sonuc, bekliyor, hata, degisti }: { sonuc: VerifyResult | null; bekliyor: boolean; hata: string; degisti: boolean }) {
  if (bekliyor) return <p className="denetim">Doğrulayıcı bakıyor…</p>;
  if (hata) return <p className="denetim denetim-ret">Doğrulayıcıya ulaşılamadı. {hata}</p>;
  if (!sonuc)
    return <p className="denetim">Her rakam bir araç çıktısına bağlı. Birine dokunun, değiştirin; doğrulayıcı yeniden bakar.</p>;
  if (sonuc.ok)
    return <p className="denetim denetim-ok">Doğrulayıcı onayladı: {sonuc.checked} rakam denetlendi{degisti ? "" : ", hepsi kaynaklı"}.</p>;
  return (
    <div className="denetim denetim-ret">
      <p>Doğrulayıcı reddetti: {sonuc.issues.length} sorun.</p>
      <ul>
        {sonuc.issues.map((s, i) => (
          <li key={i}>
            {s.number && !s.problem.includes(s.number) && <b>{sayiGoster(s.number)}: </b>}
            <Metin>{gerekceYaz(s)}</Metin>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function IsEmriFormu({ asil, pdf, dogrula }: { asil: WorkOrder; pdf: string | null; dogrula: (wo: WorkOrder) => Promise<VerifyResult> }) {
  const [wo, setWo] = useState(asil);
  const [sonuc, setSonuc] = useState<VerifyResult | null>(null);
  const [bekliyor, setBekliyor] = useState(false);
  const [hata, setHata] = useState("");
  const istek = useRef(0);
  const kagit = useRef<HTMLDivElement>(null);
  const degisti = wo !== asil;
  const sira = Object.keys(TOPLAM);
  const yeri = (ad: string) => (sira.includes(ad) ? sira.indexOf(ad) : sira.length);
  const toplamAdlari = Object.keys(wo.toplamlar).sort((a, b) => yeri(a) - yeri(b));

  async function denetle(aday: WorkOrder) {
    const no = ++istek.current;
    setWo(aday);
    setBekliyor(true);
    setHata("");
    try {
      const r = await dogrula(aday);
      if (no === istek.current) setSonuc(r);
    } catch (h) {
      if (no === istek.current) {
        setSonuc(null);
        setHata((h as Error).message);
      }
    } finally {
      if (no === istek.current) setBekliyor(false);
    }
  }
  const degistir = (yer: Yer, sira: number, yeni: string) => {
    const aday = rakamYaz(wo, yer, sira, yeni);
    if (aday) void denetle(aday);
  };
  const geriAl = () => {
    istek.current++;
    setWo(asil);
    setSonuc(null);
    setHata("");
    setBekliyor(false);
  };

  return (
    <DuzenBaglami.Provider value={{ sonuc, degistir }}>
      <div className="form-arac">
        <button type="button" className="dugme" onClick={() => kagit.current?.querySelector<HTMLButtonElement>(".rakam")?.click()}>
          Rakamı boz
        </button>
        {degisti && <button type="button" className="dugme" onClick={geriAl}>Aslına dön</button>}
        {pdf && <a className="dugme" href={pdf} target="_blank" rel="noreferrer">PDF indir</a>}
      </div>
      <div role="status" aria-live="polite">
        <Denetim sonuc={sonuc} bekliyor={bekliyor} hata={hata} degisti={degisti} />
      </div>
      <article className="kagit" ref={kagit} aria-label="İş emri taslağı">
        <header className="kagit-ust">
          <div>
            <p className="kagit-tur">{wo.tip === "olcum" ? "Ölçüm iş emri" : "Yakalama iş emri"}</p>
            <h3><Satir metin={wo.baslik} yer="baslik" /></h3>
          </div>
          <p className="damga">TASLAK</p>
        </header>
        <dl className="kunye">
          <div><dt>Saha</dt><dd>{wo.saha}</dd></div>
          <div><dt>Tarih</dt><dd>{wo.tarih ? tarih(wo.tarih) : "veri yok"}</dd></div>
          <div><dt>Güven</dt><dd>{GUVEN[wo.guven]}</dd></div>
          <div><dt>Durum</dt><dd>{wo.durum}</dd></div>
        </dl>
        <h4>Özet</h4>
        <p className="kagit-ozet"><Satir metin={wo.ozet.text} yer="ozet" /></p>
        {wo.gerekce.length > 0 && (
          <>
            <h4>Gerekçe</h4>
            <ol>{wo.gerekce.map((g, i) => <li key={i}><Satir metin={g.text} yer={`gerekce[${i}]`} /></li>)}</ol>
          </>
        )}
        {wo.kalemler.length > 0 && (
          <>
            <h4>Yapılacak işler</h4>
            <div className="tablo-kap" tabIndex={0} role="region" aria-label="İş kalemleri">
              <table className="kalemler">
                <thead><tr><th scope="col">İş</th><th scope="col">Miktar</th><th scope="col">Bedel, TL</th><th scope="col">Ek metan, t/saat</th></tr></thead>
                <tbody>
                  {wo.kalemler.map((k, i) => (
                    <tr key={`${k.code}-${i}`}>
                      <th scope="row">{k.name}{k.assumption && <small> varsayım</small>}</th>
                      <td>{k.quantity}</td>
                      <td><Rakam yazi={sayi(k.cost_tl)} yer={`kalemler[${i}].cost_tl`} /></td>
                      <td><Rakam yazi={sayi(k.captured_t_h, 2)} yer={`kalemler[${i}].captured_t_h`} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        {toplamAdlari.length > 0 && (
          <>
            <h4>Toplam</h4>
            <Toplamlar adlar={toplamAdlari.slice(0, ANA_TOPLAM)} wo={wo} />
            {toplamAdlari.length > ANA_TOPLAM && (
              <details className="notlar">
                <summary>Diğer toplamlar ({toplamAdlari.length - ANA_TOPLAM})</summary>
                <Toplamlar adlar={toplamAdlari.slice(ANA_TOPLAM)} wo={wo} />
              </details>
            )}
          </>
        )}
        {wo.olcum_adimlari.length > 0 && (
          <>
            <h4>Ölçüm adımları</h4>
            <ol>{wo.olcum_adimlari.map((a, i) => <li key={i}><Satir metin={a} yer={`olcum_adimlari[${i}]`} /></li>)}</ol>
          </>
        )}
        {wo.uyarilar.length > 0 && (
          <>
            <h4>Uyarılar</h4>
            <ul>{wo.uyarilar.map((u, i) => <li key={i}><Satir metin={u} yer={`uyarilar[${i}]`} /></li>)}</ul>
          </>
        )}
        <footer className="imza">
          <div>Hazırlayan<span>SIFIR KAÇAK, yazılım taslağı</span></div>
          <div>Onaylayan<span>Yetkili adı, tarih, imza</span></div>
        </footer>
      </article>
    </DuzenBaglami.Provider>
  );
}
