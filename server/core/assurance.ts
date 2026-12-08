// Carte d'assurance maladie : 20 chiffres, commence toujours par 807560.
// Pas de vérification en ligne : on enregistre le numéro tel quel (chiffres seuls).

const PREFIXE_CARTE = "807560";
const LONGUEUR_CARTE = 20;

export interface ResultatCarte {
  numero: string; // chiffres seuls
  format_valide: boolean;
  erreur: "longueur" | "prefixe" | null;
}

export function verifierFormat(texte: string): ResultatCarte {
  const chiffres = texte.replace(/\D/g, "");
  if (chiffres.length !== LONGUEUR_CARTE) return { numero: chiffres, format_valide: false, erreur: "longueur" };
  if (!chiffres.startsWith(PREFIXE_CARTE)) return { numero: chiffres, format_valide: false, erreur: "prefixe" };
  return { numero: chiffres, format_valide: true, erreur: null };
}
