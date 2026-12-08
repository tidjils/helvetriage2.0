// Magasin clé -> valeur JSON, avec écriture conditionnelle (pour les compteurs et
// les réservations, quand deux requêtes arrivent en même temps).
//
// - MagasinMemoire : tests et démonstration locale ;
// - MagasinBlobs   : Netlify Blobs (production), cohérence forte.
import { getStore } from "@netlify/blobs";

export interface Versionne<T> {
  valeur: T;
  version: string;
}

export interface ConditionsEcriture {
  siNouveau?: boolean; // n'écrit que si la clé n'existe pas
  siVersion?: string; // n'écrit que si la valeur n'a pas changé depuis la lecture
}

export interface Magasin {
  lire<T>(cle: string): Promise<T | null>;
  lireVersionne<T>(cle: string): Promise<Versionne<T> | null>;
  /** Renvoie false si une condition n'est pas remplie (rien n'est écrit). */
  ecrire(cle: string, valeur: unknown, conditions?: ConditionsEcriture): Promise<boolean>;
  supprimer(cle: string): Promise<void>;
  lister(prefixe: string): Promise<string[]>;
}

export class MagasinMemoire implements Magasin {
  private donnees = new Map<string, { texte: string; version: number }>();
  private compteur = 0;

  async lire<T>(cle: string): Promise<T | null> {
    const d = this.donnees.get(cle);
    return d ? (JSON.parse(d.texte) as T) : null;
  }

  async lireVersionne<T>(cle: string): Promise<Versionne<T> | null> {
    const d = this.donnees.get(cle);
    return d ? { valeur: JSON.parse(d.texte) as T, version: String(d.version) } : null;
  }

  async ecrire(cle: string, valeur: unknown, c: ConditionsEcriture = {}): Promise<boolean> {
    const actuel = this.donnees.get(cle);
    if (c.siNouveau && actuel) return false;
    if (c.siVersion !== undefined && (!actuel || String(actuel.version) !== c.siVersion)) return false;
    this.donnees.set(cle, { texte: JSON.stringify(valeur), version: ++this.compteur });
    return true;
  }

  async supprimer(cle: string): Promise<void> {
    this.donnees.delete(cle);
  }

  async lister(prefixe: string): Promise<string[]> {
    return [...this.donnees.keys()].filter((c) => c.startsWith(prefixe)).sort();
  }
}

export class MagasinBlobs implements Magasin {
  /** Sans options : contexte de la fonction Netlify. Scripts locaux : siteID + token. */
  constructor(private acces: { siteID: string; token: string } | null = null) {}

  // Recréé à CHAQUE accès : Netlify donne à chaque requête un jeton d'accès temporaire.
  // Garder le magasin d'une requête à l'autre réutiliserait un jeton expiré
  // (« Token expired ») dès que la fonction reste allumée un moment.
  private get store() {
    return getStore({ name: "helvetriage", consistency: "strong", ...(this.acces ?? {}) });
  }

  async lire<T>(cle: string): Promise<T | null> {
    return (await this.store.get(cle, { type: "json" })) as T | null;
  }

  async lireVersionne<T>(cle: string): Promise<Versionne<T> | null> {
    const r = await this.store.getWithMetadata(cle, { type: "json" });
    return r ? { valeur: r.data as T, version: r.etag ?? "" } : null;
  }

  async ecrire(cle: string, valeur: unknown, c: ConditionsEcriture = {}): Promise<boolean> {
    if (c.siNouveau) return (await this.store.setJSON(cle, valeur, { onlyIfNew: true })).modified;
    if (c.siVersion !== undefined) return (await this.store.setJSON(cle, valeur, { onlyIfMatch: c.siVersion })).modified;
    await this.store.setJSON(cle, valeur);
    return true;
  }

  async supprimer(cle: string): Promise<void> {
    await this.store.delete(cle);
  }

  async lister(prefixe: string): Promise<string[]> {
    const { blobs } = await this.store.list({ prefix: prefixe });
    return blobs.map((b) => b.key).sort();
  }
}

/** Lit puis réécrit une valeur sans perdre une écriture concurrente (réessaie si besoin). */
export async function modifier<T>(magasin: Magasin, cle: string, initial: T, changer: (v: T) => T): Promise<T> {
  for (let essai = 0; essai < 20; essai++) {
    const actuel = await magasin.lireVersionne<T>(cle);
    const nouveau = changer(actuel ? actuel.valeur : structuredClone(initial));
    const ok = await magasin.ecrire(cle, nouveau, actuel ? { siVersion: actuel.version } : { siNouveau: true });
    if (ok) return nouveau;
  }
  throw new Error(`écriture impossible (trop d'accès simultanés) : ${cle}`);
}

/** Lit plusieurs clés en parallèle (par paquets). */
export async function lireTout<T>(magasin: Magasin, cles: string[]): Promise<T[]> {
  const resultat: T[] = [];
  for (let i = 0; i < cles.length; i += 50) {
    const paquet = await Promise.all(cles.slice(i, i + 50).map((c) => magasin.lire<T>(c)));
    for (const v of paquet) if (v !== null) resultat.push(v);
  }
  return resultat;
}
