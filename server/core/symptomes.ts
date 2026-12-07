// Détection des symptômes d'alerte par mots-clés (sans LLM).
//
// - normalisation : minuscules, ä->ae, ö->oe, ü->ue, ß->ss, accents retirés ;
// - une expression d'un seul mot est un radical (« brustschmerz » trouve
//   « Brustschmerzen ») ; une expression de plusieurs mots doit se terminer
//   sur une fin de mot (« keine luft » ne trouve pas « keine Luftnot ») ;
// - une expression précédée de près par une négation (« keine Atemnot »,
//   « pas de douleur ») est ignorée, sauf si une conjonction les sépare ;
// - en cas de doute, on préfère détecter à tort que manquer une urgence.
import type { Dict } from "../donnees.js";
import { mots } from "../py.js";

const FENETRE_NEGATION = 3; // nombre de mots examinés avant l'expression

export function normaliser(texte: string): string {
  let t = texte.toLowerCase();
  for (const [umlaut, remplacement] of [["ä", "ae"], ["ö", "oe"], ["ü", "ue"], ["ß", "ss"]]) {
    t = t.split(umlaut).join(remplacement);
  }
  t = t.normalize("NFKD").replace(/\p{M}/gu, "");
  t = t.replace(/[^a-z0-9]+/g, " ");
  return ` ${t.trim()} `;
}

const echapper = (texte: string) => texte.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export class DetecteurSymptomes {
  negations: Set<string>;
  separateurs: Set<string>;
  libelles: Record<string, Dict>;
  contexte: Set<string>;
  peut_etre_passe: Set<string>;
  private motifs: [string, RegExp][] = [];

  constructor(config: Dict) {
    const norme = (m: unknown) => normaliser(String(m)).trim();
    this.negations = new Set(Object.values(config.negations as Dict).flat().map(norme));
    this.separateurs = new Set(Object.values((config.separateurs ?? {}) as Dict).flat().map(norme));
    const symptomes = config.symptomes as Dict;
    this.libelles = Object.fromEntries(Object.entries(symptomes).map(([id, s]) => [id, s.libelle]));
    // Symptômes « de contexte » (chimiothérapie…) : repérés aussi dans les antécédents
    this.contexte = new Set(Object.keys(symptomes).filter((id) => symptomes[id].contexte));
    // Symptômes dont on vérifie qu'ils sont actuels avant d'envoyer au 144
    this.peut_etre_passe = new Set(Object.keys(symptomes).filter((id) => symptomes[id].peut_etre_passe));
    const suffixe: Dict = { fr: " (plus présent)", de: " (nicht mehr vorhanden)", en: " (no longer present)" };
    for (const id of this.peut_etre_passe) {
      this.libelles[`${id}_passe`] = Object.fromEntries(
        Object.entries(this.libelles[id]).map(([l, t]) => [l, t + suffixe[l]]));
    }
    for (const [id, s] of Object.entries(symptomes)) {
      for (const langue of ["de", "fr", "en"]) {
        for (const expression of s[langue] ?? []) {
          const expr = norme(expression);
          const fin = expr.includes(" ") ? "(?=\\s)" : "";
          this.motifs.push([id, new RegExp(`(?<=\\s)${echapper(expr)}${fin}`, "g")]);
        }
      }
    }
  }

  detecter(texte: string): Set<string> {
    const norm = normaliser(texte);
    const trouves = new Set<string>();
    for (const [id, motif] of this.motifs) {
      if (trouves.has(id)) continue;
      for (const correspondance of norm.matchAll(motif)) {
        if (!this.nie(mots(norm.slice(0, correspondance.index)))) {
          trouves.add(id);
          break;
        }
      }
    }
    return trouves;
  }

  /** Négation dans les derniers mots, sans conjonction entre elle et l'expression. */
  private nie(motsAvant: string[]): boolean {
    for (const mot of motsAvant.slice(-FENETRE_NEGATION).reverse()) {
      if (this.separateurs.has(mot)) return false;
      if (this.negations.has(mot)) return true;
    }
    return false;
  }
}
