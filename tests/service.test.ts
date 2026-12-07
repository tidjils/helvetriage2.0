import { describe, expect, it } from "vitest";
import { hacher, verifier } from "../server/auth.js";
import { MagasinMemoire } from "../server/magasin.js";
import { ConversationIntrouvable, ServiceConversations } from "../server/service.js";
import { JEUDI, nouveauService, repondreJusqua } from "./aide.js";

const CARTE = "80756012345678901234";

async function parcours(s: ServiceConversations, reponses: Record<string, string> = {}, carte = true) {
  const id = (await s.creer("de")).id;
  await repondreJusqua(s, id, { sexe: "Frau", ...reponses });
  await s.envoyer(id, "1"); // 1er créneau
  await s.envoyer(id, carte ? CARTE : "nicht dabei");
  return id;
}

describe("service", () => {
  it("crée en allemand par défaut", async () => {
    const n = await nouveauService().creer();
    expect(n.urgence).toBe("144");
    expect(n.message).toContain("Bewusstsein");
  });

  it("met les urgences en premier", async () => {
    const s = nouveauService();
    const calme = (await s.creer()).id;
    await s.envoyer(calme, "ja");
    const urgent = (await s.creer()).id;
    const r = await s.envoyer(urgent, "nein");
    expect(r.terminee && r.niveau === "rouge").toBe(true);
    const fiches = await s.listeFiches();
    expect(fiches.map((f) => f.id)).toEqual([urgent, calme]);
    expect(fiches[0].niveau_libelle).toBe("ROT");
  });

  it("donne une fiche détaillée", async () => {
    const s = nouveauService();
    const id = (await s.creer()).id;
    await s.envoyer(id, "nein");
    const f = await s.fiche(id);
    expect(f.regles[0].description).toBe("Atmung nicht normal oder bewusstlos");
    expect(f.texte).toContain("VORKONSULTATIONSBERICHT");
    expect(f.transcription.length).toBeGreaterThanOrEqual(3);
  });

  it("refuse une conversation inconnue", async () => {
    await expect(nouveauService().envoyer("inconnu", "ja")).rejects.toBeInstanceOf(ConversationIntrouvable);
  });

  it("garde tout entre deux démarrages (même base)", async () => {
    const magasin = new MagasinMemoire();
    const avant = new ServiceConversations({ magasin, llm: null, horloge: () => JEUDI });
    const id = await parcours(avant);
    const rdv = (await avant.fiche(id)).patient.rendez_vous;
    const apres = new ServiceConversations({ magasin, llm: null, horloge: () => JEUDI });
    expect((await apres.listeFiches()).map((f) => f.id)).toEqual([id]);
    const f = await apres.fiche(id, "fr");
    expect(f.patient.nom).toBe("Muster");
    expect(f.patient.carte_assurance).toBe(CARTE);
    expect(f.niveau_libelle).toBe("NON CLASSÉ");
    expect(f.statut).toBe("a_rappeler");
    // le créneau réservé n'est plus proposé à un autre patient
    const autre = (await apres.creer("de")).id;
    const tour = await repondreJusqua(apres, autre);
    expect(rdv).toBe("2026-12-03T14:40:00+01:00");
    expect(tour!.choix[0].libelle).toBe("Do, 03.12. um 15:00");
  });

  it("retrouve le même patient et son historique", async () => {
    const s = nouveauService();
    const premier = await parcours(s, { motif_texte: "Halsweh" });
    const second = await parcours(s, { motif_texte: "Rückenschmerzen", nom: "  muster ", prenom: "ANNA" });
    const f1 = await s.fiche(premier), f2 = await s.fiche(second);
    expect(f1.patient_id).not.toBeNull();
    expect(f1.patient_id).toBe(f2.patient_id);
    expect(f2.historique.map((h) => h.motif)).toEqual(["Halsweh"]);
  });

  it("change le statut et ajoute des notes", async () => {
    const s = nouveauService();
    const id = await parcours(s);
    await s.changerStatut(id, "traite");
    const notes = await s.ajouterNote(id, "Dr. Weber", "Rückruf erledigt.");
    const f = await s.fiche(id);
    expect(f.statut).toBe("traite");
    expect(f.notes[0].auteur).toBe("Dr. Weber");
    expect(notes).toEqual(f.notes);
    await expect(s.changerStatut(id, "n_importe_quoi")).rejects.toThrow();
    await expect(s.ajouterNote(id, "x", "   ")).rejects.toThrow();
  });

  it("met les cas traités en bas de liste", async () => {
    const s = nouveauService();
    const a = await parcours(s), b = await parcours(s, { nom: "Meier" });
    await s.changerStatut(b, "traite");
    expect((await s.listeFiches()).map((f) => f.id)).toEqual([a, b]);
  });

  it("exclut les non-éligibles de la liste mais les compte", async () => {
    const s = nouveauService();
    await parcours(s);
    const etranger = (await s.creer("de")).id;
    let dernier;
    for (const r of ["ja", "079 123 45 67", "Halsweh", "nein"]) dernier = await s.envoyer(etranger, r);
    expect(dernier!.terminee).toBe(true);
    expect(dernier!.options[0].telephone).toBe("112");
    expect(await s.listeFiches()).toHaveLength(1);
    const stats = await s.statistiques();
    expect(stats.total).toBe(2);
    expect(stats.par_acces).toMatchObject({ etranger: 1, resident: 1 });
    expect(stats.patients).toBe(1);
    expect(stats.par_jour.at(-1)).toEqual({ jour: "2026-12-03", nombre: 2 });
  });

  it("donne l'agenda d'équipe et l'export CSV", async () => {
    const s = nouveauService();
    const id = await parcours(s);
    const rappels = await s.agendaEquipe("de");
    expect(rappels.map((r) => r.id)).toEqual([id]);
    expect(rappels[0]).toMatchObject({ nom: "Muster Anna", jour: "2026-12-03", heure: "14:40" });
    const csv = await s.exportCsv("de");
    expect(csv.startsWith("\uFEFFid;cree_le")).toBe(true);
    expect(csv).toContain("Muster;Anna;1965-03-14");
    expect(csv).toContain(CARTE);
  });

  it("vérifie la vraie heure du créneau (fuseau Europe/Zurich, heure d'été)", async () => {
    const s = nouveauService(() => Date.UTC(2026, 6, 2, 8, 0)); // jeudi 2 juillet, 10h00 en Suisse
    const id = (await s.creer("fr")).id;
    const tour = await repondreJusqua(s, id, { urgence_immediate: "oui", en_suisse: "oui", assure_suisse: "oui", sexe: "femme", grossesse: "non", remarques: "non" });
    expect(tour!.choix[0].libelle).toBe("jeu. 02.07 à 10:40");
  });
});

describe("connexion", () => {
  it("ne garde jamais le mot de passe en clair", () => {
    const e = hacher("geheim123");
    expect(e).not.toContain("geheim123");
    expect(verifier("geheim123", e)).toBe(true);
    expect(verifier("falsch", e)).toBe(false);
    expect(hacher("geheim123")).not.toBe(e);
  });

  it("crée l'admin une seule fois", async () => {
    const s = nouveauService();
    const mdp = await s.auth.assurerAdmin();
    expect(mdp).toBeTruthy();
    expect(await s.auth.assurerAdmin()).toBeNull();
    const session = await s.auth.connecter("admin", mdp!);
    expect(session.utilisateur.role).toBe("admin");
    expect((await s.auth.utilisateurParJeton(session.jeton))!.identifiant).toBe("admin");
  });

  it("gère rôles, désactivation et blocage", async () => {
    const s = nouveauService();
    const u = await s.auth.creer("Dr.Weber", "Dr. Weber", "medecin", "sicher-123");
    expect(u.identifiant).toBe("dr.weber");
    expect(u).not.toHaveProperty("mot_de_passe");
    const { jeton } = await s.auth.connecter("dr.weber", "sicher-123");
    await s.auth.modifier(u.id, null, false);
    expect(await s.auth.utilisateurParJeton(jeton)).toBeNull();
    await expect(s.auth.connecter("dr.weber", "sicher-123")).rejects.toThrow();
    await s.auth.modifier(u.id, null, true);
    for (let i = 0; i < 5; i++) await expect(s.auth.connecter("dr.weber", "faux")).rejects.toThrow();
    await expect(s.auth.connecter("dr.weber", "sicher-123")).rejects.toThrow("bloque");
  });

  it("applique les règles des comptes", async () => {
    const s = nouveauService();
    await expect(s.auth.creer("x", "X", "chef", "longmotdepasse")).rejects.toThrow();
    await expect(s.auth.creer("x", "X", "operateur", "court")).rejects.toThrow();
    await s.auth.creer("x", "X", "operateur", "longmotdepasse");
    await expect(s.auth.creer("X", "X", "operateur", "longmotdepasse")).rejects.toThrow("existe déjà");
    expect(await s.auth.utilisateurParJeton("invente")).toBeNull();
  });
});
