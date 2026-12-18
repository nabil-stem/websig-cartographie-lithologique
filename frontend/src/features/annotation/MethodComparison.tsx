import type { SegmentationReport } from "../../api/client";
import { formatNumber as n } from "./annotationUtils";

export const methodName = (method: string) =>
  method === "random_walker" ? "Random Walker" : method === "svm" ? "SVM" : "Croissance de région";

/**
 * The propagations run on the displayed cube, side by side: surface per class, setting and, for
 * the SVM, the accuracy measured on held-out seeds. Lets the geologist check Random Walker against
 * the SVM (same seeds) and put either one back on the map.
 */
export function MethodComparison({ runs, shownId, loadingId, onShow }: {
  runs: SegmentationReport[]; shownId: string | null; loadingId: string | null; onShow: (jobId: string) => void;
}) {
  if (!runs.length) return null;
  if (runs.length === 1) {
    return <p className="muted small">
      Pour comparer les méthodes, relancez la propagation avec les mêmes graines et une autre méthode
      (par exemple Random Walker puis SVM) : les résultats s'afficheront ici côte à côte.
    </p>;
  }
  const classes: { name: string; color: string }[] = [];
  for (const run of runs) {
    for (const c of run.classes) if (!classes.some((k) => k.name === c.name)) classes.push({ name: c.name, color: c.color });
  }
  const area = (run: SegmentationReport, name: string) => run.classes.find((c) => c.name === name)?.final_area_ha;
  const total = (run: SegmentationReport) => run.classes.reduce((sum, c) => sum + c.final_area_ha, 0);
  return (
    <section className="annotation-stack method-compare" aria-label="Comparaison des méthodes">
      <h3>Comparer les méthodes</h3>
      <p className="muted small">
        Surfaces retenues par classe pour chaque propagation sur ce cube. Des surfaces proches avec deux méthodes
        différentes rendent la carte plus crédible ; un grand écart montre une classe à vérifier à l'inspecteur.
      </p>
      <div className="annotation-table-wrap" tabIndex={0} role="region" aria-label="Surfaces par méthode">
        <table className="annotation-table">
          <thead><tr>
            <th scope="col">Classe</th>
            {runs.map((run, i) => <th scope="col" key={run.job_id}>
              n° {i + 1} · {methodName(run.method.method)}
              {run.job_id === shownId && <span className="method-compare__shown"> (affiché)</span>}
            </th>)}
          </tr></thead>
          <tbody>
            {classes.map((c) => <tr key={c.name}>
              <th scope="row"><span className="annotation-dot" style={{ backgroundColor: c.color }} />{c.name}</th>
              {runs.map((run) => {
                const ha = area(run, c.name);
                return <td key={run.job_id}>{ha == null ? "—" : `${n(ha, 1)} ha`}</td>;
              })}
            </tr>)}
            <tr><th scope="row">Total</th>{runs.map((run) => <td key={run.job_id}>{n(total(run), 1)} ha</td>)}</tr>
            <tr><th scope="row">Réglage</th>{runs.map((run) => <td key={run.job_id} className="method-compare__wrap">{run.method.threshold_label}</td>)}</tr>
            <tr><th scope="row">Exactitude</th>{runs.map((run) => <td key={run.job_id} className="method-compare__wrap">
              {run.svm?.cv ? `${Math.round(run.svm.cv.oa * 100)} % (graines mises de côté)`
                : <span className="muted">non mesurée</span>}
            </td>)}</tr>
            <tr><th scope="row">Carte</th>{runs.map((run) => <td key={run.job_id}>
              <button type="button" className="btn btn--ghost" disabled={run.job_id === shownId || loadingId !== null}
                onClick={() => onShow(run.job_id)}>
                {loadingId === run.job_id ? "Chargement…" : run.job_id === shownId ? "Affichée" : "Afficher"}
              </button>
            </td>)}</tr>
          </tbody>
        </table>
      </div>
      <p className="muted small">
        Seul le SVM mesure son exactitude (en retirant des graines entières puis en les reclassant). Pour Random
        Walker et la croissance de région, vérifiez quelques pixels de chaque classe avec l'inspecteur (mode I).
      </p>
    </section>
  );
}
