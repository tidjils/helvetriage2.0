import { describe, expect, it } from "vitest";
import { creerRouteur } from "../server/routes.js";
import { nouveauService } from "./aide.js";

function api() {
  const routeur = creerRouteur(nouveauService(), { motDePasseAdmin: "admin-secret-123" });
  return async (methode: string, chemin: string, corps?: unknown, jeton?: string) => {
    const headers: Record<string, string> = { "content-type": "application/json" };
    if (jeton) headers.authorization = `Bearer ${jeton}`;
    const r = await routeur(new Request(`http://local${chemin}`, {
      method: methode, headers, body: corps === undefined ? undefined : JSON.stringify(corps),
    }));
    const texte = new TextDecoder("utf-8", { ignoreBOM: true }).decode(await r.arrayBuffer());
    let json: any = null;
    try { json = JSON.parse(texte); } catch { /* CSV */ }
    return { statut: r.status, json, texte };
  };
}

describe("API HTTP", () => {
  it("chat patient de bout en bout", async () => {
    const appel = api();
    expect((await appel("GET", "/api/sante")).json.statut).toBe("ok");
    const { json: n } = await appel("POST", "/api/conversations", { langue: "fr" });
    expect(n.message).toContain("respire");
    const r = await appel("POST", `/api/conversations/${n.id}/messages`, { texte: "non" });
    expect(r.json).toMatchObject({ terminee: true, niveau: "rouge" });
    expect((await appel("POST", "/api/conversations/xyz/messages", { texte: "oui" })).statut).toBe(404);
    expect((await appel("POST", "/api/conversations", { langue: "it" })).statut).toBe(400);
    expect((await appel("POST", `/api/conversations/${n.id}/messages`, { texte: "x".repeat(2001) })).statut).toBe(422);
  });

  it("routes du personnel protégées, admin seul pour les comptes", async () => {
    const appel = api();
    expect((await appel("GET", "/api/fiches")).statut).toBe(401);
    expect((await appel("POST", "/api/auth/connexion", { identifiant: "admin", mot_de_passe: "faux" })).statut).toBe(401);
    const { json: session } = await appel("POST", "/api/auth/connexion", { identifiant: "admin", mot_de_passe: "admin-secret-123" });
    const jeton = session.jeton;
    expect((await appel("GET", "/api/auth/moi", undefined, jeton)).json.role).toBe("admin");
    expect((await appel("GET", "/api/fiches?langue=fr", undefined, jeton)).json).toEqual([]);
    expect((await appel("GET", "/api/statistiques?jours=3", undefined, jeton)).json.par_jour).toHaveLength(3);
    expect((await appel("GET", "/api/agenda?jours=abc", undefined, jeton)).statut).toBe(422);
    const csv = await appel("GET", "/api/export.csv", undefined, jeton);
    expect(csv.texte.startsWith("\uFEFFid;")).toBe(true);
    const { json: u } = await appel("POST", "/api/utilisateurs",
      { identifiant: "op", nom: "Opé", role: "operateur", mot_de_passe: "motdepasse1" }, jeton);
    expect(u.role).toBe("operateur");
    expect((await appel("PUT", `/api/utilisateurs/${session.utilisateur.id}`, { actif: false }, jeton)).statut).toBe(400);
    const { json: s2 } = await appel("POST", "/api/auth/connexion", { identifiant: "op", mot_de_passe: "motdepasse1" });
    expect((await appel("GET", "/api/utilisateurs", undefined, s2.jeton)).statut).toBe(403);
    await appel("POST", "/api/auth/deconnexion", undefined, s2.jeton);
    expect((await appel("GET", "/api/auth/moi", undefined, s2.jeton)).statut).toBe(401);
  });
});
