// Toutes les données de l'assistant (YAML de data/ et config/), compilées en JSON
// par « npm run donnees » (scripts/compiler-donnees.mjs).
import brut from "./generated/donnees.json" with { type: "json" };

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Dict = Record<string, any>;

export interface Donnees {
  settings: Dict;
  regles: Dict;
  symptomes: Dict;
  numeros: Dict;
  localites_repli: Dict;
  localites_csv: Dict[] | null;
  annuaire_csv: Dict[] | null;
  langues: Record<string, { script: Dict; textes: Dict }>;
}

export const DONNEES = brut as unknown as Donnees;

export const LANGUES = ["de", "fr", "en"] as const;

/** Script de recueil et textes de l'assistant pour une langue. */
export function chargerContenus(langue: string): [Dict, Dict] {
  const l = DONNEES.langues[langue];
  if (!l) throw new Error(`langue non prise en charge : ${langue}`);
  return [l.script, l.textes];
}

/** Une valeur peut être un texte simple ou un dictionnaire {fr: ..., de: ...}. */
export function traduire(valeur: any, langue: string): any {
  if (valeur && typeof valeur === "object" && !Array.isArray(valeur)) {
    return valeur[langue] || valeur.de || valeur.fr || Object.values(valeur)[0];
  }
  return valeur;
}
