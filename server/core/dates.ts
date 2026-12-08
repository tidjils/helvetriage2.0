// Lecture des dates de naissance écrites par les patients.
import { DEBUT_MOT, FIN_MOT, arrondir, mots, nettoyer } from "../py.js";
import { type Jour, jourIso } from "../temps.js";
import { normaliser } from "./symptomes.js";

const AGE_MAX = 125;

// Mois dans les trois langues (sans accents) : un touriste peut écrire « March 14, 1965 »
// dans le chat allemand, ou « 14 mars 1965 » dans le chat anglais.
const MOIS_CONNUS = [
  ["januar", "februar", "maerz", "april", "mai", "juni", "juli", "august", "september",
    "oktober", "november", "dezember"],
  ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre",
    "octobre", "novembre", "decembre"],
  ["january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december"],
];

const ISO = new RegExp(`${DEBUT_MOT}(\\d{4})-(\\d{1,2})-(\\d{1,2})${FIN_MOT}`, "u");
const POINTS = new RegExp(`${DEBUT_MOT}(\\d{1,2})\\s*[./-]\\s*(\\d{1,2})\\s*[./-]\\s*(\\d{2}|\\d{4})${FIN_MOT}`, "u");

export const comparerJours = (a: Jour, b: Jour) =>
  a.annee - b.annee || a.mois - b.mois || a.jour - b.jour;

/** Essaie d'abord les mois de la langue du patient, puis ceux des autres langues. */
export function lireDate(texte: string, nomsMois: string[], aujourdHui: Jour): Jour | null {
  for (const liste of [nomsMois, ...MOIS_CONNUS]) {
    const resultat = lireDateAvec(texte, liste, aujourdHui);
    if (resultat) return resultat;
  }
  return null;
}

function dateValide(annee: number, mois: number, jour: number): boolean {
  if (annee < 1 || annee > 9999 || mois < 1 || mois > 12 || jour < 1) return false;
  return jour <= new Date(Date.UTC(2000, mois, 0)).getUTCDate() - (mois === 2 && !bissextile(annee) ? 1 : 0);
}
const bissextile = (a: number) => (a % 4 === 0 && a % 100 !== 0) || a % 400 === 0;

/** « 14.03.1965 », « 14/3/1965 », « 1965-03-14 », « 14. März 1965 », « 14.03.65 ». */
function lireDateAvec(texteBrut: string, nomsMois: string[], aujourdHui: Jour): Jour | null {
  const texte = nettoyer(texteBrut);
  let jour = 0, mois = 0, annee = 0;
  let m: RegExpExecArray | null;
  if ((m = ISO.exec(texte))) {
    [annee, mois, jour] = [+m[1], +m[2], +m[3]];
  } else if ((m = POINTS.exec(texte))) {
    [jour, mois, annee] = [+m[1], +m[2], +m[3]];
    if (annee < 100) annee += annee <= aujourdHui.annee % 100 ? 2000 : 1900; // « 65 » -> 1965
  } else {
    // « 14th », « 1st », « 1er » -> « 14 », « 1 »
    const liste = mots(normaliser(texte)).map((x) => x.replace(/^(\d{1,2})(st|nd|rd|th|er)$/, "$1"));
    const chiffres = (x: string | undefined) => x !== undefined && /^\d+$/.test(x);
    for (let i = 0; i < liste.length; i++) {
      const mot = liste[i];
      nomsMois.forEach((nom, index) => {
        const numero = index + 1;
        if (mot.length >= 3 && nom.startsWith(mot) && i > 0 && i + 1 < liste.length) {
          if (chiffres(liste[i - 1]) && chiffres(liste[i + 1]) && liste[i + 1].length === 4) {
            [jour, mois, annee] = [+liste[i - 1], numero, +liste[i + 1]];
          }
        }
        // ordre anglais « March 14, 1965 »
        if (!jour && mot.length >= 3 && nom.startsWith(mot) && i + 2 < liste.length
          && chiffres(liste[i + 1]) && chiffres(liste[i + 2]) && liste[i + 2].length === 4) {
          [jour, mois, annee] = [+liste[i + 1], numero, +liste[i + 2]];
        }
      });
      if (jour) break;
    }
  }
  if (!jour) return null;
  if (!dateValide(annee, mois, jour)) return null; // 31.02., mois 13…
  const resultat = { annee, mois, jour };
  if (comparerJours(resultat, aujourdHui) > 0 || aujourdHui.annee - annee > AGE_MAX) return null;
  return resultat;
}

export function jourDepuisIso(texte: string): Jour {
  const [annee, mois, jour] = texte.split("-").map(Number);
  return { annee, mois, jour };
}

export { jourIso };

/** Âge en années ; décimales pour les enfants de moins de 2 ans (0.25 = 3 mois). */
export function ageEnAnnees(naissance: Jour, aujourdHui: Jour): number {
  const avant = aujourdHui.mois < naissance.mois || (aujourdHui.mois === naissance.mois && aujourdHui.jour < naissance.jour);
  const annees = aujourdHui.annee - naissance.annee - (avant ? 1 : 0);
  if (annees >= 2) return annees;
  const jours = (Date.UTC(aujourdHui.annee, aujourdHui.mois - 1, aujourdHui.jour)
    - Date.UTC(naissance.annee, naissance.mois - 1, naissance.jour)) / 86400000;
  return arrondir(jours / 365.25, 3);
}
