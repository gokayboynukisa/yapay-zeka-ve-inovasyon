import { useCallback, useEffect, useState } from "react";

export const GORUNUMLER = [
  { id: "seymen", ad: "Seymen" },
  { id: "karabuk", ad: "Karabük" },
  { id: "turkiye", ad: "Türkiye" },
] as const;
export type Gorunum = (typeof GORUNUMLER)[number]["id"];

export const KISA_AD: Record<string, string> = Object.fromEntries(GORUNUMLER.map((g) => [g.id, g.ad]));

const adrestenOku = (): Gorunum => GORUNUMLER.find((g) => `#${g.id}` === window.location.hash)?.id ?? "seymen";

/** Görünüm adres çubuğunda durur (#karabuk); bağlantı paylaşılabilir, geri tuşu çalışır. */
export function useGorunum(): [Gorunum, (id: string) => void] {
  const [gorunum, setGorunum] = useState(adrestenOku);
  useEffect(() => {
    const oku = () => {
      setGorunum(adrestenOku());
      window.scrollTo({ top: 0, behavior: "instant" });
    };
    window.addEventListener("hashchange", oku);
    return () => window.removeEventListener("hashchange", oku);
  }, []);
  return [gorunum, useCallback((id: string) => void (window.location.hash = id), [])];
}
