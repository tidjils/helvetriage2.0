// Chef d'orchestre de l'échange (chat, et plus tard téléphone).
//
// Fonctionnement d'un tour :
// 1. la réponse du patient est interprétée pour la question en cours
//    (nombre, oui/non, texte) ; le LLM, s'il est branché, peut repérer plus de signes ;
// 2. le moteur de triage réévalue le niveau : une urgence coupe l'échange ;
// 3. on passe à la prochaine question utile (conditions, champs déjà remplis) ;
// 4. quand le script est terminé : message de fin + orientation selon le niveau.
//
// Ce mode « guidé » fonctionne sans LLM : c'est la base sûre.
//
// Serverless : la conversation ne reste pas en mémoire entre deux messages. Son état
// complet est enregistré (etat()) puis rechargé (Conversation.restaurer) à chaque tour.
import { type Dict, traduire } from "../donnees.js";
import { type ClientLLM, LLMFactice } from "../llm/base.js";
import { MOT, arrondir, formater, nettoyer } from "../py.js";
import { type Jour, type Moment, dansFuseau, iso, jourDe, lireIso } from "../temps.js";
import { Agenda, libelleCreneau } from "./agenda.js";
import { verifierFormat } from "./assurance.js";
import { ageEnAnnees, jourDepuisIso, jourIso, lireDate } from "./dates.js";
import { type DossierPatient, copierDossier, dossierDepuisDict, dossierVersDict, nouveauDossier } from "./dossier.js";
import type { Localisateur } from "./localisation.js";
import {
  type Etablissement, type Option, type SourceEtablissements, chargerNumeros, etablissementsProches,
  messageOrientation, option, optionsOrientation,
} from "./orientation.js";
import { type DetecteurSymptomes, normaliser } from "./symptomes.js";
import { MoteurTriage, PRIORITAIRES, REGLE_AUCUN_SIGNE, ResultatTriage } from "./triage.js";

const NOMBRE = /\d+(?:[.,]\d+)?/g;

// Réponses où l'on ne cherche pas de symptômes (antécédents, traitements… parlent du passé)
const SANS_DETECTION = new Set(["localisation_texte", "sexe", "appareils", "antecedents", "traitements", "allergies",
  "nom", "prenom", "date_naissance", "email", "telephone", "en_suisse", "assure_suisse"]);

const MAX_RELANCES_LIEU = 2; // ensuite on continue : ne jamais bloquer le patient
const MAX_RELANCES = 3; // date de naissance, e-mail : ensuite on passe la question
const EMAIL = new RegExp(`[\\p{L}\\p{N}_.+-]+@[\\p{L}\\p{N}_-]+(?:\\.[\\p{L}\\p{N}_-]+)+`, "u");
const TELEPHONE = /\+?\d[\d\s./()-]{7,}\d/u;
const MOTS_APOSTROPHE = new RegExp(`[\\p{L}\\p{N}_']+`, "gu");
const MOTS_SIMPLES = new RegExp(`${MOT}+`, "gu");
const SAUTER = Symbol("sauter"); // réponse « je ne sais pas » : on passe la question
const AGE_ENFANT = 16; // en dessous : règles « enfant » (data/regles_triage.yaml)
const MAX_ESSAIS_CARTE = 10; // ensuite on continue : le médecin notera l'assurance au rappel

// « 3 Monate », « 2 semaines »… -> âge en années
const UNITES_AGE: [string, number][] = [["monat", 12], ["mois", 12], ["month", 12], ["woche", 52], ["semaine", 52],
  ["week", 52], ["tag", 365], ["jour", 365], ["day", 365]];

type Valeur = string | number[] | boolean | Jour | typeof SAUTER | null;

export interface Tour {
  message: string;
  terminee: boolean;
  niveau: string | null; // communiqué seulement à la fin de l'échange
  orientation: string | null; // version texte (téléphone, transcription)
  options: Option[]; // solutions proposées (cartes)
  choix: { valeur: string; libelle: string }[]; // réponses à cliquer (créneaux…)
}

const tour = (message: string, terminee: boolean, p: Partial<Tour> = {}): Tour => ({
  message, terminee, niveau: p.niveau ?? null, orientation: p.orientation ?? null,
  options: p.options ?? [], choix: p.choix ?? [],
});

export interface Outils {
  moteur: MoteurTriage;
  script: Dict;
  textes: Dict;
  langue: string;
  llm?: ClientLLM | null;
  source?: SourceEtablissements | null;
  detecteur?: DetecteurSymptomes | null;
  localisateur?: Localisateur | null;
  configOrientation?: Dict;
  agenda?: Agenda | null;
  nombreCreneaux?: number;
  cantonsTouristes?: string[];
  /** Date du jour (fuseau de l'agenda) : âge, dates de naissance. */
  aujourdHui?: () => Jour;
}

/** Ce qui est enregistré entre deux messages. */
export interface EtatConversation {
  langue: string;
  dossier: Record<string, unknown>;
  index: number;
  terminee: boolean;
  phase: string;
  annonces: string[];
  relances_lieu: number;
  relances: Record<string, number>;
  triage: { niveau: string; regles: Dict[] };
  confirmes: string[];
  passes: string[];
  a_confirmer: string[];
  question_suspendue: number | null;
  relance_actuel: boolean;
  propositions: string[];
  essais_carte: number;
}

export class Conversation {
  moteur: MoteurTriage;
  questions: Dict[];
  textes: Dict;
  numeros: Dict;
  langue: string;
  llm: ClientLLM;
  source: SourceEtablissements | null;
  detecteur: DetecteurSymptomes | null;
  localisateur: Localisateur | null;
  configOrientation: Dict;
  agenda: Agenda | null;
  nombreCreneaux: number;
  cantonsTouristes: string[];
  aujourdHui: () => Jour;

  dossier: DossierPatient = nouveauDossier();
  index = 0;
  terminee = false;
  phase = "recueil"; // recueil -> (actuel) -> creneau -> carte -> terminee
  triage = new ResultatTriage("non_classe", []);
  private annonces = new Set<string>(); // alertes déjà données au patient (orange, 145…)
  private relancesLieu = 0;
  private relances: Record<string, number> = {};
  // Vérification « est-ce en ce moment ? » avant d'envoyer au 144 (faux rouges)
  private confirmes = new Set<string>(); // signes confirmés présents
  private passes = new Set<string>(); // signes confirmés passés
  private aConfirmer = new Set<string>();
  private questionSuspendue: number | null = null;
  private relanceActuel = false;
  private propositions: Moment[] = [];
  private essaisCarte = 0;

  constructor(o: Outils) {
    this.moteur = o.moteur;
    this.questions = o.script.questions;
    this.textes = o.textes;
    this.numeros = chargerNumeros();
    this.langue = o.langue;
    this.llm = o.llm ?? new LLMFactice();
    this.source = o.source ?? null;
    this.detecteur = o.detecteur ?? null;
    this.localisateur = o.localisateur ?? null;
    this.configOrientation = { rayon_km: 20, nombre_max: 3, etablissements_en_rouge: false, ...(o.configOrientation ?? {}) };
    this.agenda = o.agenda ?? null;
    this.nombreCreneaux = o.nombreCreneaux ?? 3;
    this.cantonsTouristes = (o.cantonsTouristes ?? ["VS"]).map((c) => c.toUpperCase());
    this.aujourdHui = o.aujourdHui ?? (() => jourDe(dansFuseau(Date.now(), this.agenda?.fuseau ?? "Europe/Zurich")));
  }

  // -- Enregistrement entre deux messages ------------------------------------------
  etat(): EtatConversation {
    return {
      langue: this.langue,
      dossier: dossierVersDict(this.dossier),
      index: this.index,
      terminee: this.terminee,
      phase: this.phase,
      annonces: [...this.annonces],
      relances_lieu: this.relancesLieu,
      relances: { ...this.relances },
      triage: { niveau: this.triage.niveau, regles: this.triage.regles_declenchees },
      confirmes: [...this.confirmes],
      passes: [...this.passes],
      a_confirmer: [...this.aConfirmer],
      question_suspendue: this.questionSuspendue,
      relance_actuel: this.relanceActuel,
      propositions: this.propositions.map(iso),
      essais_carte: this.essaisCarte,
    };
  }

  static restaurer(o: Outils, e: EtatConversation): Conversation {
    const c = new Conversation(o);
    c.dossier = dossierDepuisDict(e.dossier);
    c.numeros = chargerNumeros(c.dossier.canton); // médecin de garde du canton, s'il est connu
    c.index = e.index;
    c.terminee = e.terminee;
    c.phase = e.phase;
    c.annonces = new Set(e.annonces);
    c.relancesLieu = e.relances_lieu;
    c.relances = { ...e.relances };
    c.triage = new ResultatTriage(e.triage.niveau, e.triage.regles);
    c.confirmes = new Set(e.confirmes);
    c.passes = new Set(e.passes);
    c.aConfirmer = new Set(e.a_confirmer);
    c.questionSuspendue = e.question_suspendue;
    c.relanceActuel = e.relance_actuel;
    c.propositions = e.propositions.map(lireIso);
    c.essaisCarte = e.essais_carte;
    return c;
  }

  // -- Démarrage --------------------------------------------------------------
  demarrer(): string {
    const message = `${this.textes.avertissement}\n\n${this.questionCourante()}`;
    this.noter("assistant", message);
    return message;
  }

  // -- Un tour de conversation -------------------------------------------------
  async repondre(messagePatient: string): Promise<Tour> {
    if (this.terminee) return tour(formater(this.textes.relances.terminee, { urgence: this.urgence() }), true);

    this.noter("patient", messagePatient);
    if (this.phase === "creneau") return this.tourCreneau(messagePatient);
    if (this.phase === "carte") return this.tourCarte(messagePatient);
    if (this.phase === "actuel") return this.tourActuel(messagePatient);
    const question = this.questions[this.index];

    let valeur = this.interpreter(question, messagePatient);
    if (valeur === null && ["date", "email", "telephone"].includes(question.type)) {
      const champ = question.champ;
      this.relances[champ] = (this.relances[champ] ?? 0) + 1;
      if (this.relances[champ] > MAX_RELANCES) valeur = SAUTER; // on ne bloque pas le patient
      else return this.dire(this.textes.relances[question.type]);
    }
    if (valeur === null) {
      const relance = this.textes.relances[question.type === "oui_non" ? "oui_non" : "nombre"];
      return this.dire(`${relance} ${this.questionCourante()}`);
    }

    if (question.champ === "localisation_texte" && this.relancerLieu(messagePatient)) {
      const relance = this.textes.relances[this.localisateur!.codesPostauxDisponibles ? "lieu_code_postal" : "lieu_ville"];
      return this.dire(relance);
    }

    this.enregistrer(question, valeur, messagePatient);
    if (this.detecteur) {
      let trouves = this.detecteur.detecter(messagePatient);
      if (SANS_DETECTION.has(question.champ)) { // antécédents… : seulement le contexte
        trouves = new Set([...trouves].filter((s) => this.detecteur!.contexte.has(s)));
      }
      // LLM : comprend fautes, dialecte et tournures ; il AJOUTE des signes, n'en retire jamais
      if (question.type === "texte" && !SANS_DETECTION.has(question.champ)) {
        for (const s of await this.analyseLlm(messagePatient)) trouves.add(s);
      }
      // un signe déjà confirmé « passé » reste passé s'il est mentionné à nouveau
      for (const s of trouves) this.dossier.symptomes.add(this.passes.has(s) ? `${s}_passe` : s);
    }

    this.triage = this.moteur.evaluer(this.dossier);
    if (this.triage.niveau === "rouge") {
      const aConfirmer = this.signesAConfirmer();
      if (aConfirmer.size) return this.demanderSiActuel(aConfirmer, this.index); // rouge dû à des signes peut-être passés
      return this.terminer(); // l'urgence passe avant tout, pour tout le monde
    }
    return this.suite(question);
  }

  /** Après le triage (hors rouge) : éligibilité, alerte éventuelle, question suivante. */
  private suite(question: Dict): Tour {
    if (question.eligibilite && !this.verifierEligibilite(question.eligibilite)) return this.terminerNonEligible();
    this.avancer();
    if (this.index >= this.questions.length) return this.finDuRecueil();
    // Question complémentaire à un symptôme (vertige…) : sa réponse peut changer le
    // niveau, on prévient donc le patient seulement après.
    const complementaire = "symptome" in (this.questions[this.index].si ?? {});
    const alerte = complementaire ? null : this.alerteImmediate();
    const q = this.questionCourante();
    return this.dire(alerte ? `${alerte}\n\n${q}` : q);
  }

  // -- LLM (facultatif) -------------------------------------------------------------
  private symptomesConnus(): Record<string, string> {
    return Object.fromEntries(Object.entries(this.libelles())
      .filter(([id]) => !id.endsWith("_passe"))
      .map(([id, libelle]) => [id, traduire(libelle, this.langue)]));
  }

  private async analyseLlm(message: string): Promise<Set<string>> {
    try {
      return (await this.llm.analyser(message, this.symptomesConnus(), this.langue)).trouves();
    } catch {
      return new Set(); // panne du LLM : les mots-clés suffisent
    }
  }

  // -- « Est-ce en ce moment ? » : éviter d'envoyer au 144 pour un signe passé ----------
  /** Signes à vérifier si, sans eux (rendus « passés »), le cas ne serait plus rouge. */
  private signesAConfirmer(): Set<string> {
    if (!this.detecteur) return new Set();
    const candidats = new Set([...this.dossier.symptomes]
      .filter((s) => this.detecteur!.peut_etre_passe.has(s) && !this.confirmes.has(s)));
    if (!candidats.size) return new Set();
    const essai = copierDossier(this.dossier);
    essai.symptomes = new Set([...this.dossier.symptomes].filter((s) => !candidats.has(s)));
    for (const s of candidats) essai.symptomes.add(`${s}_passe`);
    if (this.moteur.evaluer(essai).niveau === "rouge") return new Set(); // rouge de toute façon : pas de question
    return candidats;
  }

  private demanderSiActuel(signes: Set<string>, indexQuestion: number): Tour {
    this.phase = "actuel";
    this.relanceActuel = false;
    this.aConfirmer = signes;
    this.questionSuspendue = indexQuestion;
    return this.direAvecChoix(formater(this.textes.actuel.question, { symptomes: this.libellesAConfirmer() }),
      ["present", "passe", "inconnu"]);
  }

  private libellesAConfirmer(): string {
    return [...this.aConfirmer].map((s) => traduire(this.libelles()[s] ?? s, this.langue) as string).sort().join(", ");
  }

  /** Boutons à cliquer : la réponse n'est plus à formuler, donc plus d'ambiguïté. */
  private direAvecChoix(message: string, cles: string[]): Tour {
    const boutons = this.textes.actuel.boutons;
    this.noter("assistant", message);
    return tour(message, false, { choix: cles.map((c) => ({ valeur: `@${c}`, libelle: boutons[c] })) });
  }

  /**
   * « Encore maintenant ? » -> "present", "passe" ou null (ambigu).
   * Les gens racontent souvent le DÉBUT au passé (« j'ai eu mal hier ») : un mot de
   * temps ne suffit jamais à conclure que c'est fini.
   */
  private comprendreActuel(texte: string): "present" | "passe" | null {
    const norm = normaliser(texte);
    const t = this.textes.actuel;
    const contient = (liste: unknown[]) => liste.some((e) => norm.includes(` ${normaliser(String(e)).trim()} `));
    const encore = contient(t.encore);
    const termine = contient(t.termine);
    if (encore && !termine) return "present";
    if (termine && !encore) return "passe";
    return null; // rien de clair, ou les deux à la fois
  }

  /**
   * Encore là ou « je ne sais pas » -> 144. Terminé -> orange, la consultation continue.
   * Ambigu -> le LLM aide ; sinon on redemande UNE fois avec des boutons ; toujours ambigu -> 144.
   */
  private async tourActuel(texte: string): Promise<Tour> {
    const bouton = nettoyer(texte);
    let etat: string | null;
    if (["@present", "@passe", "@inconnu"].includes(bouton)) etat = bouton.slice(1);
    else {
      etat = this.comprendreActuel(texte);
      if (etat === null) {
        try {
          etat = await this.llm.symptomeActuel(texte, [this.libellesAConfirmer()], this.langue);
        } catch {
          etat = null;
        }
      }
    }
    if (etat === null && !this.relanceActuel) {
      this.relanceActuel = true;
      return this.direAvecChoix(this.textes.actuel.relance, ["present", "passe", "inconnu"]);
    }
    if (etat !== "passe") return this.confirmerPresent();
    this.phase = "recueil";
    const signes = this.aConfirmer;
    this.aConfirmer = new Set();
    for (const s of signes) this.passes.add(s);
    this.dossier.symptomes = new Set([...this.dossier.symptomes].filter((s) => !signes.has(s)));
    for (const s of signes) this.dossier.symptomes.add(`${s}_passe`);
    this.triage = this.moteur.evaluer(this.dossier);
    if (this.triage.niveau === "rouge") return this.terminer(); // un autre signe impose quand même le 144
    // Filet de sécurité (une phrase, pas une question) : si ça revient, 144
    const filet = formater(this.textes.actuel.filet, { urgence: this.urgence() });
    const suite = this.suite(this.questions[this.questionSuspendue!]);
    suite.message = `${filet}\n\n${suite.message}`;
    return suite;
  }

  private confirmerPresent(): Tour {
    this.phase = "recueil";
    for (const s of this.aConfirmer) this.confirmes.add(s);
    this.aConfirmer = new Set();
    this.triage = this.moteur.evaluer(this.dossier);
    return this.terminer();
  }

  libelles(): Dict {
    return this.detecteur ? this.detecteur.libelles : {};
  }

  // -- Interprétation des réponses ------------------------------------------------
  private interpreter(question: Dict, brut: string): Valeur {
    const texte = nettoyer(brut);
    const minuscule = texte.toLowerCase();
    const type = question.type;
    if (type === "nombre") {
      const nombres = [...texte.matchAll(NOMBRE)].map((m) => parseFloat(m[0].replace(",", ".")));
      return nombres.length ? nombres : null; // liste : « 140/90 » donne deux valeurs
    }
    if (type === "email") {
      const trouve = EMAIL.exec(texte);
      if (trouve) return trouve[0].toLowerCase();
      const liste = new Set(minuscule.match(MOTS_APOSTROPHE) ?? []);
      const refus: string[] = (this.textes.refus_email ?? []).map(String);
      if (refus.some((r) => liste.has(r) || (r.includes(" ") && minuscule.includes(r)))) return SAUTER;
      return null;
    }
    if (type === "telephone") {
      const trouve = TELEPHONE.exec(texte);
      if (trouve) {
        const chiffres = trouve[0].replace(/\D/g, "");
        if (chiffres.length >= 9 && chiffres.length <= 15) return (trouve[0].startsWith("+") ? "+" : "") + chiffres;
      }
      const liste = new Set(minuscule.match(MOTS_APOSTROPHE) ?? []);
      if ((this.textes.refus_telephone ?? []).some((r: unknown) => liste.has(r as string))) return SAUTER;
      return null;
    }
    if (type === "date") {
      if ((this.textes.refus_date ?? []).some((r: unknown) => minuscule.includes(String(r)))) return SAUTER;
      return lireDate(texte, (this.textes.mois ?? []).map(String), this.aujourdHui());
    }
    if (type === "oui_non") {
      const liste = new Set(minuscule.match(MOTS_SIMPLES) ?? []);
      if (this.textes.non.some((m: unknown) => liste.has(m as string))) return false;
      if (this.textes.oui.some((m: unknown) => liste.has(m as string))) return true;
      return null;
    }
    return texte || null;
  }

  private enregistrer(question: Dict, valeur: Valeur, texte: string): void {
    const champ: string = question.champ;
    const d = this.dossier as unknown as Dict;
    if (valeur === SAUTER) return;
    if (question.type === "email") {
      this.dossier.email = valeur as string;
      return;
    }
    if (question.type === "telephone") {
      this.dossier.telephone = valeur as string;
      return;
    }
    if (question.type === "date") {
      const jour = valeur as Jour;
      d[champ] = jourIso(jour);
      if (champ === "date_naissance") {
        this.dossier.age = ageEnAnnees(jour, this.aujourdHui()); // la question de l'âge sera sautée
        this.majEnfant();
      }
      return;
    }
    if (question.type === "oui_non") {
      const oui = valeur as boolean;
      const reponse = oui ? "oui" : "non";
      if (champ === "urgence_immediate") this.dossier.urgence_immediate = reponse === question.urgence_si;
      else d[champ] = oui;
      if (!oui && question.symptome_si_non) this.dossier.symptomes.add(question.symptome_si_non); // vertige -> vertige_grave
      if (oui && question.symptome_si_oui) this.dossier.symptomes.add(question.symptome_si_oui); // enceinte -> grossesse
      return;
    }
    if (question.type === "nombre") {
      const valeurs = valeur as number[];
      let nombre = valeurs[0];
      if ((champ === "pas" || champ === "pad") && nombre < 30) nombre *= 10; // « 9 de tension » = 90 mmHg
      if (champ === "glycemie" && nombre > 35) nombre = arrondir(nombre / 18, 1); // mg/dl -> mmol/l
      if (champ === "age") {
        const minuscule = texte.toLowerCase();
        for (const [unite, diviseur] of UNITES_AGE) {
          if (minuscule.includes(unite)) {
            nombre = arrondir(nombre / diviseur, 3);
            break;
          }
        }
      }
      if (question.constante) {
        this.dossier.constantes[champ] = nombre;
        // « 140/90 » ou « 140 zu 90 » : on remplit aussi la diastolique
        if (champ === "pas" && valeurs.length >= 2) {
          this.dossier.constantes.pad = valeurs[1] < 30 ? valeurs[1] * 10 : valeurs[1];
        }
      } else {
        d[champ] = nombre;
        if (champ === "age") this.majEnfant();
      }
      return;
    }
    d[champ] = nettoyer(texte);
  }

  /** Âge connu : il décide si les règles « enfant » s'appliquent (moins de 16 ans). */
  private majEnfant(): void {
    if (this.dossier.age === null) return;
    if (this.dossier.age < AGE_ENFANT) this.dossier.symptomes.add("enfant");
    else this.dossier.symptomes.delete("enfant"); // « mon fils » adulte : pas les règles enfant
  }

  // -- Navigation dans le script ----------------------------------------------------
  private avancer(): void {
    this.index += 1;
    while (this.index < this.questions.length && !this.aPoser(this.questions[this.index])) this.index += 1;
  }

  private aPoser(question: Dict): boolean {
    const champ: string = question.champ;
    const valeur = (this.dossier as unknown as Dict)[champ];
    const deja = question.constante ? champ in this.dossier.constantes : valeur !== null && valeur !== undefined && valeur !== "";
    if (deja) return false;
    const condition: Dict | undefined = question.si;
    if (!condition || !Object.keys(condition).length) return true;
    if ("symptome" in condition) { // question complémentaire à un symptôme repéré
      return this.dossier.symptomes.has(condition.symptome)
        && !(condition.sauf_symptome != null && this.dossier.symptomes.has(condition.sauf_symptome));
    }
    const reponse = String((this.dossier as unknown as Dict)[condition.champ] || "").toLowerCase();
    return condition.contient.some((mot: unknown) => reponse.includes(String(mot)));
  }

  private questionCourante(): string {
    return this.questions[this.index].question;
  }

  // -- Éligibilité : résidents suisses assurés, touristes dans certains cantons --------
  /** Faux = la personne n'a pas accès au service (seulement les numéros d'urgence). */
  private verifierEligibilite(etape: string): boolean {
    const d = this.dossier;
    if (etape === "pays") {
      if (d.en_suisse === false) {
        d.eligibilite = "etranger";
        return false;
      }
      return true;
    }
    if (etape === "assurance") {
      if (d.assure_suisse) d.eligibilite = "resident";
      else if (d.canton && this.cantonsTouristes.includes(d.canton.toUpperCase())) {
        d.eligibilite = "touriste"; // l'adresse de séjour remplace la carte
      } else {
        d.eligibilite = "non_eligible";
        return false;
      }
    }
    return true;
  }

  /** Pas de questionnaire, pas de rappel : seulement les numéros d'urgence. */
  private terminerNonEligible(): Tour {
    this.terminee = true;
    this.phase = "terminee";
    const t = this.textes.non_eligible;
    const etranger = this.dossier.eligibilite === "etranger";
    const message: string = etranger ? t.etranger : t.suisse;
    const options: Option[] = [];
    if (etranger) {
      options.push(option("appel", t.titre_112, t.description_112, { importance: "primaire", telephone: "112" }));
    } else {
      const urgence = this.urgence();
      options.push(option("appel", formater(this.textes.options.appel_144_titre, { urgence }), t.description_144,
        { importance: "primaire", telephone: urgence }));
      const numeros: Dict[] = [this.numeros.general, ...(this.numeros.autres ?? [])];
      if (this.numeros.garde) numeros.splice(1, 0, this.numeros.garde);
      for (const n of numeros) {
        options.push(option("appel", n.numero, traduire(n.libelle, this.langue), { telephone: n.numero }));
      }
    }
    const lignes = options.map((o) => `${o.telephone} – ${o.description}`).join("\n");
    this.noter("assistant", `${message}\n\n${lignes}`);
    return tour(message, true, { niveau: this.triage.niveau, orientation: lignes, options });
  }

  // -- Fin du recueil : créneau de rappel et carte d'assurance ------------------------
  /** Orange / jaune : rappel prioritaire, sans créneau. Sinon : bleu, prochain créneau libre. */
  private finDuRecueil(): Tour {
    if (this.triage.niveau === "non_classe") this.triage = new ResultatTriage("bleu", [REGLE_AUCUN_SIGNE]);
    if (this.triage.niveau === "bleu" && this.agenda) {
      this.phase = "creneau";
      return this.proposerCreneaux(this.textes.creneau.question);
    }
    return this.terminer();
  }

  private proposerCreneaux(introduction: string, apres: Moment | null = null): Tour {
    const t = this.textes.creneau;
    this.propositions = this.agenda!.prochains(this.nombreCreneaux, apres);
    if (!this.propositions.length) return this.demanderCarte(t.aucun);
    const choix = this.propositions.map((c, i) => ({ valeur: String(i + 1), libelle: libelleCreneau(c, this.textes) }));
    choix.push({ valeur: "autres", libelle: t.autres });
    const lignes = choix.slice(0, -1).map((c) => `${c.valeur}. ${c.libelle}`).join("\n");
    this.noter("assistant", `${introduction}\n${lignes}`);
    return tour(`${introduction}\n${lignes}`, false, { choix });
  }

  private tourCreneau(texte: string): Tour {
    const t = this.textes.creneau;
    const agenda = this.agenda!;
    const reponse = nettoyer(texte).toLowerCase();
    if (["autres", "autre", "andere"].includes(reponse) || reponse === String(t.autres).toLowerCase()) {
      const derniere = this.propositions[this.propositions.length - 1];
      return this.proposerCreneaux(t.question, derniere ? agenda.decaler(derniere, agenda.dureeMs) : null);
    }
    let choisi: Moment | null = null;
    const numero = /^\D*(\d)\D*$/.exec(reponse);
    if (numero && +numero[1] >= 1 && +numero[1] <= this.propositions.length) {
      choisi = this.propositions[+numero[1] - 1];
    } else {
      for (const c of this.propositions) if (libelleCreneau(c, this.textes).toLowerCase() === reponse) choisi = c;
    }
    if (choisi === null) {
      return this.proposerCreneaux(t.pas_compris,
        this.propositions.length ? agenda.decaler(this.propositions[0], -agenda.dureeMs) : null);
    }
    if (!agenda.reserver(choisi)) return this.proposerCreneaux(t.plus_disponible);
    this.dossier.rendez_vous = iso(choisi);
    this.dossier.rendez_vous_libelle = libelleCreneau(choisi, this.textes);
    return this.demanderCarte(formater(t.confirme, { creneau: this.dossier.rendez_vous_libelle }));
  }

  private demanderCarte(introduction: string): Tour {
    if (this.dossier.eligibilite === "touriste") return this.terminer(introduction); // l'adresse de séjour remplace la carte
    this.phase = "carte";
    return this.dire(`${introduction}\n\n${this.textes.carte.question}`);
  }

  private tourCarte(texte: string): Tour {
    const t = this.textes.carte;
    const minuscule = texte.toLowerCase();
    if (t.pas_de_carte.some((r: unknown) => minuscule.includes(String(r)))) return this.terminer(t.non_saisie);
    const resultat = verifierFormat(texte);
    if (resultat.format_valide && resultat.erreur === null) {
      this.dossier.carte_assurance = resultat.numero;
      return this.terminer(t.merci);
    }
    this.essaisCarte += 1;
    if (this.essaisCarte >= MAX_ESSAIS_CARTE) return this.terminer(t.non_saisie); // on ne bloque jamais le patient
    const erreur = resultat.erreur === "longueur" ? formater(t.longueur, { n: resultat.numero.length }) : t.prefixe;
    return this.dire(`${erreur} ${t.question}`);
  }

  // -- Alerte en cours d'échange -----------------------------------------------------
  /** Prévient tout de suite le patient (orange, jaune, 145…), puis le recueil continue. */
  private alerteImmediate(): string | null {
    const lignes: string[] = [];
    const niveau = this.triage.niveau;
    if (PRIORITAIRES.includes(niveau) && !this.annonces.has(niveau)) {
      this.annonces.add(niveau);
      lignes.push(formater(this.textes.alerte_rappel, { urgence: this.urgence(), delai: this.delai(niveau) }));
    }
    const libelles = new Map<string, string>((this.numeros.autres ?? []).map((n: Dict) => [n.numero, traduire(n.libelle, this.langue)]));
    for (const numero of this.triage.numeros_supplementaires) {
      if (!this.annonces.has(numero)) {
        this.annonces.add(numero);
        lignes.push(formater(this.textes.alerte_numero, { numero, libelle: libelles.get(numero) ?? "" }));
      }
    }
    return lignes.join("\n") || null;
  }

  // -- Fin de l'échange -------------------------------------------------------------
  private terminer(introduction: string | null = null): Tour {
    this.terminee = true;
    this.phase = "terminee";
    const niveau = this.triage.niveau;
    let message = formater(this.textes.messages[niveau], {
      urgence: this.urgence(), general: this.numeros.general.numero, delai: this.delai(niveau),
    });
    if (niveau === "rouge" && this.dossier.telephone) {
      // le patient ne sort pas du service : un médecin le rappelle ensuite pour le suivi
      message = `${message}\n\n${formater(this.textes.suivi_rouge, { telephone: this.dossier.telephone })}`;
    }
    if (introduction) message = `${introduction}\n\n${message}`;
    const supplementaires = this.triage.numeros_supplementaires;
    const proches = this.etablissements(niveau);
    const orientation = messageOrientation(niveau, this.numeros, this.textes, this.langue, proches, supplementaires);
    const options = optionsOrientation(niveau, this.numeros, this.textes, this.langue, {
      etablissements: proches,
      numerosSupplementaires: supplementaires,
      localisationConnue: this.dossier.latitude !== null,
      etablissementsEnRouge: this.configOrientation.etablissements_en_rouge,
      delai: this.delai(niveau),
      rendezVous: this.dossier.rendez_vous_libelle
        ? formater(this.textes.creneau.rappel, { creneau: this.dossier.rendez_vous_libelle }) : null,
    });
    this.noter("assistant", `${message}\n\n${orientation}`);
    return tour(message, true, { niveau, orientation, options });
  }

  /** Lieu non reconnu -> on redemande (au plus MAX_RELANCES_LIEU fois). */
  private relancerLieu(texte: string): boolean {
    if (!this.localisateur || this.localiser(texte)) return false;
    const minuscule = texte.toLowerCase();
    if ((this.textes.refus_lieu ?? []).some((r: unknown) => minuscule.includes(String(r)))) return false; // ne sait pas
    if (this.relancesLieu >= MAX_RELANCES_LIEU) return false;
    this.relancesLieu += 1;
    return true;
  }

  private localiser(texte: string): boolean {
    if (!this.localisateur) return false;
    const lieu = this.localisateur.resoudre(texte);
    if (!lieu) return false;
    this.dossier.canton = lieu.canton;
    this.dossier.latitude = lieu.latitude;
    this.dossier.longitude = lieu.longitude;
    this.numeros = chargerNumeros(lieu.canton); // médecin de garde du canton
    return true;
  }

  private etablissements(niveau: string): Etablissement[] {
    if (niveau === "rouge" && !this.configOrientation.etablissements_en_rouge) return [];
    if (!this.source || this.dossier.latitude === null || this.dossier.longitude === null) return [];
    try {
      return etablissementsProches(this.source, this.dossier.latitude, this.dossier.longitude,
        this.configOrientation.rayon_km, this.configOrientation.nombre_max);
    } catch {
      return []; // une panne de la recherche ne doit jamais bloquer l'échange
    }
  }

  // -- Utilitaires --------------------------------------------------------------------
  private delai(niveau: string): number | null {
    return this.moteur.delaiRappel(niveau);
  }

  urgence(): string {
    return this.numeros.urgence_medicale.numero;
  }

  private dire(message: string): Tour {
    this.noter("assistant", message);
    return tour(message, false);
  }

  private noter(role: "patient" | "assistant", texte: string): void {
    this.dossier.transcription.push({ role, texte });
  }
}

export { jourDepuisIso };
