import { Fragment, type ReactNode } from "react";
import type { Num } from "../contracts";
import { yaz } from "../bicim";
import type { Veri } from "../useVeri";

/** CO2e ve CH4'ü alt simgeyle yazar; gerisini olduğu gibi bırakır. */
export function Metin({ children }: { children: string }) {
  const parcalar = children.split(/(CO[2₂]e?|CH[4₄])/g);
  return (
    <>
      {parcalar.map((p, i) => {
        const m = /^(CO|CH)([24₂₄])(e?)$/.exec(p);
        if (!m) return <Fragment key={i}>{p}</Fragment>;
        return (
          <Fragment key={i}>
            {m[1]}
            <sub>{m[1] === "CO" ? "2" : "4"}</sub>
            {m[3]}
          </Fragment>
        );
      })}
    </>
  );
}

export function Deger({ n, bant = true }: { n: Num | null | undefined; bant?: boolean }) {
  const y = yaz(n);
  return (
    <span className="deger" title={n?.source || undefined}>
      <span className="deger-sayi">{y.sayi}</span>
      {y.birim && (
        <span className="deger-birim">
          <Metin>{y.birim}</Metin>
        </span>
      )}
      {bant && y.bant && <span className="deger-bant">bant {y.bant}</span>}
    </span>
  );
}

export function Yukle<T>({ veri, tekrar, ad, children }: { veri: Veri<T>; tekrar: () => void; ad: string; children: (v: T) => ReactNode }) {
  if (veri.durum === "yukleniyor")
    return (
      <p className="durum-notu" role="status">
        {ad} yükleniyor…
      </p>
    );
  if (veri.durum === "hata")
    return (
      <div className="durum-notu durum-hata" role="alert">
        <p>
          {ad} yüklenemedi. {veri.mesaj}
        </p>
        <button type="button" className="dugme" onClick={tekrar}>
          Yeniden dene
        </button>
      </div>
    );
  return <>{children(veri.veri)}</>;
}

export function DisBag({ href, children }: { href: string; children: ReactNode }) {
  if (!/^https?:\/\//.test(href)) return <>{children}</>;
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}
