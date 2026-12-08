// Outils de test : un service avec une base en mémoire, et des réponses selon la question posée.
import { chargerContenus } from "../server/donnees.js";
import { MagasinMemoire } from "../server/magasin.js";
import { ServiceConversations } from "../server/service.js";

// Jeudi 3 décembre 2026, 14h05 (heure suisse)
export const JEUDI = Date.UTC(2026, 11, 3, 13, 5);

export function nouveauService(horloge = () => JEUDI) {
  return new ServiceConversations({ magasin: new MagasinMemoire(), llm: null, source: null, horloge });
}

export const REPONSES_PAR_DEFAUT: Record<string, string> = {
  urgence_immediate: "ja", telephone: "079 123 45 67", motif_texte: "Halsweh", en_suisse: "ja",
  localisation_texte: "Bern", assure_suisse: "ja", nom: "Muster", prenom: "Anna", date_naissance: "14.03.1965",
  age: "60", sexe: "Frau", email: "anna.muster@beispiel.ch", debut: "seit gestern", intensite: "3",
  evolution: "gleich", deplacement_sans_aide: "ja", appareils: "keine", pas: "120", pad: "80", fc: "70",
  temperature: "37", spo2: "98", glycemie: "5", antecedents: "keine", traitements: "keine", allergies: "keine",
  grossesse: "nein", remarques: "nein",
};

/** La question en cours (champ), ou null si l'échange n'est plus au recueil. */
export async function champCourant(s: ServiceConversations, id: string): Promise<string | null> {
  const ligne = await s.base.conversation(id);
  if (!ligne?.etat || ligne.etat.phase !== "recueil" || ligne.etat.terminee) return null;
  return chargerContenus(ligne.langue)[0].questions[ligne.etat.index].champ;
}

/** Répond à chaque question jusqu'à la fin du recueil (ou de l'échange). */
export async function repondreJusqua(s: ServiceConversations, id: string, reponses: Record<string, string> = {}) {
  const toutes = { ...REPONSES_PAR_DEFAUT, ...reponses };
  let tour = null;
  for (let i = 0; i < 60; i++) {
    const champ = await champCourant(s, id);
    if (champ === null) return tour;
    tour = await s.envoyer(id, toutes[champ]);
  }
  throw new Error("trop de tours");
}
