// Petits outils qui reproduisent exactement des comportements de l'ancienne version
// (Python) : arrondi, affichage des nombres, gabarits « {nom} », expressions régulières
// Unicode. Ils garantissent que l'assistant répond mot pour mot comme avant.

/** Caractère de mot Unicode (lettres, chiffres, « _ »), comme \w en Python. */
export const MOT = "[\\p{L}\\p{N}_]";
/** Limite de mot Unicode (\b de Python) : avant / après. */
export const DEBUT_MOT = `(?<!${MOT})(?=${MOT})`;
export const FIN_MOT = `(?<=${MOT})(?!${MOT})`;

/** Arrondi décimal exact, demi au pair (round(x, n) de Python). */
export function arrondir(x: number, chiffres = 0): number {
  if (!Number.isFinite(x)) return x;
  const negatif = x < 0;
  const exact = Math.abs(x).toFixed(100); // développement décimal exact du nombre binaire
  const [entier, fraction = ""] = exact.split(".");
  const garde = fraction.slice(0, chiffres);
  const reste = fraction.slice(chiffres);
  let chiffresTexte = entier + garde;
  const premier = reste[0] ?? "0";
  const apres = reste.slice(1);
  let monter = false;
  if (premier > "5") monter = true;
  else if (premier === "5") {
    if (/[1-9]/.test(apres)) monter = true;
    else monter = Number(chiffresTexte[chiffresTexte.length - 1]) % 2 === 1; // égalité : au pair
  }
  if (monter) chiffresTexte = (BigInt(chiffresTexte) + 1n).toString().padStart(chiffresTexte.length, "0");
  const n = chiffresTexte.length - chiffres;
  const resultat = Number(chiffres ? `${chiffresTexte.slice(0, n) || "0"}.${chiffresTexte.slice(n)}` : chiffresTexte);
  return negatif ? -resultat : resultat;
}

/** Un nombre à virgule affiché comme Python (3.0 et non 3). */
export function texteFlottant(x: number): string {
  if (Number.isInteger(x) && Math.abs(x) < 1e16) return `${x}.0`;
  return String(x);
}

/** Format « :g » de Python (6 chiffres significatifs, zéros inutiles retirés). */
export function formatG(x: number): string {
  if (x === 0) return "0";
  const exposant = Math.floor(Math.log10(Math.abs(x)));
  if (exposant < -4 || exposant >= 6) {
    const [mantisse, exp] = x.toExponential(5).split("e");
    const m = mantisse.includes(".") ? mantisse.replace(/0+$/, "").replace(/\.$/, "") : mantisse;
    const e = Number(exp);
    return `${m}e${e < 0 ? "-" : "+"}${String(Math.abs(e)).padStart(2, "0")}`;
  }
  const texte = x.toFixed(Math.max(0, 5 - exposant));
  return texte.includes(".") ? texte.replace(/0+$/, "").replace(/\.$/, "") : texte;
}

/** str() de Python pour les valeurs placées dans un message. */
export function texteValeur(v: unknown): string {
  if (v === null || v === undefined) return "None";
  if (v === true) return "True";
  if (v === false) return "False";
  return String(v);
}

/** str.format de Python, limité à « {nom} » et aux accolades doublées. */
export function formater(gabarit: string, valeurs: Record<string, unknown>): string {
  return gabarit.replace(/\{\{|\}\}|\{([^{}]*)\}/g, (tout, nom: string | undefined) => {
    if (tout === "{{") return "{";
    if (tout === "}}") return "}";
    if (!nom || !(nom in valeurs)) throw new Error(`valeur manquante dans le texte : {${nom}}`);
    return texteValeur(valeurs[nom]);
  });
}

/** str.strip() de Python (espaces Unicode). */
export const nettoyer = (texte: string) => texte.replace(/^\s+|\s+$/gu, "");

/** str.split() sans argument. */
export const mots = (texte: string) => texte.split(/\s+/u).filter(Boolean);

/** str.lower() */
export const minuscules = (texte: string) => texte.toLowerCase();

/** Tri stable par clé (sorted(..., key=…) de Python). */
export function trierPar<T>(liste: T[], cle: (x: T) => (number | string | boolean)[], inverse = false): T[] {
  const comparer = (a: T, b: T) => {
    const ka = cle(a), kb = cle(b);
    for (let i = 0; i < ka.length; i++) {
      const x = ka[i], y = kb[i];
      if (x < y) return -1;
      if (x > y) return 1;
    }
    return 0;
  };
  return [...liste].sort((a, b) => (inverse ? comparer(b, a) : comparer(a, b)));
}

/** Compte les valeurs (collections.Counter), dans l'ordre d'apparition. */
export function compter<T>(valeurs: T[]): Record<string, number> {
  const resultat: Record<string, number> = {};
  for (const v of valeurs) {
    const cle = texteValeur(v);
    resultat[cle] = (resultat[cle] ?? 0) + 1;
  }
  return resultat;
}
