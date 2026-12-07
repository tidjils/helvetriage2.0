// Appels à l'API Python et types des données échangées.
// Les routes du personnel envoient le « jeton » reçu à la connexion.

export type Niveau = "rouge" | "orange" | "jaune" | "bleu" | "non_classe";
export type Statut = "nouveau" | "a_rappeler" | "en_cours" | "traite";
export type Role = "operateur" | "medecin" | "admin";
export const STATUTS: Statut[] = ["nouveau", "a_rappeler", "en_cours", "traite"];
export const ROLES: Role[] = ["operateur", "medecin", "admin"];

export interface NouvelleConversation {
  id: string;
  message: string;
  urgence: string; // 144
}

export interface Option {
  type: "appel" | "etablissement" | "info" | "rappel";
  importance: "primaire" | "secondaire";
  titre: string;
  description: string | null;
  telephone: string | null;
  adresse: string | null;
  distance_km: number | null;
  itineraire: string | null;
  etapes: string[];
}

export interface Tour {
  message: string;
  terminee: boolean;
  niveau: Niveau | null;
  orientation: string | null;
  options: Option[];
  choix: { valeur: string; libelle: string }[];
}

export interface ResumeFiche {
  id: string;
  patient_id: number | null;
  niveau: Niveau;
  niveau_libelle: string;
  terminee: boolean;
  statut: Statut;
  eligibilite: string | null;
  motif: string | null;
  age: number | null;
  nom: string | null;
  langue: string;
  sexe: string | null;
  rendez_vous: string | null;
  rendez_vous_iso: string | null;
  creee_le: string;
  maj_le: string;
}

export interface RappelAgenda extends ResumeFiche {
  jour: string; // 2026-12-03
  heure: string; // 14:40
}

export interface Note {
  auteur: string;
  texte: string;
  cree_le: string;
}

export interface Fiche {
  id: string;
  langue: string;
  terminee: boolean;
  creee_le: string;
  statut: Statut;
  patient_id: number | null;
  niveau: Niveau;
  niveau_libelle: string;
  action: string;
  regles: { description: string; source: string; a_valider: boolean }[];
  symptomes: string[];
  patient: {
    nom: string | null;
    prenom: string | null;
    date_naissance: string | null;
    email: string | null;
    telephone: string | null;
    age: number | null;
    sexe: string | null;
    localisation: string | null;
    canton: string | null;
    eligibilite: string | null;
    eligibilite_libelle: string | null;
    motif: string | null;
    debut: string | null;
    intensite: number | null;
    evolution: string | null;
    constantes: Record<string, number>;
    antecedents: string | null;
    traitements: string | null;
    allergies: string | null;
    grossesse: boolean | null;
    remarques: string | null;
    rendez_vous_libelle: string | null;
    carte_assurance: string | null;
  };
  notes: Note[];
  historique: ResumeFiche[];
  transcription: { role: "patient" | "assistant"; texte: string }[];
  texte: string;
}

export interface Utilisateur {
  id: number;
  identifiant: string;
  nom: string;
  role: Role;
  actif: boolean;
}

export interface Statistiques {
  total: number;
  terminees: number;
  patients: number;
  par_niveau: Record<string, number>;
  par_langue: Record<string, number>;
  par_acces: Record<string, number>;
  par_statut: Record<string, number>;
  par_jour: { jour: string; nombre: number }[];
}

// Erreurs reconnues par l'interface
export class ErreurConnexionRequise extends Error {} // 401 : jeton absent ou expiré
export class ErreurApi extends Error {
  constructor(public statut: number, message: string) {
    super(message);
  }
}

async function appel<T>(chemin: string, options: RequestInit = {}, jeton?: string | null): Promise<T> {
  const entetes: Record<string, string> = { "Content-Type": "application/json" };
  if (jeton) entetes.Authorization = `Bearer ${jeton}`;
  const reponse = await fetch(`/api${chemin}`, { ...options, headers: entetes });
  if (reponse.status === 401 && jeton !== undefined) {
    throw new ErreurConnexionRequise();
  }
  if (!reponse.ok) {
    let detail = `Erreur ${reponse.status}`;
    try {
      const corps = await reponse.json();
      if (typeof corps.detail === "string") detail = corps.detail;
    } catch {
      /* pas de JSON */
    }
    throw new ErreurApi(reponse.status, detail);
  }
  return reponse.json() as Promise<T>;
}

const json = (corps: unknown) => JSON.stringify(corps);

export const api = {
  // -- Patient (public) --
  creerConversation: (langue: string) =>
    appel<NouvelleConversation>("/conversations", { method: "POST", body: json({ langue }) }),
  envoyer: (id: string, texte: string) =>
    appel<Tour>(`/conversations/${id}/messages`, { method: "POST", body: json({ texte }) }),

  // -- Connexion --
  connexion: (identifiant: string, mot_de_passe: string) =>
    appel<{ jeton: string; utilisateur: Utilisateur }>("/auth/connexion", {
      method: "POST",
      body: json({ identifiant, mot_de_passe }),
    }),
  deconnexion: (jeton: string) => appel<{ ok: boolean }>("/auth/deconnexion", { method: "POST" }, jeton),
  moi: (jeton: string) => appel<Utilisateur>("/auth/moi", {}, jeton),

  // -- Personnel (langue = langue de l'interface ; réponses du patient inchangées) --
  listeFiches: (jeton: string, langue: string) => appel<ResumeFiche[]>(`/fiches?langue=${langue}`, {}, jeton),
  fiche: (jeton: string, id: string, langue: string) =>
    appel<Fiche>(`/fiches/${id}?langue=${langue}`, {}, jeton),
  changerStatut: (jeton: string, id: string, statut: Statut) =>
    appel<{ ok: boolean }>(`/fiches/${id}/statut`, { method: "PUT", body: json({ statut }) }, jeton),
  ajouterNote: (jeton: string, id: string, texte: string) =>
    appel<Note[]>(`/fiches/${id}/notes`, { method: "POST", body: json({ texte }) }, jeton),
  agenda: (jeton: string, langue: string) => appel<RappelAgenda[]>(`/agenda?langue=${langue}&jours=7`, {}, jeton),
  statistiques: (jeton: string) => appel<Statistiques>("/statistiques?jours=14", {}, jeton),

  // Export CSV : téléchargé avec le jeton, puis proposé comme fichier
  async exporterCsv(jeton: string, langue: string) {
    const reponse = await fetch(`/api/export.csv?langue=${langue}`, {
      headers: { Authorization: `Bearer ${jeton}` },
    });
    if (reponse.status === 401) throw new ErreurConnexionRequise();
    if (!reponse.ok) throw new ErreurApi(reponse.status, `Erreur ${reponse.status}`);
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(await reponse.blob());
    lien.download = `helvetriage-${new Date().toISOString().slice(0, 10)}.csv`;
    lien.click();
    URL.revokeObjectURL(lien.href);
  },

  // -- Administrateur --
  utilisateurs: (jeton: string) => appel<Utilisateur[]>("/utilisateurs", {}, jeton),
  creerUtilisateur: (jeton: string, u: { identifiant: string; nom: string; role: Role; mot_de_passe: string }) =>
    appel<Utilisateur>("/utilisateurs", { method: "POST", body: json(u) }, jeton),
  modifierUtilisateur: (
    jeton: string,
    id: number,
    modif: { role?: Role; actif?: boolean; mot_de_passe?: string },
  ) => appel<Utilisateur>(`/utilisateurs/${id}`, { method: "PUT", body: json(modif) }, jeton),
};
