import { useEffect, useRef, useState } from "react";
import * as maplibre from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import turkiye from "../assets/turkiye.json";
import type { Plume, SiteSummary } from "../contracts";
import { sayi } from "../bicim";
import { KISA_AD } from "../gorunum";

maplibre.setWorkerUrl(workerUrl);

type Kutu = [number, number, number, number];
const TURKIYE_KUTUSU: Kutu = [25.6, 35.7, 44.9, 42.2];

interface Props {
  sahalar: SiteSummary[];
  /** Seçili saha; ulusal görünümde null. */
  saha: SiteSummary | null;
  poligon: GeoJSON.Feature | null;
  tuy: Plume | null;
  onSahaSec: (id: string) => void;
}

const BOS: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

const kose = ([b, g, d, k]: Kutu): [[number, number], [number, number], [number, number], [number, number]] => [
  [b, k], [d, k], [d, g], [b, g],
];

/** Dairenin alanı metan hızıyla orantılıdır; dar ekranda hepsi birlikte küçülür. */
const yaricap = (tSaat: number, en: number) => Math.max(14 * Math.sqrt(tSaat) * Math.min(Math.max(en / 700, 0.5), 1.4), 3);

function kaynaklar(sahalar: SiteSummary[], en: number): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: sahalar
      .filter((s) => s.emission_t_h != null)
      .map((s) => ({
        type: "Feature",
        properties: { id: s.id, yaricap: yaricap(s.emission_t_h!, en) },
        geometry: { type: "Point", coordinates: [s.lon, s.lat] },
      })),
  };
}

/**
 * Sahneyi, tüy sol üstteki etiketin altında kalmayacak biçimde yerleştirir.
 * Kaynak sahnenin üst yarısındaysa görüntü kabı doldurur ve üst kenara yaslanır.
 * Kaynak alttaysa tüy yukarı uzuyordur: sahnenin tamamı gösterilir, sağa yaslanır.
 */
function sahneyeGit(map: maplibre.Map, { bounds: kutu, origin }: Plume) {
  const { clientWidth: en, clientHeight: boy } = map.getContainer();
  const kamera = map.cameraForBounds(kutu, { padding: 0 });
  if (!kamera?.zoom || !en || !boy) return;
  const [bati, guney, dogu, kuzey] = kutu;
  const ustte = (kuzey - origin[1]) / (kuzey - guney) < 0.6;
  const buyutme = ustte ? Math.min(Math.abs(Math.log2(en / boy)), 0.6) : 0;
  map.jumpTo({ center: kamera.center, zoom: kamera.zoom + buyutme });
  if (ustte) map.panBy([0, Math.min(map.project([bati, kuzey]).y, 0)], { animate: false });
  else map.panBy([Math.min(map.project([dogu, guney]).x - en, 0), 0], { animate: false });
}

export default function Harita({ sahalar, saha, poligon, tuy, onSahaSec }: Props) {
  const kap = useRef<HTMLDivElement>(null);
  const harita = useRef<maplibre.Map | null>(null);
  const [hazir, setHazir] = useState(false);
  const [webglYok, setWebglYok] = useState(false);

  useEffect(() => {
    let map: maplibre.Map;
    try {
      map = new maplibre.Map({
        container: kap.current!,
        attributionControl: false,
        cooperativeGestures: true,
        dragRotate: false,
        pitchWithRotate: false,
        maxZoom: 17,
        bounds: TURKIYE_KUTUSU,
        locale: {
          "CooperativeGesturesHandler.WindowsHelpText": "Yakınlaştırmak için Ctrl + kaydırma",
          "CooperativeGesturesHandler.MacHelpText": "Yakınlaştırmak için ⌘ + kaydırma",
          "CooperativeGesturesHandler.MobileHelpText": "Haritayı iki parmakla kaydırın",
          "NavigationControl.ZoomIn": "Yakınlaştır",
          "NavigationControl.ZoomOut": "Uzaklaştır",
          "Map.Title": "Harita",
        },
        style: {
          version: 8,
          sources: {
            turkiye: { type: "geojson", data: turkiye as GeoJSON.Feature },
            kaynaklar: { type: "geojson", data: BOS },
            poligon: { type: "geojson", data: BOS },
          },
          layers: [
            { id: "zemin", type: "background", paint: { "background-color": "#16211f" } },
            { id: "ulke", type: "fill", source: "turkiye", paint: { "fill-color": "#33443f" } },
            { id: "ulke-sinir", type: "line", source: "turkiye", paint: { "line-color": "#8fa29c", "line-width": 1.2 } },
            { id: "poligon-golge", type: "line", source: "poligon", paint: { "line-color": "#16211f", "line-width": 5, "line-opacity": 0.7 } },
            { id: "poligon", type: "line", source: "poligon", paint: { "line-color": "#ffffff", "line-width": 2.2 } },
            {
              id: "kaynaklar", type: "circle", source: "kaynaklar",
              paint: { "circle-color": "#ffc81f", "circle-radius": ["get", "yaricap"], "circle-opacity": 0.9, "circle-stroke-color": "#16211f", "circle-stroke-width": 1.5 },
            },
          ],
        },
      });
    } catch {
      setWebglYok(true);
      return;
    }
    map.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
    map.on("load", () => setHazir(true));
    harita.current = map;
    return () => {
      harita.current = null;
      setHazir(false);
      map.remove();
    };
  }, []);

  useEffect(() => {
    const map = harita.current;
    if (!map || !hazir) return;
    const ulusal = !tuy;
    (map.getSource("kaynaklar") as maplibre.GeoJSONSource).setData(ulusal ? kaynaklar(sahalar, map.getContainer().clientWidth) : BOS);
    (map.getSource("poligon") as maplibre.GeoJSONSource).setData(poligon ?? BOS);
    for (const k of ["ulke", "ulke-sinir"]) map.setLayoutProperty(k, "visibility", ulusal ? "visible" : "none");
  }, [hazir, sahalar, poligon, tuy]);

  // Uydu sahnesi ve üzerine, sağlayıcının verdiği sınırlara oturan şeffaf tüy.
  useEffect(() => {
    const map = harita.current;
    if (!map || !hazir || !tuy) return;
    const eklenen: string[] = [];
    const ekle = (id: string, url: string | null, opaklik: number) => {
      if (!url) return;
      map.addSource(id, { type: "image", url: new URL(url, window.location.href).href, coordinates: kose(tuy.bounds) });
      map.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": opaklik, "raster-fade-duration": 0 } }, "poligon-golge");
      eklenen.push(id);
    };
    ekle("sahne", tuy.scene_image, 1);
    ekle("tuy", tuy.image, 0.92);
    return () => {
      if (harita.current !== map) return;
      for (const id of eklenen) {
        map.removeLayer(id);
        map.removeSource(id);
      }
    };
  }, [hazir, tuy]);

  useEffect(() => {
    const map = harita.current;
    if (!map || !hazir) return;
    const git = () => {
      if (tuy) sahneyeGit(map, tuy);
      else if (saha) map.jumpTo({ center: [saha.lon, saha.lat], zoom: 6 });
      else map.fitBounds(TURKIYE_KUTUSU, { padding: 24, animate: false });
    };
    git();
    map.on("resize", git);
    return () => void map.off("resize", git);
  }, [hazir, tuy, saha]);

  // Ayrıntısı olan sahalar ulusal görünümde tıklanabilir etiket taşır.
  useEffect(() => {
    const map = harita.current;
    if (!map || !hazir || tuy) return;
    const en = map.getContainer().clientWidth;
    const etiketler = sahalar
      .filter((s) => s.has_detail && (!saha || s.id === saha.id))
      .map((s) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "harita-etiket";
        const ad = KISA_AD[s.id] ?? s.name;
        const deger = s.emission_t_h == null ? "tüy yok" : `${sayi(s.emission_t_h, 1)} t/saat`;
        b.textContent = !saha && en < 500 ? ad : `${ad}: ${deger}`;
        b.onclick = () => onSahaSec(s.id);
        return new maplibre.Marker({ element: b, anchor: "bottom", offset: [0, s.emission_t_h == null ? -10 : -yaricap(s.emission_t_h, en) - 2] }).setLngLat([s.lon, s.lat]).addTo(map);
      });
    const nokta = sahalar
      .filter((s) => s.has_detail && s.emission_t_h == null)
      .map((s) => {
        const d = document.createElement("span");
        d.className = "harita-bos-nokta";
        return new maplibre.Marker({ element: d }).setLngLat([s.lon, s.lat]).addTo(map);
      });
    return () => [...etiketler, ...nokta].forEach((m) => m.remove());
  }, [hazir, sahalar, saha, tuy, onSahaSec]);

  if (webglYok)
    return (
      <div className="harita harita-duz">
        {tuy?.scene_image && <img src={tuy.scene_image} alt="Sahanın uydu görüntüsü" />}
        {tuy?.image && <img src={tuy.image} alt="Metan tüyü" />}
        {!tuy && <p className="durum-notu">Bu tarayıcı haritayı çizemiyor. Veriler yandaki listede.</p>}
      </div>
    );
  return <div ref={kap} className="harita" role="region" aria-label={saha ? `${saha.name} haritası` : "Türkiye haritası"} />;
}
