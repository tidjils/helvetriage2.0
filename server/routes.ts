// API HTTP : une fine couche autour de ServiceConversations (Request -> Response).
//
// Deux sortes de routes :
// - PATIENT (publiques) : /api/conversations… -> le chat, sans connexion ;
// - PERSONNEL (protégées) : /api/fiches, /api/agenda, /api/statistiques,
//   /api/export.csv, /api/utilisateurs -> il faut un jeton (en-tête
//   « Authorization: Bearer <jeton> »), obtenu avec /api/auth/connexion.
import { ErreurConnexion, type UtilisateurPublic } from "./auth.js";
import { LANGUES } from "./donnees.js";
import { ConversationIntrouvable, type ServiceConversations } from "./service.js";
import { ErreurValeur } from "./stockage.js";

class ErreurHttp extends Error {
  constructor(public statut: number, public detail: string) {
    super(detail);
  }
}

const json = (corps: unknown, statut = 200) =>
  new Response(JSON.stringify(corps), { status: statut, headers: { "content-type": "application/json" } });

type Corps = Record<string, unknown>;

/** Corps JSON attendu ; null si absent et facultatif. */
async function lireCorps(requete: Request, facultatif = false): Promise<Corps | null> {
  const texte = await requete.text();
  if (!texte.trim()) {
    if (facultatif) return null;
    throw new ErreurHttp(422, "corps de la requête manquant");
  }
  let valeur: unknown;
  try {
    valeur = JSON.parse(texte);
  } catch {
    throw new ErreurHttp(422, "JSON invalide");
  }
  if (valeur === null && facultatif) return null;
  if (!valeur || typeof valeur !== "object" || Array.isArray(valeur)) throw new ErreurHttp(422, "objet JSON attendu");
  return valeur as Corps;
}

/** Champ texte (obligatoire sauf si facultatif), avec longueur maximale. */
function texte(corps: Corps, nom: string, max: number | null, facultatif = false): string | null {
  const v = corps[nom];
  if (v === undefined || v === null) {
    if (facultatif) return null;
    throw new ErreurHttp(422, `champ manquant : ${nom}`);
  }
  if (typeof v !== "string") throw new ErreurHttp(422, `texte attendu : ${nom}`);
  if (max !== null && v.length > max) throw new ErreurHttp(422, `${nom} : au plus ${max} caractères`);
  return v;
}

function entier(valeur: string | null, defaut: number): number {
  if (valeur === null) return defaut;
  if (!/^\s*[+-]?\d+\s*$/.test(valeur)) throw new ErreurHttp(422, "nombre entier attendu");
  return parseInt(valeur, 10);
}

const borne = (x: number, min: number, max: number) => Math.max(min, Math.min(x, max));

export function creerRouteur(service: ServiceConversations, options: { motDePasseAdmin?: string } = {}) {
  let adminVerifie = false;

  /** Premier démarrage : compte administrateur créé automatiquement. */
  async function assurerAdmin() {
    if (adminVerifie) return;
    const motDePasse = await service.auth.assurerAdmin(options.motDePasseAdmin);
    adminVerifie = true;
    if (motDePasse && !options.motDePasseAdmin) {
      console.log(`PREMIER DÉMARRAGE : compte « admin » créé, mot de passe : ${motDePasse} (notez-le)`);
    }
  }

  const jetonDe = (requete: Request) => requete.headers.get("authorization")?.replace(/^Bearer /, "").trim() || null;

  /** Vérifie le jeton envoyé par le site ; sinon 401 (« connectez-vous »). */
  async function personnel(requete: Request): Promise<UtilisateurPublic> {
    const u = await service.auth.utilisateurParJeton(jetonDe(requete));
    if (!u) throw new ErreurHttp(401, "connexion requise");
    return u;
  }

  async function admin(requete: Request): Promise<UtilisateurPublic> {
    const u = await personnel(requete);
    if (u.role !== "admin") throw new ErreurHttp(403, "réservé à l'administrateur");
    return u;
  }

  async function traiter(requete: Request): Promise<Response> {
    const url = new URL(requete.url);
    const chemin = url.pathname.replace(/\/+$/, "");
    const m = requete.method.toUpperCase();
    const q = (nom: string) => url.searchParams.get(nom);
    let r: RegExpExecArray | null;

    // -- Patient (public) --
    if (chemin === "/api/sante" && m === "GET") {
      return json({ statut: "ok", langue: service.langue, langues: LANGUES, llm: service.llm !== null });
    }
    if (chemin === "/api/conversations" && m === "POST") {
      const corps = await lireCorps(requete, true);
      return json(await service.creer(corps ? texte(corps, "langue", null, true) : null));
    }
    if ((r = /^\/api\/conversations\/([^/]+)\/messages$/.exec(chemin)) && m === "POST") {
      const corps = (await lireCorps(requete))!;
      return json(await service.envoyer(decodeURIComponent(r[1]), texte(corps, "texte", 2000)!));
    }

    // -- Connexion du personnel --
    if (chemin === "/api/auth/connexion" && m === "POST") {
      await assurerAdmin();
      const corps = (await lireCorps(requete))!;
      try {
        return json(await service.auth.connecter(texte(corps, "identifiant", 100)!, texte(corps, "mot_de_passe", 200)!));
      } catch (e) {
        if (!(e instanceof ErreurConnexion)) throw e;
        if (e.message === "bloque") throw new ErreurHttp(429, "trop d'essais, réessayez dans 5 minutes");
        throw new ErreurHttp(401, "identifiant ou mot de passe incorrect");
      }
    }
    if (chemin === "/api/auth/deconnexion" && m === "POST") {
      const jeton = jetonDe(requete);
      if (jeton) await service.auth.deconnecter(jeton);
      return json({ ok: true });
    }
    if (chemin === "/api/auth/moi" && m === "GET") return json(await personnel(requete));

    // -- Personnel : cas, fiches, notes, statut --
    if (chemin === "/api/fiches" && m === "GET") {
      await personnel(requete);
      return json(await service.listeFiches(q("langue")));
    }
    if ((r = /^\/api\/fiches\/([^/]+)$/.exec(chemin)) && m === "GET") {
      await personnel(requete);
      return json(await service.fiche(decodeURIComponent(r[1]), q("langue")));
    }
    if ((r = /^\/api\/fiches\/([^/]+)\/statut$/.exec(chemin)) && m === "PUT") {
      await personnel(requete);
      const corps = (await lireCorps(requete))!;
      await service.changerStatut(decodeURIComponent(r[1]), texte(corps, "statut", null)!);
      return json({ ok: true });
    }
    if ((r = /^\/api\/fiches\/([^/]+)\/notes$/.exec(chemin)) && m === "POST") {
      const u = await personnel(requete);
      const corps = (await lireCorps(requete))!;
      return json(await service.ajouterNote(decodeURIComponent(r[1]), u.nom, texte(corps, "texte", 4000)!));
    }

    // -- Personnel : agenda, statistiques, export --
    if (chemin === "/api/agenda" && m === "GET") {
      await personnel(requete);
      return json(await service.agendaEquipe(q("langue"), borne(entier(q("jours"), 7), 1, 31)));
    }
    if (chemin === "/api/statistiques" && m === "GET") {
      await personnel(requete);
      return json(await service.statistiques(borne(entier(q("jours"), 14), 1, 90)));
    }
    if (chemin === "/api/export.csv" && m === "GET") {
      await personnel(requete);
      return new Response(await service.exportCsv(q("langue")), {
        headers: {
          "content-type": "text/csv; charset=utf-8",
          "content-disposition": 'attachment; filename="helvetriage.csv"',
        },
      });
    }

    // -- Administrateur : comptes --
    if (chemin === "/api/utilisateurs" && m === "GET") {
      await admin(requete);
      return json(await service.auth.lister());
    }
    if (chemin === "/api/utilisateurs" && m === "POST") {
      await admin(requete);
      const c = (await lireCorps(requete))!;
      return json(await service.auth.creer(texte(c, "identifiant", 100)!, texte(c, "nom", 200)!,
        texte(c, "role", null)!, texte(c, "mot_de_passe", 200)!));
    }
    if ((r = /^\/api\/utilisateurs\/([^/]+)$/.exec(chemin)) && m === "PUT") {
      const moiMeme = await admin(requete);
      const id = entier(decodeURIComponent(r[1]), 0);
      const c = (await lireCorps(requete))!;
      const role = texte(c, "role", null, true);
      const actif = c.actif === undefined || c.actif === null ? null : c.actif;
      if (actif !== null && typeof actif !== "boolean") throw new ErreurHttp(422, "actif : vrai ou faux attendu");
      const motDePasse = texte(c, "mot_de_passe", 200, true);
      if (id === moiMeme.id && (actif === false || (role && role !== "admin"))) {
        throw new ErreurHttp(400, "vous ne pouvez pas retirer vos propres droits d'administrateur");
      }
      return json(await service.auth.modifier(id, role, actif, motDePasse));
    }

    throw new ErreurHttp(404, "Not Found");
  }

  return async function routeur(requete: Request): Promise<Response> {
    try {
      return await traiter(requete);
    } catch (e) {
      if (e instanceof ErreurHttp) return json({ detail: e.detail }, e.statut);
      if (e instanceof ConversationIntrouvable) return json({ detail: "introuvable" }, 404);
      if (e instanceof ErreurValeur) return json({ detail: e.message }, 400);
      console.error(e);
      return json({ detail: "erreur interne" }, 500);
    }
  };
}
