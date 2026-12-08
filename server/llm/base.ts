// Interface commune à tous les LLM : on peut changer de fournisseur sans toucher au reste.
//
// Le recueil fonctionne déjà sans LLM (mode guidé, mots-clés). Le LLM apporte :
// - la compréhension des réponses libres (fautes, dialecte, tournures) : il repère
//   les signes d'alerte dans la LISTE FERMÉE de data/symptomes.yaml ;
// - le temps des symptômes : présent, passé, nié ;
// - la compréhension de la réponse à « est-ce en ce moment ? ».
//
// Garde-fous (voir core/conversation.ts) :
// - il ne décide JAMAIS du niveau d'urgence : c'est le rôle du moteur de règles ;
// - il AJOUTE des signes, il n'en retire jamais (les mots-clés restent actifs) ;
// - en cas de panne (réseau, crédits épuisés…), on continue sans lui.

export const STATUTS = ["present", "passe", "nie"] as const;
export type StatutSymptome = (typeof STATUTS)[number];

/** Ce que le LLM a compris d'un message : identifiant -> present | passe | nie. */
export class Analyse {
  constructor(public symptomes: Record<string, StatutSymptome> = {}) {}

  /** Signes mentionnés comme présents ou passés (les signes niés sont ignorés). */
  trouves(): Set<string> {
    return new Set(Object.entries(this.symptomes).filter(([, s]) => s === "present" || s === "passe").map(([id]) => id));
  }
}

export interface ClientLLM {
  /** Signes d'alerte de la liste fermée, avec leur temps. */
  analyser(message: string, symptomesConnus: Record<string, string>, langue: string): Promise<Analyse>;
  /** Réponse à « est-ce en ce moment ? » : "present", "passe" ou null (pas clair). */
  symptomeActuel(reponse: string, symptomes: string[], langue: string): Promise<"present" | "passe" | null>;
}

/** Aucun LLM : mots-clés seuls. */
export class LLMFactice implements ClientLLM {
  async analyser() {
    return new Analyse();
  }
  async symptomeActuel() {
    return null;
  }
}
