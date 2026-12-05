// Session du personnel : jeton reçu à la connexion + utilisateur connecté.
// Le jeton est gardé dans le navigateur pour rester connecté après un rechargement
// (il expire de toute façon après 12 heures côté serveur).
import { createContext, useContext } from "react";
import { ErreurConnexionRequise, type Utilisateur } from "./api";

const CLE = "vorkonsultation.jeton";

export function jetonMemorise(): string | null {
  try {
    return localStorage.getItem(CLE);
  } catch {
    return null;
  }
}

export function memoriserJeton(jeton: string | null) {
  try {
    if (jeton) localStorage.setItem(CLE, jeton);
    else localStorage.removeItem(CLE);
  } catch {
    /* navigation privée : on reste connecté seulement pendant la visite */
  }
}

export interface Session {
  jeton: string;
  utilisateur: Utilisateur;
  // À appeler dans chaque « catch » : déconnecte si le jeton a expiré
  gererErreur: (erreur: unknown) => void;
}

export const SessionContexte = createContext<Session | null>(null);

export function useSession(): Session {
  const s = useContext(SessionContexte);
  if (!s) throw new Error("useSession hors d'une session");
  return s;
}

export const estConnexionRequise = (e: unknown) => e instanceof ErreurConnexionRequise;
