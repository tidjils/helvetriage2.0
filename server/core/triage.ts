// Moteur de triage : des règles fixes, pas le LLM, décident du niveau d'urgence.
//
// - toutes les règles sont évaluées, le niveau le plus grave l'emporte ;
// - une urgence immédiate (respiration / conscience) donne toujours « rouge » ;
// - si aucune règle ne s'applique : « non_classe ». La conversation ne passe en
//   « bleu » (pas d'urgence, prochain créneau) qu'à la fin d'un recueil complet.
import type { Dict } from "../donnees.js";
import type { DossierPatient } from "./dossier.js";

const OPERATEURS: Record<string, (a: number, b: number) => boolean> = {
  "<": (a, b) => a < b, "<=": (a, b) => a <= b,
  ">": (a, b) => a > b, ">=": (a, b) => a >= b,
  "==": (a, b) => a === b,
};

export const REGLE_URGENCE_IMMEDIATE: Dict = {
  id: "urgence_immediate",
  description: { fr: "Respiration anormale ou perte de conscience", de: "Atmung nicht normal oder bewusstlos",
    en: "Abnormal breathing or unconscious" },
  source: { fr: "question de sécurité initiale", de: "Sicherheitsfrage zu Beginn", en: "initial safety question" },
};

export const REGLE_AUCUN_SIGNE: Dict = {
  id: "aucun_signe_alerte",
  description: { fr: "Recueil complet, aucun signe d'alerte repéré",
    de: "Befragung vollständig, keine Warnzeichen erkannt", en: "Full intake completed, no warning signs found" },
  source: { fr: "fin du questionnaire", de: "Ende der Befragung", en: "end of questionnaire" },
};

/** Niveaux avec rappel prioritaire par un médecin (délai : rappel_minutes). */
export const PRIORITAIRES = ["orange", "jaune"];

export class ResultatTriage {
  constructor(public niveau: string, public regles_declenchees: Dict[]) {}

  /** Numéros à donner en plus (143, 145…), selon les règles déclenchées. */
  get numeros_supplementaires(): string[] {
    const numeros: string[] = [];
    for (const regle of this.regles_declenchees) {
      for (const numero of regle.numeros ?? []) if (!numeros.includes(numero)) numeros.push(numero);
    }
    return numeros;
  }
}

export class MoteurTriage {
  niveaux: Dict;
  regles: Dict[];

  constructor(config: Dict) {
    this.niveaux = config.niveaux;
    this.regles = config.regles ?? [];
  }

  /** Une constante (pas, fc…) ou un champ numérique du dossier (age, intensite). */
  private static valeur(dossier: DossierPatient, nom: string): number | null {
    if (nom in dossier.constantes) return dossier.constantes[nom];
    const valeur = (dossier as unknown as Dict)[nom];
    return typeof valeur === "number" ? valeur : null;
  }

  private static regleVraie(regle: Dict, dossier: DossierPatient): boolean {
    const cond: Dict = regle.si ?? {};
    if ("motif" in cond && dossier.motif !== cond.motif) return false;
    if (!(cond.symptomes ?? []).every((s: string) => dossier.symptomes.has(s))) return false;
    const unDes: string[] | undefined = cond.un_des_symptomes;
    if (unDes && unDes.length && !unDes.some((s) => dossier.symptomes.has(s))) return false;
    for (const c of [...(cond.valeurs ?? []), ...(cond.constantes ?? [])]) {
      const valeur = MoteurTriage.valeur(dossier, c.nom);
      if (valeur === null) return false; // valeur inconnue : la règle ne s'applique pas
      if (!OPERATEURS[c.operateur](valeur, c.valeur)) return false;
    }
    return Object.keys(cond).length > 0; // une règle sans condition ne s'applique jamais
  }

  evaluer(dossier: DossierPatient): ResultatTriage {
    if (dossier.urgence_immediate) return new ResultatTriage("rouge", [REGLE_URGENCE_IMMEDIATE]);
    const declenchees = this.regles.filter((r) => MoteurTriage.regleVraie(r, dossier));
    if (!declenchees.length) return new ResultatTriage("non_classe", []);
    let niveau = declenchees[0].niveau;
    for (const r of declenchees) if (this.ordre(r.niveau) > this.ordre(niveau)) niveau = r.niveau;
    return new ResultatTriage(niveau, declenchees);
  }

  ordre(niveau: string): number {
    return this.niveaux[niveau].ordre;
  }

  /** Délai maximal de rappel en minutes (orange : 15, jaune : 30), sinon null. */
  delaiRappel(niveau: string): number | null {
    return this.niveaux[niveau]?.rappel_minutes ?? null;
  }
}
