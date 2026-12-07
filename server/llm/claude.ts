// Connecteur Claude (API Anthropic), sans dépendance : fetch uniquement.
//
// Données envoyées : UNIQUEMENT le texte du message en cours et la liste des signes
// d'alerte connus. Jamais le nom, la date de naissance, l'adresse ni le reste du dossier.
// ⚠️ Démonstrateur : avec de vrais patients, il faut un contrat de traitement des
// données (LPD) avant d'envoyer quoi que ce soit à une API externe.
//
// Clé : variable d'environnement LLM_API_KEY (jamais dans le code ni sur GitHub).
import { Analyse, type ClientLLM, STATUTS, type StatutSymptome } from "./base.js";

const URL_API = "https://api.anthropic.com/v1/messages";
const VERSION_API = "2023-06-01";
const DELAI_MS = 8000; // au-delà, on continue sans le LLM : le patient n'attend pas

const CONSIGNES = `Tu es un module d'analyse pour un assistant d'accueil en télémédecine suisse.
Tu ne poses AUCUN diagnostic et tu ne donnes AUCUN conseil : tu analyses seulement le texte.

Le patient écrit en allemand (souvent suisse-allemand), français ou anglais, parfois avec
des fautes. Repère les signes d'alerte de la liste ci-dessous, et seulement ceux-là.
Pour chacun, indique son temps :
- "present" : le patient l'a maintenant (« j'ai », « ich habe », « mir isch schwindlig ») ;
- "passe"   : SEULEMENT si le patient dit clairement que c'est terminé maintenant
              (« j'avais mal mais c'est passé », « jetzt nicht mehr ») ;
- "nie"     : le patient dit qu'il ne l'a pas (« pas de fièvre », « keine Atemnot »).
Attention : les patients racontent souvent le DÉBUT au passé (« j'ai eu mal hier »,
« gestern hatte ich Schmerzen ») alors que ça continue. Un verbe au passé ou un mot comme
« hier » ne suffit pas : sans phrase claire disant que c'est fini, choisis "present".
En cas de doute entre present et passe, choisis "present".
Le texte peut parler d'un proche (enfant, parent) : analyse les signes de cette personne.

Liste des signes (identifiant : description) :
{liste}

Réponds UNIQUEMENT par un objet JSON, sans texte autour, par exemple :
{"symptomes": {"douleur_thoracique": "present", "fievre": "nie"}}
Si aucun signe de la liste n'est mentionné : {"symptomes": {}}`;

const CONSIGNES_ACTUEL = `Tu es un module d'analyse pour un assistant d'accueil en télémédecine.
On a demandé au patient si ces signes sont présents EN CE MOMENT : {signes}.
Classe sa réponse :
- "present" : oui, c'est maintenant, ou ça continue, ou ça revient ;
- "passe"   : non, c'est terminé, il n'a plus ces signes maintenant (il le dit clairement) ;
- "inconnu" : la réponse n'est pas claire.
Attention : raconter le début au passé (« ça a commencé hier », « gestern hatte ich ») ne veut
pas dire que c'est fini. « J'ai plus mal » est ambigu (davantage ? ou plus du tout ?) : "inconnu".
En cas de doute, réponds "inconnu".
Réponds UNIQUEMENT par un objet JSON : {"reponse": "present"}`;

export type Envoyer = (corps: Record<string, unknown>) => Promise<Record<string, unknown>>;

export class ErreurHttp extends Error {
  constructor(public code: number, public detail: string) {
    super(`HTTP ${code} : ${detail}`);
  }
}

export class ClientClaude implements ClientLLM {
  private cle: string | undefined;
  private envoyer: Envoyer;
  derniereErreur: string | null = null; // pour le diagnostic (journal de la fonction)

  /** envoyer : fonction d'envoi remplaçable (tests sans réseau). */
  constructor(public modele: string, cle?: string, envoyer?: Envoyer) {
    this.cle = cle ?? process.env.LLM_API_KEY;
    if (!this.cle && !envoyer) throw new Error("Clé API manquante : définir la variable d'environnement LLM_API_KEY");
    this.envoyer = envoyer ?? ((corps) => this.envoyerHttp(corps));
  }

  async analyser(message: string, symptomesConnus: Record<string, string>, _langue: string): Promise<Analyse> {
    const liste = Object.keys(symptomesConnus).sort().map((id) => `- ${id} : ${symptomesConnus[id]}`).join("\n");
    const donnees = await this.demander(CONSIGNES.replace("{liste}", () => liste), message, 2000);
    const symptomes = donnees?.symptomes;
    if (!symptomes || typeof symptomes !== "object" || Array.isArray(symptomes)) return new Analyse();
    // Seuls les identifiants connus et les statuts prévus sont gardés : le LLM ne peut rien inventer
    const gardes: Record<string, StatutSymptome> = {};
    for (const [s, t] of Object.entries(symptomes as Record<string, unknown>)) {
      if (s in symptomesConnus && STATUTS.includes(t as StatutSymptome)) gardes[s] = t as StatutSymptome;
    }
    return new Analyse(gardes);
  }

  async symptomeActuel(reponse: string, symptomes: string[], _langue: string) {
    const donnees = await this.demander(CONSIGNES_ACTUEL.replace("{signes}", () => symptomes.join(", ")), reponse, 1000);
    const valeur = donnees?.reponse;
    return valeur === "present" || valeur === "passe" ? valeur : null;
  }

  /** Renvoie le JSON de la réponse, ou null en cas de problème (on continue sans LLM). */
  private async demander(consignes: string, message: string, maxTokens: number): Promise<Record<string, unknown> | null> {
    const corps = {
      model: this.modele,
      max_tokens: maxTokens,
      // pas de « temperature » : Haiku 5.5 réfléchit (mode adaptatif), ce qui l'interdit (erreur 400)
      // consignes identiques d'un appel à l'autre : mises en cache (moins cher, plus rapide)
      system: [{ type: "text", text: consignes, cache_control: { type: "ephemeral" } }],
      messages: [{ role: "user", content: message }],
    };
    try {
      const reponse = await this.envoyer(corps);
      const contenu = (reponse.content as { type?: string; text?: string }[] | undefined) ?? [];
      const texte = contenu.filter((b) => b.type === "text").map((b) => b.text ?? "").join("");
      const trouve = /\{[\s\S]*\}/.exec(texte); // tolère un texte autour du JSON
      this.derniereErreur = null;
      const valeur = trouve ? JSON.parse(trouve[0]) : null;
      return valeur && typeof valeur === "object" ? valeur : null;
    } catch (erreur) {
      this.derniereErreur = erreur instanceof Error ? `${erreur.name}: ${erreur.message}` : String(erreur);
      console.warn(`LLM indisponible, mots-clés seuls : ${this.derniereErreur}`);
      return null;
    }
  }

  private async envoyerHttp(corps: Record<string, unknown>): Promise<Record<string, unknown>> {
    const reponse = await fetch(URL_API, {
      method: "POST",
      headers: { "x-api-key": this.cle!, "anthropic-version": VERSION_API, "content-type": "application/json" },
      body: JSON.stringify(corps),
      signal: AbortSignal.timeout(DELAI_MS),
    });
    if (!reponse.ok) { // l'API explique la raison dans le corps
      let detail = reponse.statusText;
      try {
        detail = ((await reponse.json()) as { error?: { message?: string } }).error?.message || detail;
      } catch { /* pas de JSON */ }
      throw new ErreurHttp(reponse.status, detail);
    }
    return (await reponse.json()) as Record<string, unknown>;
  }
}
