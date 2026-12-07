// Connexion du personnel : comptes, mots de passe, rôles et « jetons ».
//
// 1. l'administrateur crée un compte (identifiant + mot de passe + rôle) ;
// 2. le mot de passe n'est JAMAIS stocké tel quel : seulement son « empreinte »
//    (PBKDF2-SHA256, salé, 200 000 tours) ;
// 3. à la connexion, on recalcule l'empreinte et on compare (à temps constant) ;
// 4. si c'est bon, le serveur donne un JETON (long code aléatoire) valable 12 heures ;
// 5. après 5 erreurs, le compte est bloqué 5 minutes (contre les essais au hasard).
//
// Rôles : operateur et medecin voient les cas, l'agenda, les statistiques ;
// admin gère en plus les comptes.
import { pbkdf2Sync, randomBytes, timingSafeEqual } from "node:crypto";
import { ErreurValeur, type Stockage, type UtilisateurStocke } from "./stockage.js";

export const ROLES = ["operateur", "medecin", "admin"] as const;
const TOURS = 200_000;
const DUREE_JETON_MS = 12 * 3600 * 1000;
const MAX_ECHECS = 5;
const BLOCAGE_MS = 300 * 1000;
const LONGUEUR_MIN = 8;

export class ErreurConnexion extends Error {}

export interface UtilisateurPublic {
  id: number;
  identifiant: string;
  nom: string;
  role: string;
  actif: boolean;
}

export function hacher(motDePasse: string, sel: Buffer = randomBytes(16)): string {
  const empreinte = pbkdf2Sync(motDePasse, sel, TOURS, 32, "sha256");
  return `pbkdf2_sha256$${TOURS}$${sel.toString("hex")}$${empreinte.toString("hex")}`;
}

export function verifier(motDePasse: string, stocke: string): boolean {
  const parties = stocke.split("$");
  if (parties.length !== 4) return false;
  const [, tours, sel, empreinte] = parties;
  if (!/^\d+$/.test(tours) || !/^([0-9a-f]{2})*$/i.test(sel) || !/^([0-9a-f]{2})+$/i.test(empreinte)) return false;
  const attendu = Buffer.from(empreinte, "hex");
  const calcul = pbkdf2Sync(motDePasse, Buffer.from(sel, "hex"), Number(tours), attendu.length, "sha256");
  return timingSafeEqual(calcul, attendu);
}

/** Ce qu'on peut montrer d'un utilisateur (jamais le mot de passe). */
const publique = (u: UtilisateurStocke): UtilisateurPublic =>
  ({ id: u.id, identifiant: u.identifiant, nom: u.nom, role: u.role, actif: u.actif });

const motDePasseAleatoire = () => randomBytes(9).toString("base64url");
const enc = encodeURIComponent;

export class Authentification {
  constructor(private base: Stockage, private horloge: () => number = Date.now) {}

  private get m() {
    return this.base.magasin;
  }

  // -- Comptes ------------------------------------------------------------------
  async creer(identifiantBrut: string, nom: string, role: string, motDePasse: string): Promise<UtilisateurPublic> {
    const identifiant = identifiantBrut.trim().toLowerCase();
    if (!(ROLES as readonly string[]).includes(role)) throw new ErreurValeur(`rôle inconnu : ${role}`);
    if (!identifiant || motDePasse.length < LONGUEUR_MIN) {
      throw new ErreurValeur(`identifiant obligatoire, mot de passe d'au moins ${LONGUEUR_MIN} caractères`);
    }
    if (await this.m.lire(`utilisateurs-identifiant/${enc(identifiant)}`) !== null) {
      throw new ErreurValeur("cet identifiant existe déjà");
    }
    const id = await this.base.prochainId("utilisateurs");
    if (!await this.m.ecrire(`utilisateurs-identifiant/${enc(identifiant)}`, id, { siNouveau: true })) {
      throw new ErreurValeur("cet identifiant existe déjà");
    }
    const u: UtilisateurStocke = {
      id, identifiant, nom: nom.trim() || identifiant, role, mot_de_passe: hacher(motDePasse), actif: true,
      cree_le: this.base.maintenant(),
    };
    await this.m.ecrire(`utilisateurs/${id}`, u);
    return publique(u);
  }

  private stocke(id: number): Promise<UtilisateurStocke | null> {
    return this.m.lire<UtilisateurStocke>(`utilisateurs/${id}`);
  }

  async utilisateur(id: number): Promise<UtilisateurPublic | null> {
    const u = await this.stocke(id);
    return u && publique(u);
  }

  async lister(): Promise<UtilisateurPublic[]> {
    const cles = await this.m.lister("utilisateurs/");
    const tous = (await Promise.all(cles.map((c) => this.m.lire<UtilisateurStocke>(c)))).filter((u) => u !== null);
    return tous.sort((a, b) => (a.identifiant < b.identifiant ? -1 : a.identifiant > b.identifiant ? 1 : 0)).map(publique);
  }

  async modifier(id: number, role?: string | null, actif?: boolean | null, motDePasse?: string | null): Promise<UtilisateurPublic | null> {
    if (role != null && !(ROLES as readonly string[]).includes(role)) throw new ErreurValeur(`rôle inconnu : ${role}`);
    if (motDePasse != null && motDePasse.length < LONGUEUR_MIN) {
      throw new ErreurValeur(`mot de passe d'au moins ${LONGUEUR_MIN} caractères`);
    }
    const u = await this.stocke(id);
    if (!u) return null;
    if (role != null) u.role = role;
    if (actif != null) u.actif = actif;
    if (motDePasse != null) u.mot_de_passe = hacher(motDePasse);
    await this.m.ecrire(`utilisateurs/${id}`, u);
    // compte désactivé ou nouveau mot de passe : toutes les connexions sont fermées
    if (actif === false || motDePasse != null) await this.fermerConnexions(id);
    return publique(u);
  }

  private async fermerConnexions(id: number): Promise<void> {
    for (const cle of await this.m.lister("jetons/")) {
      const j = await this.m.lire<{ utilisateur_id: number }>(cle);
      if (j?.utilisateur_id === id) await this.m.supprimer(cle);
    }
  }

  /**
   * Aucun compte : crée « admin ». Mot de passe = variable ADMIN_MOT_DE_PASSE si elle est
   * définie (Netlify : Site configuration > Environment variables), sinon tiré au hasard
   * et renvoyé (à noter !). Renvoie null si des comptes existent déjà.
   */
  async assurerAdmin(motDePasse?: string): Promise<string | null> {
    if ((await this.m.lister("utilisateurs/")).length) return null;
    const choisi = motDePasse || motDePasseAleatoire();
    try {
      await this.creer("admin", "Administrator", "admin", choisi);
    } catch (e) {
      if (e instanceof ErreurValeur && e.message === "cet identifiant existe déjà") return null; // créé en parallèle
      throw e;
    }
    return choisi;
  }

  /** En cas d'oubli : nouveau mot de passe pour « admin » (recréé si besoin). */
  async reinitialiserAdmin(motDePasse?: string): Promise<string> {
    const choisi = motDePasse || motDePasseAleatoire();
    const id = await this.m.lire<number>("utilisateurs-identifiant/admin");
    if (id !== null) await this.modifier(id, "admin", true, choisi);
    else await this.creer("admin", "Administrator", "admin", choisi);
    return choisi;
  }

  // -- Connexion ------------------------------------------------------------------
  async connecter(identifiantBrut: string, motDePasse: string): Promise<{ jeton: string; utilisateur: UtilisateurPublic }> {
    const identifiant = identifiantBrut.trim().toLowerCase();
    const cleEchecs = `echecs/${enc(identifiant)}`;
    const echecs = (await this.m.lire<{ nombre: number; depuis: number }>(cleEchecs)) ?? { nombre: 0, depuis: 0 };
    const maintenant = this.horloge();
    if (echecs.nombre >= MAX_ECHECS && maintenant - echecs.depuis < BLOCAGE_MS) throw new ErreurConnexion("bloque");
    const id = await this.m.lire<number>(`utilisateurs-identifiant/${enc(identifiant)}`);
    const u = id === null ? null : await this.stocke(id);
    if (!u || !u.actif || !verifier(motDePasse, u.mot_de_passe)) {
      await this.m.ecrire(cleEchecs, { nombre: echecs.nombre < MAX_ECHECS ? echecs.nombre + 1 : 1, depuis: maintenant });
      throw new ErreurConnexion("identifiants"); // même message : on ne dit pas ce qui est faux
    }
    if (echecs.nombre) await this.m.supprimer(cleEchecs);
    const jeton = randomBytes(32).toString("base64url");
    await this.m.ecrire(`jetons/${jeton}`, { utilisateur_id: u.id, expire_le: maintenant + DUREE_JETON_MS });
    return { jeton, utilisateur: publique(u) };
  }

  async utilisateurParJeton(jeton: string | null | undefined): Promise<UtilisateurPublic | null> {
    if (!jeton || !/^[\w-]+$/.test(jeton)) return null;
    const j = await this.m.lire<{ utilisateur_id: number; expire_le: number }>(`jetons/${jeton}`);
    if (!j) return null;
    const u = await this.stocke(j.utilisateur_id);
    if (!u || !u.actif || j.expire_le < this.horloge()) {
      await this.deconnecter(jeton);
      return null;
    }
    return publique(u);
  }

  async deconnecter(jeton: string): Promise<void> {
    if (/^[\w-]+$/.test(jeton)) await this.m.supprimer(`jetons/${jeton}`);
  }
}
