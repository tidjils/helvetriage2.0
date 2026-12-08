// Base de données : patients, conversations, notes, utilisateurs, réservations.
//
// Chaque enregistrement est une valeur JSON dans un magasin clé -> valeur
// (Netlify Blobs en production). Les compteurs et les réservations utilisent des
// écritures conditionnelles : deux requêtes simultanées ne s'écrasent pas.
//
// ⚠️ Données de santé (LPD) : en production réelle, hébergement en Suisse, chiffrement,
// sauvegardes et journal des accès sont nécessaires.
import type { EtatConversation } from "./core/conversation.js";
import { type Magasin, lireTout, modifier } from "./magasin.js";
import { maintenantIso } from "./temps.js";

export const STATUTS = ["nouveau", "a_rappeler", "en_cours", "traite"] as const;

/* eslint-disable @typescript-eslint/no-explicit-any */
export type DossierJson = Record<string, any>;

export interface LigneConversation {
  id: string;
  patient_id: number | null;
  langue: string;
  niveau: string;
  terminee: boolean;
  eligibilite: string | null; // resident | touriste | non_eligible | etranger
  statut: string; // nouveau | a_rappeler | en_cours | traite
  rendez_vous: string | null; // ISO du rappel choisi
  messages_patient: number;
  dossier: DossierJson; // tout le dossier (réponses, transcription)
  etat: Omit<EtatConversation, "dossier"> | null; // pour reprendre l'échange au message suivant
  cree_le: string;
  maj_le: string;
}

export interface Patient {
  id: number;
  cle: string;
  nom: string;
  prenom: string;
  date_naissance: string;
  email: string | null;
  adresse: string | null;
  carte_assurance: string | null;
  cree_le: string;
  maj_le: string;
}

export interface Note {
  auteur: string;
  texte: string;
  cree_le: string;
}

export interface UtilisateurStocke {
  id: number;
  identifiant: string;
  nom: string;
  role: string;
  mot_de_passe: string; // haché (jamais en clair)
  actif: boolean;
  cree_le: string;
}

const enc = encodeURIComponent;

/** Même nom + prénom + date de naissance = même patient (majuscules et espaces ignorés). */
export const clePatient = (nom: string, prenom: string, dateNaissance: string) =>
  [nom, prenom, dateNaissance].map((x) => x.toLowerCase().split(/\s+/u).filter(Boolean).join(" ")).join("|");

export class Stockage {
  constructor(public magasin: Magasin, private horloge: () => number = Date.now) {}

  maintenant(): string {
    return maintenantIso(this.horloge());
  }

  /** Prochain numéro d'un compteur (1, 2, 3…), sûr même avec des requêtes simultanées. */
  async prochainId(nom: string): Promise<number> {
    return modifier<number>(this.magasin, `compteurs/${nom}`, 0, (n) => n + 1);
  }

  // -- Patients -------------------------------------------------------------------
  /** Retrouve le patient (nom + prénom + date de naissance) ou le crée. null si identité incomplète. */
  async enregistrerPatient(dossier: DossierJson): Promise<number | null> {
    if (!(dossier.nom && dossier.prenom && dossier.date_naissance)) return null;
    const cle = clePatient(dossier.nom, dossier.prenom, dossier.date_naissance);
    const cleIndex = `patients-cle/${enc(cle)}`;
    let id = await this.magasin.lire<number>(cleIndex);
    if (id === null) {
      const nouveau = await this.prochainId("patients");
      if (await this.magasin.ecrire(cleIndex, nouveau, { siNouveau: true })) {
        await this.magasin.ecrire(`patients/${nouveau}`, {
          id: nouveau, cle, nom: dossier.nom, prenom: dossier.prenom, date_naissance: dossier.date_naissance,
          email: dossier.email ?? null, adresse: dossier.localisation_texte ?? null,
          carte_assurance: dossier.carte_assurance ?? null, cree_le: this.maintenant(), maj_le: this.maintenant(),
        } satisfies Patient);
        return nouveau;
      }
      id = (await this.magasin.lire<number>(cleIndex))!; // créé entre-temps par une autre requête
    }
    // on complète sans effacer : une info absente aujourd'hui garde l'ancienne valeur
    await modifier<Patient | null>(this.magasin, `patients/${id}`, null, (p) => p && {
      ...p, email: dossier.email ?? p.email, adresse: dossier.localisation_texte ?? p.adresse,
      carte_assurance: dossier.carte_assurance ?? p.carte_assurance, maj_le: this.maintenant(),
    });
    return id;
  }

  patient(id: number): Promise<Patient | null> {
    return this.magasin.lire<Patient>(`patients/${id}`);
  }

  // -- Conversations ----------------------------------------------------------------
  /** Ajoute la conversation ou la met à jour (appelé après chaque message). */
  async enregistrerConversation(id: string, langue: string, niveau: string, terminee: boolean,
    dossier: DossierJson, etat: LigneConversation["etat"], creeLe: string): Promise<void> {
    const patientId = await this.enregistrerPatient(dossier);
    const messages = (dossier.transcription ?? []).filter((l: { role: string }) => l.role === "patient").length;
    await modifier<LigneConversation | null>(this.magasin, `conversations/${id}`, null, (actuel) => {
      let statut = actuel?.statut ?? "nouveau";
      // un rappel réservé passe automatiquement en « à rappeler »
      if (dossier.rendez_vous && statut === "nouveau") statut = "a_rappeler";
      return {
        id, patient_id: patientId, langue: actuel?.langue ?? langue, niveau, terminee,
        eligibilite: dossier.eligibilite ?? null, statut, rendez_vous: dossier.rendez_vous ?? null,
        messages_patient: messages, dossier, etat, cree_le: actuel?.cree_le ?? creeLe, maj_le: this.maintenant(),
      };
    });
  }

  conversation(id: string): Promise<LigneConversation | null> {
    return this.magasin.lire<LigneConversation>(`conversations/${enc(id)}`);
  }

  async toutesLesLignes(): Promise<LigneConversation[]> {
    return lireTout<LigneConversation>(this.magasin, await this.magasin.lister("conversations/"));
  }

  /** Les cas à montrer : au moins une réponse du patient, et personne refusée exclue. */
  async conversationsPourMedecin(): Promise<LigneConversation[]> {
    const lignes = (await this.toutesLesLignes()).filter((l) => l.messages_patient > 0
      && !["non_eligible", "etranger"].includes(l.eligibilite ?? ""));
    return lignes.sort((a, b) => (a.maj_le < b.maj_le ? 1 : a.maj_le > b.maj_le ? -1 : 0));
  }

  async toutesLesConversations(): Promise<LigneConversation[]> {
    const lignes = (await this.toutesLesLignes()).filter((l) => l.messages_patient > 0);
    return lignes.sort((a, b) => (a.cree_le < b.cree_le ? -1 : a.cree_le > b.cree_le ? 1 : 0));
  }

  async historiquePatient(patientId: number): Promise<LigneConversation[]> {
    const lignes = (await this.toutesLesLignes()).filter((l) => l.patient_id === patientId);
    return lignes.sort((a, b) => (a.cree_le < b.cree_le ? 1 : a.cree_le > b.cree_le ? -1 : 0));
  }

  async changerStatut(id: string, statut: string): Promise<void> {
    if (!(STATUTS as readonly string[]).includes(statut)) throw new ErreurValeur(`statut inconnu : ${statut}`);
    await modifier<LigneConversation | null>(this.magasin, `conversations/${enc(id)}`, null, (l) => l && { ...l, statut });
  }

  /** Change les dates d'un cas (démonstration : répartir les cas sur plusieurs jours). */
  async dater(id: string, quand: string): Promise<void> {
    await modifier<LigneConversation | null>(this.magasin, `conversations/${enc(id)}`, null,
      (l) => l && { ...l, cree_le: quand, maj_le: quand });
  }

  async supprimerConversations(): Promise<number> {
    const cles = [
      ...await this.magasin.lister("conversations/"), ...await this.magasin.lister("notes/"),
      ...await this.magasin.lister("patients/"), ...await this.magasin.lister("patients-cle/"),
      ...await this.magasin.lister("agenda/"),
    ];
    for (const cle of cles) await this.magasin.supprimer(cle);
    await this.magasin.supprimer("compteurs/patients");
    return cles.filter((c) => c.startsWith("conversations/")).length;
  }

  // -- Agenda : créneaux réservés -----------------------------------------------------
  async creneauxReserves(): Promise<number[]> {
    return (await this.magasin.lister("agenda/")).map((c) => Number(c.slice("agenda/".length)));
  }

  /** Réserve un créneau ; false s'il vient d'être pris par quelqu'un d'autre. */
  reserverCreneau(ms: number, idConversation: string): Promise<boolean> {
    return this.magasin.ecrire(`agenda/${ms}`, idConversation, { siNouveau: true });
  }

  // -- Notes du personnel ----------------------------------------------------------
  async ajouterNote(id: string, auteur: string, texte: string): Promise<void> {
    await modifier<Note[]>(this.magasin, `notes/${enc(id)}`, [], (n) => [...n, { auteur, texte, cree_le: this.maintenant() }]);
  }

  async notes(id: string): Promise<Note[]> {
    return (await this.magasin.lire<Note[]>(`notes/${enc(id)}`)) ?? [];
  }
}

/** Donnée refusée (-> erreur 400). */
export class ErreurValeur extends Error {}
