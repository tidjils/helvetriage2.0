// Localisation du patient : code postal ou nom de localité -> canton et coordonnées.
//
// Sources : data/localites.csv (tous les codes postaux suisses, s'il a été généré),
// sinon data/localites_principales.yaml (grandes villes).
import type { Dict } from "../donnees.js";
import { DEBUT_MOT, FIN_MOT } from "../py.js";
import { normaliser } from "./symptomes.js";

const CODE_POSTAL = new RegExp(`${DEBUT_MOT}([1-9]\\d{3})${FIN_MOT}`, "gu");

export interface Lieu {
  localite: string;
  canton: string;
  latitude: number;
  longitude: number;
}

export class Localisateur {
  parPlz = new Map<string, Lieu>();
  parNom = new Map<string, Lieu>();
  codesPostauxDisponibles: boolean;

  constructor(csv: Dict[] | null, repli: Dict) {
    for (const l of csv ?? []) {
      const lieu = { localite: l.localite, canton: l.canton, latitude: +l.latitude, longitude: +l.longitude };
      this.parPlz.set(l.plz, lieu);
      const cle = normaliser(l.localite).trim();
      if (!this.parNom.has(cle)) this.parNom.set(cle, lieu);
    }
    this.codesPostauxDisponibles = this.parPlz.size > 0;
    for (const l of repli.localites) {
      const lieu = { localite: l.nom, canton: l.canton, latitude: l.latitude, longitude: l.longitude };
      for (const nom of [l.nom, ...(l.alias ?? [])]) {
        const cle = normaliser(String(nom)).trim();
        if (!this.parNom.has(cle)) this.parNom.set(cle, lieu);
      }
    }
  }

  resoudre(texte: string): Lieu | null {
    // 1. Code postal à 4 chiffres
    for (const m of texte.matchAll(CODE_POSTAL)) {
      const lieu = this.parPlz.get(m[1]);
      if (lieu) return lieu;
    }
    // 2. Nom de localité : dans une adresse suisse, elle vient à la fin
    //    (« Avenue de Lausanne 3, 1950 Sion ») -> le nom le plus à droite, puis le plus long.
    const norm = normaliser(texte);
    let meilleur: string | null = null;
    let cleMeilleur: [number, number] = [-1, -1];
    for (const nom of this.parNom.keys()) {
      if (!norm.includes(` ${nom} `)) continue;
      const cle: [number, number] = [norm.lastIndexOf(` ${nom} `), nom.length];
      if (meilleur === null || cle[0] > cleMeilleur[0] || (cle[0] === cleMeilleur[0] && cle[1] > cleMeilleur[1])) {
        meilleur = nom;
        cleMeilleur = cle;
      }
    }
    return meilleur === null ? null : this.parNom.get(meilleur)!;
  }
}
