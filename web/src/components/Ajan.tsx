import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { AgentRunCreated, SiteSummary, WorkOrder } from "../contracts";
import type { Kaynak, Saglik } from "../api";
import { isEmriCikar, izeEkle, type IzSatiri } from "../olaylar";
import { sayi } from "../bicim";
import { IsEmriFormu } from "./IsEmriFormu";
import { Metin } from "./Ortak";

const CUMLELER: Record<string, [string, string]> = {
  seymen: [
    "Seymen için 25 milyon TL bütçeyle en çok metanı hangi müdahale yakalar? İş emri taslağı yaz.",
    "Seymen'de kaçan metanın yıllık bedelini çıkar ve 60 milyon TL bütçeyle iş emri taslağı yaz.",
  ],
  karabuk: [
    "Karabük için 25 milyon TL bütçeyle iş emri taslağı yaz.",
    "Karabük'te metan kaçağı var mı? Kanıtı değerlendir ve yapılması gereken işi yaz.",
  ],
};

export const MOD: Record<AgentRunCreated["mode"], { ad: string; aciklama: string }> = {
  yerel: { ad: "kendi modelimiz", aciklama: "SifirKacak-4B canlı yazıyor" },
  canli: { ad: "canlı", aciklama: "Claude API" },
  kayit: { ad: "kayıttan", aciklama: "önceki gerçek bir koşunun tekrarı" },
  kural: { ad: "kural tabanlı", aciklama: "dil modeli yok, aynı araçlar sabit sırayla" },
};


function dilModeli(s: Saglik | null): string {
  if (!s) return "bilinmiyor";
  if (s.canli_yerel) return `${s.model} (canlı)`;
  if (s.yazilmis) return `${s.model} (metinler önceden yazıldı)`;
  return s.llm ? s.model : "bağlı değil";
}

const ANAHTAR_YERI = "sifir-kacak-demo-anahtari";

interface Kosu {
  durum: "bos" | "calisiyor" | "bitti" | "hata";
  mod: AgentRunCreated["mode"] | null;
  runId: string | null;
  iz: IzSatiri[];
  isEmri: WorkOrder | null;
  hata: string;
  /** Hata değil: istek bu sahayla ilgili olmadığı için yalnızca cevap verildi. */
  cevap: boolean;
  /** İş emrinin üstünde görünen, sorunun kendisine verilen cevap. */
  soruCevabi: string;
}
const BOS_KOSU: Kosu = { durum: "bos", mod: null, runId: null, iz: [], isEmri: null, hata: "", cevap: false, soruCevabi: "" };

/** Kendi modelimizin modunda ekrandaki metni kim, ne zaman yazdı? */
function kimYazdi(k: Kosu): string {
  const var_ = (alan: string) => k.iz.some((s) => (s.ham as Record<string, unknown> | null)?.[alan]);
  if (var_("hazir")) return "SifirKacak-4B bu metni önceden yazdı; hesap, rakamlar ve denetim şimdi yapıldı";
  if (k.cevap && !var_("modelden")) return "bu isteği modele gerek kalmadan kod yanıtladı";
  return k.durum === "calisiyor" ? MOD.yerel.aciklama : "SifirKacak-4B bu metni şimdi yazdı";
}

function SoruCevabi({ children }: { children: string }) {
  return (
    <section className="soru-cevabi" role="status">
      <h3>Sorunuzun cevabı</h3>
      <p><Metin>{children}</Metin></p>
    </section>
  );
}

function IzPaneli({ kosu }: { kosu: Kosu }) {
  if (kosu.durum === "bos")
    return <p className="iz-bos">Koşu başlayınca ajanın çağırdığı her araç, girdisi ve sonucuyla burada sırayla görünür.</p>;
  return (
    <ol className="iz" aria-live="polite" aria-label="Araç çağrıları">
      {kosu.iz.map((s) => (
        <li key={s.id} className={`iz-satir iz-${s.tur} ${s.bitti ? "" : "iz-suruyor"}`}>
          <span className="iz-zaman">{sayi(s.t, 2)} sn</span>
          <div>
            <p className="iz-baslik">{s.baslik}</p>
            {s.ayrinti && <p className="iz-ayrinti"><Metin>{s.ayrinti}</Metin></p>}
            {s.sonuc && <p className="iz-sonuc"><Metin>{s.sonuc}</Metin></p>}
            {s.sonuc !== undefined && (
              <details>
                <summary>Girdi ve çıktı</summary>
                <pre tabIndex={0}>{JSON.stringify(s.ham, null, 2)}</pre>
              </details>
            )}
          </div>
        </li>
      ))}
      {kosu.durum === "calisiyor" && <li className="iz-satir iz-bekliyor">Çalışıyor…</li>}
    </ol>
  );
}

export function Ajan({ saha, api, saglik }: { saha: SiteSummary; api: Kaynak; saglik: Saglik | null }) {
  const cumleler = CUMLELER[saha.id] ?? CUMLELER.seymen;
  const [istem, setIstem] = useState(cumleler[0]);
  const [kosu, setKosu] = useState<Kosu>(BOS_KOSU);
  const [anahtar, setAnahtar] = useState(() => sessionStorage.getItem(ANAHTAR_YERI) ?? "");
  const durdur = useRef<(() => void) | null>(null);
  const kosuNo = useRef(0);
  const sag = useRef<HTMLDivElement>(null);

  const birak = useCallback(() => {
    kosuNo.current++;
    durdur.current?.();
    durdur.current = null;
  }, []);
  useEffect(() => birak, [birak]);

  async function baslat(metin: string) {
    birak();
    const no = kosuNo.current;
    setKosu({ ...BOS_KOSU, durum: "calisiyor" });
    try {
      const { run_id, mode } = await api.kosuBaslat(metin, saha.id, anahtar);
      if (no !== kosuNo.current) return;
      setKosu((k) => ({ ...k, runId: run_id, mod: mode }));
      durdur.current = api.kosuIzle(
        run_id,
        (e) => {
          if (no !== kosuNo.current) return;
          setKosu((k) => {
            const isEmri = isEmriCikar(e) ?? k.isEmri;
            const yeniMod = e.data?.mode in MOD ? e.data.mode : k.mod;
            const durum = e.type === "done" ? (isEmri ? "bitti" : "hata") : k.durum;
            const hata = e.type === "error" ? String(e.data?.message ?? "") : e.type === "done" && !isEmri ? k.hata || "Koşu iş emri üretmeden bitti." : k.hata;
            return { ...k, isEmri, mod: yeniMod, durum, hata, cevap: k.cevap || !!e.data?.kapsam_disi, soruCevabi: e.type === "answer" ? String(e.data?.answer?.text ?? "") : k.soruCevabi, iz: izeEkle(k.iz, e) };
          });
        },
        () => no === kosuNo.current && setKosu((k) => (k.durum === "calisiyor" ? { ...k, durum: k.isEmri ? "bitti" : "hata", hata: "Bağlantı koptu." } : k)),
      );
    } catch (h) {
      if (no === kosuNo.current) setKosu((k) => ({ ...k, durum: "hata", hata: (h as Error).message }));
    }
  }

  const gonder = (e: FormEvent) => {
    e.preventDefault();
    if (istem.trim()) void baslat(istem.trim());
  };

  const mod = kosu.mod && { ...MOD[kosu.mod], ...(kosu.mod === "yerel" && { aciklama: kimYazdi(kosu) }) };
  return (
    <section className="bolum ajan" aria-labelledby="ajan-baslik">
      <div className="ajan-ust">
        <h2 id="ajan-baslik">Ajan iş emrini yazsın</h2>
        <p className="mod" data-mod={kosu.mod ?? "yok"}>
          {mod ? (
            <>Çalışma modu: <b>{mod.ad}</b> <span>({mod.aciklama})</span></>
          ) : (
            <>Dil modeli: <b>{dilModeli(saglik)}</b></>
          )}
        </p>
      </div>
      <div className="ajan-izgara">
        <div className="ajan-sol">
          <form onSubmit={gonder}>
            <label htmlFor="istem">Ajana görev ver</label>
            <textarea id="istem" rows={3} maxLength={600} value={istem} onChange={(e) => setIstem(e.target.value)} />
            <button type="submit" className="dugme dugme-ana" disabled={kosu.durum === "calisiyor" || !istem.trim()}>
              {kosu.durum === "calisiyor" ? "Çalışıyor…" : "Çalıştır"}
            </button>
          </form>
          <p className="hazir-baslik">Hazır cümleler</p>
          <ul className="hazir">
            {cumleler.map((c) => (
              <li key={c}>
                <button type="button" aria-pressed={istem === c} onClick={() => setIstem(c)}>{c}</button>
              </li>
            ))}
          </ul>
          <details className="anahtar">
            <summary>Dil modeli anahtarı</summary>
            <label htmlFor="anahtar">Sunum anahtarı (yalnızca bu sekmede tutulur)</label>
            <input
              id="anahtar"
              type="password"
              autoComplete="off"
              value={anahtar}
              onChange={(e) => {
                setAnahtar(e.target.value);
                sessionStorage.setItem(ANAHTAR_YERI, e.target.value);
              }}
            />
          </details>
          <h3>Araç çağrıları</h3>
          <IzPaneli kosu={kosu} />
          {kosu.isEmri && (
            <button type="button" className="dugme emre-git" onClick={() => sag.current?.scrollIntoView()}>
              İş emrine git
            </button>
          )}
          {kosu.durum === "hata" && !kosu.cevap && (
            <div className="durum-notu durum-hata" role="alert">
              <p>{kosu.hata || "Koşu tamamlanamadı."}</p>
              <button type="button" className="dugme" onClick={() => void baslat(istem.trim())}>Yeniden dene</button>
            </div>
          )}
        </div>
        <div className="ajan-sag" ref={sag}>
          {kosu.soruCevabi && <SoruCevabi>{kosu.soruCevabi}</SoruCevabi>}
          {kosu.isEmri && kosu.runId ? (
            <IsEmriFormu
              key={kosu.runId}
              asil={kosu.isEmri}
              pdf={api.pdfYolu(kosu.runId)}
              dogrula={(wo) => api.dogrula(kosu.runId!, wo)}
            />
          ) : (
            <div className="kagit kagit-bos">
              {kosu.cevap ? <SoruCevabi>{kosu.hata}</SoruCevabi> : <p>{kosu.durum === "calisiyor" ? "İş emri hazırlanıyor…" : "İş emri taslağı burada açılacak."}</p>}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
