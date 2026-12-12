import { useCallback, useEffect, useState } from "react";

export type Veri<T> = { durum: "yukleniyor" } | { durum: "hata"; mesaj: string } | { durum: "hazir"; veri: T };

/** Anahtar değişince yeniden yükler; geciken eski yanıtı yok sayar. */
export function useVeri<T>(yukle: () => Promise<T>, anahtar: string): [Veri<T>, () => void] {
  const [sonuc, setSonuc] = useState<{ anahtar: string; veri: Veri<T> }>({ anahtar, veri: { durum: "yukleniyor" } });
  const [tur, setTur] = useState(0);
  useEffect(() => {
    let gecerli = true;
    setSonuc({ anahtar, veri: { durum: "yukleniyor" } });
    yukle()
      .then((veri) => gecerli && setSonuc({ anahtar, veri: { durum: "hazir", veri } }))
      .catch((h: Error) => gecerli && setSonuc({ anahtar, veri: { durum: "hata", mesaj: h.message } }));
    return () => {
      gecerli = false;
    };
    // yukle her çizimde yenilenir; yeniden yüklemeyi anahtar belirler.
  }, [anahtar, tur]);
  const tekrar = useCallback(() => setTur((n) => n + 1), []);
  return [sonuc.anahtar === anahtar ? sonuc.veri : { durum: "yukleniyor" }, tekrar];
}
