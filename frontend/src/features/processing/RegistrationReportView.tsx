import type { JobFile, RegistrationReport, SharpeningInfo } from "../../api/client";
import { useState } from "react";
import { BeforeAfterComparator } from "./BeforeAfterComparator";

const m = (v: number) => `${v.toFixed(2)} m`;
const mb = (b: number) => `${(b / 1e6).toFixed(1)} Mo`;

function sharpeningLabel(info: SharpeningInfo): string {
  switch (info.method) {
    case "hybrid":
      return __DEV_INFO__
        ? `Hybride — ${info.vnir_bands ?? 0} bandes VNIR affinées par régression, ${info.swir_bands ?? 0} bandes SWIR par région (creux conservés)`
        : "Hybride (creux SWIR conservés)";
    case "cnmf":
      return __DEV_INFO__
        ? `CNMF — ${info.endmembers ?? "?"} spectres purs EMIT, proportions à 10 m d'après Sentinel-2 (écart à 60 m : ${info.hsi_fit_rmse?.toFixed(4) ?? "?"})`
        : `CNMF (${info.endmembers ?? "?"} spectres purs)`;
    case "mhfu":
      return "MHFU-former (apprentissage profond)";
    case "bilinear":
      return __DEV_INFO__ ? "Bilinéaire (aucun détail créé)" : "Bilinéaire";
  }
}

/** Rapport de calage (JSON) rendu lisible pour un géologue, limites comprises. */
export function RegistrationReportView({ report, files, jobId }: { report: RegistrationReport; files: JobFile[]; jobId: string }) {
  const [comparatorOpen, setComparatorOpen] = useState(false);
  const s = report.shift_at_center;
  const gain = report.rmse.before_m - report.rmse.after_m;
  return (
    <div className="report">
      <h3>Rapport de calage</h3>
      <button className="btn btn--ghost" onClick={() => setComparatorOpen(true)}>Comparer avant / après</button>
      {comparatorOpen && <BeforeAfterComparator jobId={jobId} onClose={() => setComparatorOpen(false)} />}
      <dl className="kv">
        <dt>Décalage mesuré</dt>
        <dd>
          {m(Math.hypot(s.north_m, s.east_m))} ({s.north_m >= 0 ? "N" : "S"} {m(Math.abs(s.north_m))},{" "}
          {s.east_m >= 0 ? "E" : "O"} {m(Math.abs(s.east_m))}) ± {m(s.std_error_m)}
        </dd>
        <dt>Modèle retenu</dt>
        <dd>
          {report.model.kind === "translation" ? "Translation" : "Affine"}{" "}
          {__DEV_INFO__ && <span className="muted">(gain affine {report.model.selection.affine_gain_pct.toFixed(1)} %)</span>}
        </dd>
        <dt>RMSE avant → après</dt>
        <dd>
          {m(report.rmse.before_m)} → <strong>{m(report.rmse.after_m)}</strong>{" "}
          {__DEV_INFO__ && <span className="muted">({gain >= 0 ? "−" : "+"}{m(Math.abs(gain))}, {report.rmse.windows_compared} fenêtres)</span>}
        </dd>
        <dt>{__DEV_INFO__ ? "Résidu hold-out" : "Résidu de contrôle"}</dt>
        <dd>
          {report.holdout
            ? <>
              {m(report.holdout.holdout_residual_m)}
              {__DEV_INFO__ && ` (${report.holdout.fit_windows} ajust. / ${report.holdout.holdout_windows} contrôle)`}
            </>
            : "indisponible"}
        </dd>
        {report.absolute_accuracy?.indicative_m != null && (
          <>
            <dt>Précision absolue</dt>
            <dd title={report.absolute_accuracy.note}>
              ≈ {m(report.absolute_accuracy.indicative_m)}{" "}
              {__DEV_INFO__ && <span className="muted">(indicatif : S2 ≈ {report.absolute_accuracy.s2_geolocation_ce95_m} m CE95 ⊕ hold-out)</span>}
            </dd>
          </>
        )}
        <dt>Fenêtres</dt>
        <dd>
          {report.windows.reliable} fiables / {report.windows.measured} mesurées / {report.windows.total}
        </dd>
        <dt>Corrélation moyenne</dt>
        <dd>
          {report.correlation_mean.before.toFixed(4)} → {report.correlation_mean.after.toFixed(4)}
        </dd>
        <dt>Écart d'acquisition</dt>
        <dd>{report.inputs.time_gap_hours.toFixed(1)} h · pixels communs {(report.inputs.clear_fraction * 100).toFixed(1)} %</dd>
        {report.fusion && (
          <>
            <dt>{__DEV_INFO__ ? "Tenseur fusionné" : "Cube fusionné"}</dt>
            <dd>
              {report.fusion.band_count} bandes
              {__DEV_INFO__ && ` (${report.fusion.msi_band_count} S2 + ${report.fusion.hsi_band_count} HSI)`} ·{" "}
              {mb(report.fusion.size_bytes)}
            </dd>
            {report.fusion.sharpening && (
              <>
                <dt>Passage à 10 m</dt>
                <dd>
                  {sharpeningLabel(report.fusion.sharpening)}
                  {report.fusion.hsi_bin && report.fusion.hsi_bin > 1 ? ` · moyenne par ${report.fusion.hsi_bin}` : ""}
                  {__DEV_INFO__ && report.fusion.sharpening.backend ? ` · calcul ${report.fusion.sharpening.backend}` : ""}
                </dd>
              </>
            )}
          </>
        )}
      </dl>
      <details>
        <summary>Limites de la mesure</summary>
        {__DEV_INFO__ ? <ul className="muted small">
          {report.limitations.map((l) => <li key={l}>{l}</li>)}
        </ul> : <>
          <p className="muted small">
            La RMSE résume les décalages mesurés. La précision absolue se vérifie avec des points de contrôle terrain.
          </p>
          {report.fusion?.sharpening?.method === "mhfu" && (
            <p className="muted small">MHFU-former a été entraîné à Benguerir. Vérifiez les signatures minérales sur votre site.</p>
          )}
        </>}
      </details>
      <h3>Téléchargements</h3>
      <ul className="files">
        {files
          .filter((f) => /\.(tif|json|csv)$/.test(f.name))
          .map((f) => (
            <li key={f.name}>
              <a href={f.url} download>
                {f.name}
              </a>{" "}
              <span className="muted small">{mb(f.size_bytes)}</span>
            </li>
          ))}
      </ul>
    </div>
  );
}
