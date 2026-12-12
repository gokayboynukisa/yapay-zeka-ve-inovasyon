import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { kaynak, ORNEK_VERI, type Kaynak, type Saglik } from "./api";
import { Ajan } from "./components/Ajan";
import { Altbilgi } from "./components/Altbilgi";
import { Envanter } from "./components/Envanter";
import { Yukle } from "./components/Ortak";
import { Sonuc } from "./components/Sonuc";
import { Taniklar } from "./components/Taniklar";
import { TuyEtiketi, TuyTakvimi } from "./components/TuyTakvimi";
import { TuyOlcer } from "./components/TuyOlcer";
import { Ulusal } from "./components/Ulusal";
import type { SiteDetail, SiteSummary } from "./contracts";
import { GORUNUMLER, useGorunum } from "./gorunum";
import { useVeri, type Veri } from "./useVeri";

const Harita = lazy(() => import("./components/Harita"));

const BOS_LISTE: SiteSummary[] = [];

function veriOr<T, Y>(v: Veri<T>, yedek: Y): T | Y {
  return v.durum === "hazir" ? v.veri : yedek;
}

function HaritaAlani({ sahalar, detay, onSahaSec }: { sahalar: SiteSummary[]; detay: SiteDetail | null; onSahaSec: (id: string) => void }) {
  const tuyler = useMemo(() => [...(detay?.plumes ?? [])].sort((a, b) => a.date.localeCompare(b.date)), [detay]);
  const [secim, setSecim] = useState<string | null>(null);
  const sonNicel = tuyler.findLast((t) => t.emission_kg_h !== null) ?? tuyler.at(-1) ?? null;
  const tuy = tuyler.find((t) => t.id === secim) ?? sonNicel;
  return (
    <div className="harita-alani">
      <Suspense fallback={<div className="harita" />}>
        <Harita sahalar={sahalar} saha={detay?.summary ?? null} poligon={detay?.polygon ?? null} tuy={tuy} onSahaSec={onSahaSec} />
      </Suspense>
      <p className="harita-atif">{tuy ? "Data by Carbon Mapper® · © OpenStreetMap katkıcıları" : "Natural Earth · Data by Carbon Mapper®"}</p>
      {detay && tuy && (
        <>
          <TuyEtiketi t={tuy} saha={detay.summary.name} />
          <TuyTakvimi tuyler={tuyler} secili={tuy} onSec={setSecim} />
        </>
      )}
      {detay && !tuy && (
        <div className="harita-notu">
          <h1>{detay.summary.name}</h1>
          <p>
            Bu sahada uydu tüyü yok.
            {detay.summary.observations != null && <> {detay.summary.observations} görüntüleme var.</>} Bu, kaçak olmadığı anlamına gelmez.
          </p>
        </div>
      )}
      {!detay && <p className="harita-notu">Dairenin alanı metan debisiyle orantılı; değeri açıklanmayan sahalar yalnızca listede. Kesikli daire: uydu baktı, tüy kaydı yok.</p>}
    </div>
  );
}

function SahaSayfasi({ detay, sahalar, api, saglik, onSahaSec }: { detay: SiteDetail; sahalar: SiteSummary[]; api: Kaynak; saglik: Saglik | null; onSahaSec: (id: string) => void }) {
  const id = detay.summary.id;
  return (
    <>
      <div className="ilk-ekran">
        <HaritaAlani sahalar={sahalar} detay={detay} onSahaSec={onSahaSec} />
        <Taniklar detay={detay} onAjan={() => document.getElementById("ajan-baslik")?.scrollIntoView({ behavior: "smooth" })} />
      </div>
      <Sonuc detay={detay} api={api} />
      <Ajan saha={detay.summary} api={api} saglik={saglik} />
      <Envanter sahaId={id} api={api} csv={ORNEK_VERI ? null : `/api/eyidep/${id}.csv`} />
      {detay.plumes.length > 0 && <TuyOlcer tuyler={detay.plumes} api={api} />}
    </>
  );
}

function Govde({ api }: { api: Kaynak }) {
  const [gorunum, setGorunum] = useGorunum();
  const [sahalar, sahalarTekrar] = useVeri(() => api.sahalar(), "sahalar");
  const [saglik] = useVeri(() => api.saglik(), "saglik");
  const [detay, detayTekrar] = useVeri<SiteDetail | null>(() => (gorunum === "turkiye" ? Promise.resolve(null) : api.saha(gorunum)), gorunum);
  const liste = veriOr(sahalar, BOS_LISTE);
  return (
    <>
      <header className="ust">
        <p className="marka">
          <b>SIFIR KAÇAK</b> <span>Çöp sahası metanı için yapay zekâ destekli iş emri asistanı</span>
        </p>
        <nav aria-label="Saha seçimi">
          {GORUNUMLER.map((g) => (
            <a key={g.id} href={`#${g.id}`} aria-current={g.id === gorunum ? "page" : undefined}>
              {g.ad}
            </a>
          ))}
        </nav>
      </header>
      {ORNEK_VERI && <p className="ornek-seridi">Örnek veri gösteriliyor; sunucu bağlı değil.</p>}
      <main>
        {gorunum === "turkiye" ? (
          <div className="ilk-ekran">
            <HaritaAlani sahalar={liste} detay={null} onSahaSec={setGorunum} />
            <Yukle veri={sahalar} tekrar={sahalarTekrar} ad="Kaynak listesi">
              {(s) => <Ulusal sahalar={s} onSec={setGorunum} />}
            </Yukle>
          </div>
        ) : (
          <Yukle veri={detay} tekrar={detayTekrar} ad="Saha dosyası">
            {(d) => d && <SahaSayfasi key={d.summary.id} detay={d} sahalar={liste} api={api} saglik={veriOr(saglik, null)} onSahaSec={setGorunum} />}
          </Yukle>
        )}
      </main>
      <Altbilgi />
    </>
  );
}

export function App() {
  const [api, setApi] = useState<Kaynak | null>(null);
  useEffect(() => void kaynak.then(setApi), []);
  return api && <Govde api={api} />;
}
