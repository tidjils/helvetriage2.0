// Service : la logique de l'API, indépendante de HTTP (testable seule).
//
// - Côté patient : après CHAQUE message, la conversation (dossier + état de l'échange)
//   est enregistrée ; le message suivant la recharge. Rien n'est gardé en mémoire.
// - Côté personnel : la liste des cas, les fiches, l'agenda, les statistiques et
//   l'export sont lus depuis la base.
import { randomUUID } from "node:crypto";
import { Authentification } from "./auth.js";
import { Agenda, libelleCreneau } from "./core/agenda.js";
import { Conversation, type Outils, type Tour } from "./core/conversation.js";
import { dossierDepuisDict, dossierVersDict } from "./core/dossier.js";
import { ficheDonnees, genererFiche } from "./core/fiche-medecin.js";
import { Localisateur } from "./core/localisation.js";
import { SourceAnnuaire, type SourceEtablissements } from "./core/orientation.js";
import { DetecteurSymptomes } from "./core/symptomes.js";
import { MoteurTriage } from "./core/triage.js";
import { type Dict, DONNEES, LANGUES, chargerContenus } from "./donnees.js";
import type { ClientLLM } from "./llm/base.js";
import { ClientClaude } from "./llm/claude.js";
import type { Magasin } from "./magasin.js";
import { compter, trierPar } from "./py.js";
import { ErreurValeur, type LigneConversation, Stockage } from "./stockage.js";
import { type Moment, ajouterJours, champs, dansFuseau, depuisHeureLocale, jourDe, jourIso, lireIso, strftime } from "./temps.js";

export class ConversationIntrouvable extends Error {}

export interface OptionsService {
  magasin: Magasin;
  llm?: ClientLLM | null; // undefined : selon la configuration et LLM_API_KEY
  source?: SourceEtablissements | null;
  horloge?: () => number; // ms ; remplaçable dans les tests
}

/** LLM selon config/settings.yaml (llm.fournisseur : auto | claude | factice) et LLM_API_KEY. */
export function llmParDefaut(config: Dict = DONNEES.settings): ClientLLM | null {
  const llm = config.llm ?? {};
  const fournisseur = llm.fournisseur ?? "auto";
  if (fournisseur !== "auto" && fournisseur !== "claude") return null; // factice : mots-clés seuls
  if (!process.env.LLM_API_KEY) return null; // sans clé : mots-clés seuls, jamais d'erreur
  return new ClientClaude(llm.modele || "claude-haiku-5-5");
}

export class ServiceConversations {
  config: Dict;
  langue: string;
  moteur: MoteurTriage;
  detecteur: DetecteurSymptomes;
  localisateur: Localisateur;
  llm: ClientLLM | null;
  source: SourceEtablissements | null;
  base: Stockage;
  auth: Authentification;
  horloge: () => number;

  constructor(o: OptionsService) {
    this.config = DONNEES.settings;
    this.langue = this.config.langue;
    this.moteur = new MoteurTriage(DONNEES.regles);
    this.detecteur = new DetecteurSymptomes(DONNEES.symptomes);
    this.localisateur = new Localisateur(DONNEES.localites_csv, DONNEES.localites_repli);
    this.llm = o.llm === undefined ? llmParDefaut(this.config) : o.llm;
    this.source = o.source !== undefined ? o.source : DONNEES.annuaire_csv ? new SourceAnnuaire(DONNEES.annuaire_csv) : null;
    this.horloge = o.horloge ?? Date.now;
    this.base = new Stockage(o.magasin, this.horloge);
    this.auth = new Authentification(this.base, this.horloge);
  }

  private get fuseau(): string {
    return this.config.agenda?.fuseau ?? "Europe/Zurich";
  }

  private maintenantLocal(): Moment {
    return dansFuseau(this.horloge(), this.fuseau);
  }

  /** Les outils d'une conversation ; l'agenda connaît les créneaux déjà réservés. */
  private async outils(langue: string, avecAgenda: boolean): Promise<Outils> {
    const [script, textes] = chargerContenus(langue);
    let agenda: Agenda | null = null;
    if (this.config.agenda) {
      agenda = new Agenda(this.config.agenda, () => this.maintenantLocal());
      if (avecAgenda) for (const ms of await this.base.creneauxReserves()) agenda.reserves.add(ms);
    }
    return {
      moteur: this.moteur, script, textes, langue, llm: this.llm, source: this.source,
      detecteur: this.detecteur, localisateur: this.localisateur,
      configOrientation: this.config.orientation, agenda,
      nombreCreneaux: this.config.agenda?.propositions ?? 3,
      cantonsTouristes: this.config.eligibilite?.cantons_touristes ?? ["VS"],
      aujourdHui: () => jourDe(this.maintenantLocal()),
    };
  }

  // -- Patient ---------------------------------------------------------------
  async creer(langueDemandee?: string | null): Promise<{ id: string; message: string; urgence: string }> {
    const langue = langueDemandee || this.langue;
    if (!(LANGUES as readonly string[]).includes(langue)) throw new ErreurValeur(`langue non prise en charge : ${langue}`);
    const conversation = new Conversation(await this.outils(langue, false));
    const id = randomUUID().replace(/-/g, "").slice(0, 12);
    const message = conversation.demarrer();
    await this.sauvegarder(id, conversation, this.base.maintenant());
    return { id, message, urgence: conversation.urgence() };
  }

  async envoyer(id: string, texte: string): Promise<Tour> {
    const ligne = await this.base.conversation(id);
    if (!ligne || !ligne.etat) throw new ConversationIntrouvable(id);
    const conversation = Conversation.restaurer(await this.outils(ligne.langue, true),
      { ...ligne.etat, dossier: ligne.dossier });
    const avant = conversation.dossier.rendez_vous;
    const tour = await conversation.repondre(texte);
    const rdv = conversation.dossier.rendez_vous;
    if (rdv && rdv !== avant) await this.base.reserverCreneau(lireIso(rdv).ms, id);
    await this.sauvegarder(id, conversation, ligne.cree_le); // après CHAQUE message : rien n'est perdu
    return tour;
  }

  private async sauvegarder(id: string, c: Conversation, creeLe: string): Promise<void> {
    const { dossier: _dossier, ...etat } = c.etat();
    await this.base.enregistrerConversation(id, c.langue, c.triage.niveau, c.terminee,
      dossierVersDict(c.dossier), etat, creeLe);
  }

  // -- Personnel : outils ------------------------------------------------------
  /** Textes d'une langue (vue du personnel) ; null = langue du patient. */
  private textes(langue: string | null | undefined): Dict | null {
    if (!langue) return null;
    if (!(LANGUES as readonly string[]).includes(langue)) throw new ErreurValeur(`langue non prise en charge : ${langue}`);
    return chargerContenus(langue)[1];
  }

  private textesLigne(ligne: LigneConversation, langue: string | null | undefined): Dict {
    return this.textes(langue) ?? this.textes(ligne.langue)!;
  }

  private resume(ligne: LigneConversation, textes: Dict) {
    const d = ligne.dossier;
    return {
      id: ligne.id,
      patient_id: ligne.patient_id,
      langue: ligne.langue,
      niveau: ligne.niveau,
      niveau_libelle: textes.niveaux[ligne.niveau].libelle as string,
      terminee: ligne.terminee,
      statut: ligne.statut,
      eligibilite: ligne.eligibilite,
      motif: d.motif_texte ?? null,
      age: d.age ?? null,
      nom: [d.nom, d.prenom].filter(Boolean).join(" ") || null,
      sexe: d.sexe ?? null,
      rendez_vous: ligne.rendez_vous ? libelleCreneau(lireIso(ligne.rendez_vous), textes) : null,
      rendez_vous_iso: ligne.rendez_vous,
      creee_le: ligne.cree_le,
      maj_le: ligne.maj_le,
    };
  }

  // -- Personnel : cas et fiches ------------------------------------------------
  /** Les cas : non traités d'abord, puis les plus urgents, puis les plus récents. */
  async listeFiches(langue?: string | null) {
    this.textes(langue); // vérifie la langue demandée
    const resume = (await this.base.conversationsPourMedecin()).map((l) => this.resume(l, this.textesLigne(l, langue)));
    return trierPar(resume, (r) => [r.statut !== "traite", this.moteur.ordre(r.niveau), r.maj_le], true);
  }

  async fiche(id: string, langue?: string | null) {
    const ligne = await this.base.conversation(id);
    if (!ligne) throw new ConversationIntrouvable(id);
    const textes = this.textesLigne(ligne, langue);
    const langueFiche = langue || ligne.langue;
    const dossier = dossierDepuisDict(ligne.dossier);
    const triage = this.moteur.evaluer(dossier);
    const libelles = this.detecteur.libelles;
    let historique: ReturnType<ServiceConversations["resume"]>[] = [];
    if (ligne.patient_id) {
      historique = (await this.base.historiquePatient(ligne.patient_id))
        .filter((l) => l.id !== id && l.messages_patient > 0)
        .map((l) => this.resume(l, textes));
    }
    return {
      id: ligne.id, langue: ligne.langue, terminee: ligne.terminee,
      creee_le: ligne.cree_le, statut: ligne.statut, patient_id: ligne.patient_id,
      ...ficheDonnees(dossier, triage, textes, langueFiche, libelles),
      notes: await this.base.notes(id),
      historique,
      texte: genererFiche(dossier, triage, textes, langueFiche, libelles),
    };
  }

  async changerStatut(id: string, statut: string): Promise<void> {
    if (!(await this.base.conversation(id))) throw new ConversationIntrouvable(id);
    await this.base.changerStatut(id, statut);
  }

  async ajouterNote(id: string, auteur: string, texte: string) {
    if (!(await this.base.conversation(id))) throw new ConversationIntrouvable(id);
    const propre = texte.trim();
    if (!propre) throw new ErreurValeur("note vide");
    await this.base.ajouterNote(id, auteur, propre.slice(0, 4000));
    return this.base.notes(id);
  }

  // -- Personnel : agenda d'équipe ------------------------------------------------
  /** Les rappels prévus, du plus proche au plus lointain (et ceux d'aujourd'hui déjà passés). */
  async agendaEquipe(langue?: string | null, jours = 7) {
    this.textes(langue);
    const aujourdHui = jourDe(this.maintenantLocal());
    const debut = depuisHeureLocale(aujourdHui, 0, 0, this.fuseau).ms;
    const fin = depuisHeureLocale(ajouterJours(aujourdHui, jours), 0, 0, this.fuseau).ms;
    const rappels = [];
    for (const l of await this.base.conversationsPourMedecin()) {
      if (!l.rendez_vous) continue;
      const rdv = dansFuseau(lireIso(l.rendez_vous).ms, this.fuseau);
      if (debut <= rdv.ms && rdv.ms < fin) {
        rappels.push({ ...this.resume(l, this.textesLigne(l, langue)), jour: jourIso(champs(rdv)), heure: strftime(rdv, "%H:%M") });
      }
    }
    return rappels.sort((a, b) => (a.rendez_vous_iso! < b.rendez_vous_iso! ? -1 : a.rendez_vous_iso! > b.rendez_vous_iso! ? 1 : 0));
  }

  // -- Personnel : statistiques -------------------------------------------------
  async statistiques(jours = 14) {
    const toutes = await this.base.toutesLesConversations();
    const aujourdHui = jourDe({ ms: this.horloge(), decalage: 0 });
    const parJour = compter(toutes.map((l) => l.cree_le.slice(0, 10)));
    const exclus = ["non_eligible", "etranger"];
    return {
      total: toutes.length,
      terminees: toutes.filter((l) => l.terminee).length,
      par_niveau: compter(toutes.map((l) => l.niveau)),
      par_langue: compter(toutes.map((l) => l.langue)),
      par_acces: compter(toutes.map((l) => l.eligibilite || "inconnu")),
      par_statut: compter(toutes.filter((l) => !exclus.includes(l.eligibilite ?? "")).map((l) => l.statut)),
      patients: new Set(toutes.map((l) => l.patient_id).filter((p) => p)).size,
      par_jour: Array.from({ length: jours }, (_, i) => {
        const jour = jourIso(ajouterJours(aujourdHui, -(jours - 1 - i)));
        return { jour, nombre: parJour[jour] ?? 0 };
      }),
    };
  }

  // -- Personnel : export CSV (pour un autre logiciel) --
  async exportCsv(langue?: string | null): Promise<string> {
    const cellule = (v: string) => (/[;"\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
    const lignes = [["id", "cree_le", "langue", "niveau", "statut", "acces", "nom", "prenom", "date_naissance",
      "email", "telephone", "adresse", "canton", "carte_assurance", "motif", "rendez_vous"]];
    for (const l of await this.base.conversationsPourMedecin()) {
      const d = l.dossier;
      const textes = this.textesLigne(l, langue);
      lignes.push([l.id, l.cree_le, l.langue, textes.niveaux[l.niveau].libelle, l.statut, l.eligibilite || "",
        d.nom || "", d.prenom || "", d.date_naissance || "", d.email || "", d.telephone || "",
        d.localisation_texte || "", d.canton || "", d.carte_assurance || "", d.motif_texte || "",
        l.rendez_vous ? libelleCreneau(lireIso(l.rendez_vous), textes) : ""]);
    }
    // « ; » : s'ouvre bien dans Excel suisse ; BOM : Excel reconnaît les accents (UTF-8)
    return "﻿" + lignes.map((l) => l.map((v) => cellule(String(v))).join(";") + "\r\n").join("");
  }
}
