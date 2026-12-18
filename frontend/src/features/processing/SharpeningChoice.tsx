import type { CoregistrationParams } from "../../api/client";

type Sharpening = CoregistrationParams["sharpening"];

/** The four ways to bring EMIT (60 m) to the Sentinel-2 grid (10 m), in plain words. */
export const SHARPENING_METHODS: { value: Sharpening; name: string; summary: string }[] = [
  {
    value: "hybrid",
    name: "Hybride (recommandé)",
    summary: "Ajoute les contours vus par Sentinel-2 sans toucher aux creux d'absorption mesurés par EMIT. "
      + "Le plus fidèle sur nos images réelles, et rapide.",
  },
  {
    value: "cnmf",
    name: "CNMF : démélange couplé",
    summary: "Décompose EMIT en quelques spectres purs, puis redessine leurs proportions à 10 m avec Sentinel-2. "
      + "Plus robuste quand l'image est bruitée, mais plus lent et atténue un peu les creux d'absorption.",
  },
  {
    value: "bilinear",
    name: "Bilinéaire : simple agrandissement",
    summary: "Lisse les pixels de 60 m sans ajouter de détail. Sert de référence.",
  },
  {
    value: "mhfu",
    name: "MHFU-former : réseau de neurones (expérimental)",
    summary: "Modèle d'apprentissage profond (Wang et al., 2025) entraîné sur une paire EMIT / Sentinel-2 "
      + "de Benguerir. Demande les dix bandes Sentinel-2 et plusieurs minutes de calcul. Sur Khouribga et Youssoufia, "
      + "ses spectres sont un peu moins fidèles que ceux de l'hybride.",
  },
];

/**
 * Measured on the real Khouribga pair (EMIT + Sentinel-2, 19/08/2022), lab/fusion/RESULTS.md §7
 * (EMIT degraded to 360 m and rebuilt at 60 m, compared with the real 60 m) and
 * lab/pipeline/khouribga_fusion_methods.json (full scene, application code).
 */
const FACTS: { label: string; hint: string; values: Record<Sharpening, string> }[] = [
  {
    label: "Écart au vrai spectre",
    hint: "Angle moyen entre le spectre reconstruit et le vrai : plus petit = plus fidèle.",
    values: { hybrid: "0,60°", cnmf: "0,66°", bilinear: "0,89°", mhfu: "non mesuré" },
  },
  {
    label: "Creux d'absorption conservés",
    hint: "Ressemblance des cartes de creux SWIR (argiles, carbonates) avec la vérité : 1 = identiques.",
    values: { hybrid: "0,85", cnmf: "0,61", bilinear: "0,85", mhfu: "non mesuré" },
  },
  {
    label: "Détail à 10 m ajouté",
    hint: "Ressemblance des contours fins avec la vérité : 0 = aucun détail, 1 = parfait.",
    values: { hybrid: "0,51", cnmf: "0,50", bilinear: "0,09", mhfu: "non mesuré" },
  },
  {
    label: "Durée (scène de Khouribga)",
    hint: "Recalage + fusion de la scène complète sur un portable, code de l'application.",
    values: { hybrid: "≈ 1 min", cnmf: "3 à 6 min", bilinear: "≈ 1 min", mhfu: "non mesuré" },
  },
];

export function SharpeningChoice({ value, disabled, onChange }: {
  value: Sharpening;
  disabled?: boolean;
  onChange: (value: Sharpening) => void;
}) {
  return (
    <fieldset className="data-fieldset sharpening-choice" disabled={disabled}>
      <legend>Passage de l'EMIT à 10 m</legend>
      {SHARPENING_METHODS.map((m) => (
        <label key={m.value} className="field check sharpening-option">
          <input type="radio" name="sharpening" value={m.value} checked={value === m.value}
            onChange={() => onChange(m.value)} />
          <span>
            <strong>{m.name}</strong>
            <span className="muted small"> — {m.summary}</span>
          </span>
        </label>
      ))}
      <details className="small">
        <summary>Comparer les méthodes (mesures sur Khouribga)</summary>
        <div className="annotation-table-wrap">
          <table className="annotation-table sharpening-table">
            <thead>
              <tr>
                <th>Mesure</th>
                {SHARPENING_METHODS.map((m) => <th key={m.value}>{m.name.split(/[ :(]/)[0]}</th>)}
              </tr>
            </thead>
            <tbody>
              {FACTS.map((f) => (
                <tr key={f.label}>
                  <th scope="row" title={f.hint}>{f.label}</th>
                  {SHARPENING_METHODS.map((m) => <td key={m.value}>{f.values[m.value]}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted">
          Pour cartographier des minéraux, ce qui compte le plus est de garder les creux d'absorption : l'hybride
          les garde tels qu'EMIT les mesure. CNMF reste utile pour comparer, ou sur une image bruitée.
          Détails : rapport d'évaluation de la fusion.
        </p>
      </details>
    </fieldset>
  );
}
