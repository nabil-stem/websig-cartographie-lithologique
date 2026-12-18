import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { api, type PixelSpectrum } from "../../api/client";
import type { MapClick } from "../../map/MapCanvas";
import { phosphateReference } from "./phosphateReference";
import type { SpectrumSeries } from "./SpectralChart";

const REFERENCE_COLOR = "#d4a017";

// Plotly is ~5 MB: load it only when the spectral inspector is opened.
const SpectralChart = lazy(() => import("./SpectralChart").then((m) => ({ default: m.SpectralChart })));

/** Insert nulls where consecutive HSI wavelengths jump (removed bad bands) so the curve shows gaps. */
function withGaps(points: { wavelength_nm: number; reflectance: number | null }[]) {
  const sorted = [...points].sort((a, b) => a.wavelength_nm - b.wavelength_nm);
  const steps = sorted.slice(1).map((p, i) => p.wavelength_nm - sorted[i].wavelength_nm).sort((a, b) => a - b);
  const median = steps.length ? steps[Math.floor(steps.length / 2)] : 10;
  const x: number[] = [];
  const y: (number | null)[] = [];
  sorted.forEach((p, i) => {
    if (i > 0 && p.wavelength_nm - sorted[i - 1].wavelength_nm > 3 * median) {
      x.push((p.wavelength_nm + sorted[i - 1].wavelength_nm) / 2);
      y.push(null);
    }
    x.push(p.wavelength_nm);
    y.push(p.reflectance);
  });
  return { x, y };
}

export function SpectralInspector({ cubeJobId, click }: { cubeJobId: string | null; click: MapClick | null }) {
  const [spectra, setSpectra] = useState<PixelSpectrum[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [showReference, setShowReference] = useState(true);

  useEffect(() => {
    if (!cubeJobId || !click) return;
    setError(null);
    api
      .spectrum(cubeJobId, click.lon, click.lat)
      .then((s) => setSpectra((prev) => [s, ...prev].slice(0, 3))) // keep the 3 latest for comparison
      .catch((e: Error) => setError(e.message));
  }, [cubeJobId, click]);

  const series = useMemo<SpectrumSeries[]>(() => {
    const pixels = spectra.flatMap((s, i) => {
        const label = `${s.lat.toFixed(4)}°${__DEV_INFO__ ? " N" : ""}, ${s.lon.toFixed(4)}°`;
        const hsi = withGaps(s.hsi);
        return [
          { name: `HSI ${__DEV_INFO__ && i === 0 ? "(dernier) " : ""}${label}`, wavelengthsNm: hsi.x, reflectance: hsi.y },
          ...(i === 0
            ? [{
                name: __DEV_INFO__ ? "Sentinel-2 (dernier)" : "Sentinel-2",
                wavelengthsNm: s.sentinel2.map((b) => b.wavelength_nm),
                reflectance: s.sentinel2.map((b) => b.reflectance),
                mode: "markers" as const,
              }]
            : []),
        ];
      });
    if (!showReference) return pixels;
    const latest = spectra[0]?.valid ? withGaps(spectra[0].hsi) : undefined;
    const ref = phosphateReference(latest);
    return [
      ...pixels,
      {
        name: "Référence phosphate",
        wavelengthsNm: ref.x,
        reflectance: ref.y,
        color: REFERENCE_COLOR,
        dash: "dash",
        hoverNote: __DEV_INFO__ && ref.scaled ? "forme ajustée au pixel (1000–1300 nm)" : "forme de référence (non mesurée)",
      },
    ];
  }, [spectra, showReference]);

  if (!cubeJobId) {
    return <p className="muted">
      {__DEV_INFO__ ? "Lancez d'abord un recalage avec export COG (onglet Recalage)." : "Préparez un cube dans Recalage."}
    </p>;
  }
  return (
    <>
      <p className="muted small">
        {click ? (
          <>Pixel {spectra[0] ? `l.${spectra[0].row} c.${spectra[0].col}` : "…"}{" · "}
            {__DEV_INFO__ ? "Cliquez ailleurs pour comparer les 3 derniers pixels." : "Cliquez ailleurs pour comparer."}</>
        ) : "Cliquez sur la carte pour afficher un spectre."}
      </p>
      {error && <p className="error">{error}</p>}
      <label className="small">
        <input type="checkbox" checked={showReference} onChange={(e) => setShowReference(e.target.checked)} />{" "}
        Courbe de référence du phosphate
      </label>
      {showReference && (
        <p className="muted small">
          {__DEV_INFO__ ? <>
            Forme schématique tirée de la littérature, pas un spectre mesuré, ramenée à la luminosité du dernier pixel
            (1000–1300 nm). La francolite n'a presque aucun creux propre entre 2000 et 2500 nm. Un pixel compatible
            avec le phosphate montre un creux CO₃ (2330 nm) faible et un spectre plat entre 2230 et 2400 nm, sans le
            creux marqué de la dolomie. Il montre aussi un creux Al-OH (2205 nm) faible, ce qui écarte les marnes et
            les argiles. L'inflexion vers 2150 nm, si elle est visible, ne fait qu'appuyer le diagnostic.
          </> : <>
            Référence schématique ajustée à la luminosité du pixel si disponible. Un profil compatible avec le
            phosphate est presque plat entre 2230 et 2400 nm, avec de faibles creux Al-OH (2205 nm) et CO₃ (2330 nm).
          </>}
        </p>
      )}
      <Suspense fallback={<div className="chart muted">Chargement du graphique…</div>}>
        <SpectralChart series={series} height={300} />
      </Suspense>
      <p className="legend muted">
        {__DEV_INFO__
          ? "Tirets : creux d'absorption diagnostiques (Fe³⁺, Al-OH, Si-OH, CO₃) ; pointillés : indice faible carbonate-fluorapatite ; bandes grisées : absorption atmosphérique (inutilisables)."
          : "Tirets pour les creux, pointillés pour l’indice faible à 2150 nm. En gris, l’absorption atmosphérique."}
      </p>
      {spectra[0] && !spectra[0].valid && <p className="muted small">Pas de données HSI à ce pixel (hors trace EMIT ou nuage).</p>}
    </>
  );
}
