// Orientation du patient : numéros d'urgence du pays et établissements proches.
//
// Règles de sécurité :
// - ROUGE  : uniquement le 144. Jamais d'adresse : une personne en détresse ne doit
//            pas se rendre aux urgences par ses propres moyens.
// - ORANGE : numéro d'urgence en premier, puis les urgences les plus proches,
//            « si votre état vous permet de vous déplacer, accompagné ».
// - AUTRES : médecin de garde du canton (ou médecin traitant), puis les
//            établissements proches.
import { type Dict, DONNEES, traduire } from "../donnees.js";
import { arrondir, formater, texteFlottant, trierPar } from "../py.js";
import { PRIORITAIRES } from "./triage.js";

// --- Numéros d'urgence (Suisse) ---------------------------------------------------

/** Numéros nationaux + numéro de garde du canton (null si non renseigné). */
export function chargerNumeros(canton: string | null = null): Dict {
  const config = DONNEES.numeros;
  return { ...config.national, garde: config.garde_par_canton?.[(canton ?? "").toUpperCase()] ?? null };
}

// --- Établissements --------------------------------------------------------------

export interface Etablissement {
  nom: string;
  latitude: number;
  longitude: number;
  telephone: string | null;
  adresse: string | null;
  horaires: string | null;
  type: string; // hopital | clinique | permanence
  urgences: string; // oui | non | inconnu
  canton: string | null;
  attente_minutes: number | null;
  distance_km: number | null;
}

/** Distance à vol d'oiseau (formule de haversine). */
export function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const r = 6371.0;
  const rad = (x: number) => (x * Math.PI) / 180;
  const p1 = rad(lat1), p2 = rad(lat2);
  const dp = rad(lat2 - lat1), dl = rad(lon2 - lon1);
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(a));
}

export interface SourceEtablissements {
  rechercher(latitude: number, longitude: number, rayonKm: number): Etablissement[];
}

/**
 * Annuaire local (CSV) des établissements suisses (data/annuaire_etablissements.csv).
 * Par défaut : les hôpitaux dont le service d'urgences est confirmé, puis ceux où
 * l'information manque (signalés comme tels). Cliniques et « urgences = non » exclus.
 */
export class SourceAnnuaire implements SourceEtablissements {
  etablissements: Etablissement[];

  constructor(lignes: Dict[], urgencesSeulement = false) {
    this.etablissements = lignes.map((l) => ({
      nom: l.nom, latitude: +l.latitude, longitude: +l.longitude,
      telephone: l.telephone || null, adresse: l.adresse || null, horaires: l.horaires || null,
      type: l.type || "hopital", urgences: l.urgences || "inconnu", canton: l.canton || null,
      attente_minutes: null, distance_km: null,
    }));
    this.etablissements = this.etablissements.filter((e) => urgencesSeulement
      ? e.urgences === "oui"
      : e.urgences === "oui" || (e.urgences === "inconnu" && e.type === "hopital"));
  }

  rechercher(latitude: number, longitude: number, rayonKm: number): Etablissement[] {
    return this.etablissements
      .filter((e) => distanceKm(latitude, longitude, e.latitude, e.longitude) <= rayonKm)
      .map((e) => ({ ...e }));
  }
}

export function etablissementsProches(source: SourceEtablissements, latitude: number, longitude: number,
  rayonKm = 20, nombre = 3): Etablissement[] {
  const liste = source.rechercher(latitude, longitude, rayonKm);
  for (const e of liste) e.distance_km = arrondir(distanceKm(latitude, longitude, e.latitude, e.longitude), 1);
  // Services d'urgences confirmés d'abord, puis les plus proches
  return trierPar(liste, (e) => [e.urgences !== "oui", e.distance_km!]).slice(0, nombre);
}

// --- Message d'orientation selon le niveau ----------------------------------------

function lignesNumerosSupplementaires(numeros: Dict, supplementaires: string[], t: Dict, langue: string): string[] {
  const libelles = new Map<string, string>((numeros.autres ?? []).map((n: Dict) => [n.numero, traduire(n.libelle, langue)]));
  return supplementaires.map((n) => formater(t.autre_numero, { numero: n, libelle: libelles.get(n) ?? "" }));
}

/** Version texte de l'orientation (téléphone, transcription), dans la langue du patient. */
export function messageOrientation(niveau: string, numeros: Dict, textes: Dict, langue: string,
  etablissements: Etablissement[] | null = null, numerosSupplementaires: string[] | null = null): string {
  const t = textes.orientation;
  const urgence = numeros.urgence_medicale.numero;
  const supplementaires = lignesNumerosSupplementaires(numeros, numerosSupplementaires ?? [], t, langue);

  if (niveau === "rouge") {
    // Volontairement AUCUNE adresse
    return [formater(t.rouge, { urgence }), ...supplementaires].join("\n");
  }
  const lignes: string[] = [];
  if (!PRIORITAIRES.includes(niveau)) {
    const garde = numeros.garde;
    if (garde) lignes.push(formater(t.garde, { numero: garde.numero, libelle: traduire(garde.libelle, langue) }));
    else lignes.push(t.medecin_traitant);
  }
  lignes.push(formater(t.aggravation, { urgence }));
  lignes.push(...supplementaires);

  if (etablissements && etablissements.length) {
    lignes.push(PRIORITAIRES.includes(niveau) ? t.intro_orange : t.intro_autres);
    for (const e of etablissements) {
      const details = [`${texteFlottant(e.distance_km!)} km`];
      if (e.telephone) details.push(`${t.telephone} ${e.telephone}`);
      if (e.horaires) details.push(`${t.horaires}: ${e.horaires}`);
      if (e.attente_minutes !== null) details.push(`${t.attente}: ${e.attente_minutes} min`);
      let ligne = `- ${e.nom}`;
      if (e.adresse) ligne += `, ${e.adresse}`;
      lignes.push(`${ligne} (${details.join(", ")})`);
    }
    lignes.push(t.appeler_avant);
  }
  return lignes.join("\n");
}

// --- Solutions proposées au patient (cartes cliquables) ------------------------------

export interface Option {
  type: string;
  importance: string;
  titre: string;
  description: string | null;
  telephone: string | null;
  adresse: string | null;
  distance_km: number | null;
  itineraire: string | null;
  etapes: string[];
}

export function option(type: string, titre: string, description: string | null = null, o: Partial<Option> = {}): Option {
  return {
    type, importance: o.importance ?? "secondaire", titre, description,
    telephone: o.telephone ?? null, adresse: o.adresse ?? null, distance_km: o.distance_km ?? null,
    itineraire: o.itineraire ?? null, etapes: o.etapes ?? [],
  };
}

const lienItineraire = (e: Etablissement) =>
  `https://www.google.com/maps/dir/?api=1&destination=${e.latitude},${e.longitude}`;

/**
 * Les différentes solutions, de la plus importante à la moins importante.
 * - ROUGE : 144 en premier ; « en attendant » ; numéros utiles (143, 145).
 * - ORANGE / JAUNE : rappel dans les {delai} minutes, numéros utiles, urgences proches,
 *   médecin de garde, 144 si aggravation.
 * - BLEU / NON CLASSÉ : rappel (créneau choisi), médecin traitant, médecin de garde,
 *   urgences proches, 144 si aggravation.
 */
export function optionsOrientation(niveau: string, numeros: Dict, textes: Dict, langue: string, p: {
  etablissements?: Etablissement[] | null;
  numerosSupplementaires?: string[] | null;
  localisationConnue?: boolean;
  etablissementsEnRouge?: boolean;
  rendezVous?: string | null;
  delai?: number | null;
} = {}): Option[] {
  const t = textes.options;
  const urgence = numeros.urgence_medicale.numero;
  const libelles = new Map<string, string>((numeros.autres ?? []).map((n: Dict) => [n.numero, traduire(n.libelle, langue)]));
  const etablissements = p.etablissements ?? [];
  const options: Option[] = [];

  const numerosUtiles = (importance: string) => {
    for (const n of p.numerosSupplementaires ?? []) {
      options.push(option("appel", libelles.get(n) ?? n, t.numero_utile, { importance, telephone: n }));
    }
  };
  const cartesEtablissements = (infoRouge = false) => {
    for (const e of etablissements) {
      const cle = e.urgences === "oui" ? "etablissement" : "etablissement_non_confirme";
      let description = formater(t[cle], { distance: texteFlottant(e.distance_km!) });
      if (infoRouge) description = `${description} – ${formater(t.etablissement_info_rouge, { urgence })}`;
      options.push(option("etablissement", e.nom, description, {
        telephone: e.telephone, adresse: e.adresse, distance_km: e.distance_km, itineraire: lienItineraire(e),
      }));
    }
    if (!etablissements.length && !p.localisationConnue) {
      options.push(option("info", t.localisation_manquante_titre, t.localisation_manquante));
    }
  };
  const garde = () => {
    const g = numeros.garde;
    if (g) options.push(option("appel", t.garde_titre, traduire(g.libelle, langue), { telephone: g.numero }));
  };

  if (niveau === "rouge") {
    options.push(option("appel", formater(t.appel_144_titre, { urgence }), t.appel_144_rouge,
      { importance: "primaire", telephone: urgence }));
    options.push(option("info", t.attente_titre, null, { etapes: t.attente }));
    numerosUtiles("primaire");
    if (p.etablissementsEnRouge) cartesEtablissements(true);
    return options;
  }
  if (PRIORITAIRES.includes(niveau)) {
    options.push(option("rappel", formater(t.rappel_prioritaire_titre, { delai: p.delai }),
      formater(t.rappel_prioritaire, { delai: p.delai }), { importance: "primaire" }));
    numerosUtiles("primaire");
    cartesEtablissements();
    garde();
  } else {
    options.push(option("rappel", t.rappel_titre, p.rendezVous || t.rappel, { importance: "primaire" }));
    numerosUtiles("secondaire");
    options.push(option("info", t.medecin_traitant_titre, t.medecin_traitant));
    garde();
    cartesEtablissements();
  }
  options.push(option("appel", formater(t.appel_144_titre, { urgence }), t.appel_144_aggravation, { telephone: urgence }));
  return options;
}
