// Dossier patient : tout ce que l'assistant recueille pendant l'échange.

export interface LigneTranscription {
  role: "patient" | "assistant";
  texte: string;
}

export interface DossierPatient {
  // Identité
  nom: string | null;
  prenom: string | null;
  date_naissance: string | null; // ISO « 1965-03-14 »
  email: string | null;
  telephone: string | null; // numéro de rappel
  age: number | null; // en années (0.25 = 3 mois)
  sexe: string | null;
  // Adresse (ou adresse de séjour pour un touriste)
  localisation_texte: string | null;
  canton: string | null;
  latitude: number | null;
  longitude: number | null;
  // Motif
  motif: string | null;
  motif_texte: string | null;
  debut: string | null;
  intensite: number | null; // 0 à 10
  evolution: string | null;
  deplacement_sans_aide: boolean | null;
  // Signes d'alerte repérés (identifiants de data/symptomes.yaml)
  symptomes: Set<string>;
  // Constantes déclarées : pas, pad, fc, temperature, spo2, glycemie
  appareils: string | null;
  constantes: Record<string, number>;
  // Terrain
  antecedents: string | null;
  traitements: string | null;
  allergies: string | null;
  grossesse: boolean | null;
  remarques: string | null;
  // Rappel et assurance
  rendez_vous: string | null; // ISO avec décalage
  rendez_vous_libelle: string | null;
  carte_assurance: string | null; // 20 chiffres, commence par 807560
  // Éligibilité
  en_suisse: boolean | null;
  assure_suisse: boolean | null;
  eligibilite: string | null; // resident | touriste | non_eligible | etranger
  // Sécurité
  urgence_immediate: boolean;
  // Historique de la conversation (pour la fiche médecin)
  transcription: LigneTranscription[];
}

/** Ordre des champs : celui de l'enregistrement en base (JSON). */
export const CHAMPS = [
  "nom", "prenom", "date_naissance", "email", "telephone", "age", "sexe",
  "localisation_texte", "canton", "latitude", "longitude",
  "motif", "motif_texte", "debut", "intensite", "evolution", "deplacement_sans_aide",
  "symptomes", "appareils", "constantes",
  "antecedents", "traitements", "allergies", "grossesse", "remarques",
  "rendez_vous", "rendez_vous_libelle", "carte_assurance",
  "en_suisse", "assure_suisse", "eligibilite", "urgence_immediate", "transcription",
] as const;

export function nouveauDossier(): DossierPatient {
  const d: Record<string, unknown> = {};
  for (const champ of CHAMPS) d[champ] = null;
  d.symptomes = new Set<string>();
  d.constantes = {};
  d.urgence_immediate = false;
  d.transcription = [];
  return d as unknown as DossierPatient;
}

/** Dossier -> objet JSON (ensembles en listes triées). */
export function dossierVersDict(d: DossierPatient): Record<string, unknown> {
  const resultat: Record<string, unknown> = {};
  for (const champ of CHAMPS) {
    const valeur = d[champ];
    resultat[champ] = valeur instanceof Set ? [...valeur].sort() : valeur;
  }
  return resultat;
}

export function dossierDepuisDict(donnees: Record<string, unknown>): DossierPatient {
  const d = nouveauDossier() as unknown as Record<string, unknown>;
  for (const champ of CHAMPS) if (champ in donnees) d[champ] = donnees[champ];
  const dossier = d as unknown as DossierPatient;
  dossier.symptomes = new Set((donnees.symptomes as string[] | null) ?? []);
  dossier.constantes = { ...((donnees.constantes as Record<string, number> | null) ?? {}) };
  dossier.transcription = [...((donnees.transcription as LigneTranscription[] | null) ?? [])];
  return dossier;
}

export const copierDossier = (d: DossierPatient): DossierPatient => ({
  ...d, symptomes: new Set(d.symptomes), constantes: { ...d.constantes }, transcription: [...d.transcription],
});
