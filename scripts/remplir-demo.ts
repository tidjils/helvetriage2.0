// Joue les cas FICTIFS de data/demo/cas_demo.yaml dans le VRAI assistant (base de production
// Netlify) : chaque cas passe par les questions, le triage et l'agenda, comme dans le chat.
//
//   npm run demo:remplir                 # joue data/demo/cas_demo.yaml
//   npm run demo:remplir -- autre.yaml
//   npm run demo:remplir -- --vider      # efface TOUS les cas (garde les comptes)
//
// Les cas se génèrent avec : npm run demo:generer
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { chargerContenus } from "../server/donnees.js";
import { ServiceConversations } from "../server/service.js";
import { magasinProduction } from "./acces-netlify.js";

type Cas = { langue: string; reponses: Record<string, unknown>; carte?: string; jours_passes?: number; statut?: string; note?: string };

export async function jouer(service: ServiceConversations, cas: Cas): Promise<string> {
  const id = (await service.creer(cas.langue)).id;
  const questions = chargerContenus(cas.langue)[0].questions;
  for (let i = 0; i < 60; i++) {
    const etat = (await service.base.conversation(id))!.etat!;
    if (etat.terminee) break;
    let message: string;
    if (etat.phase === "creneau") message = "1";
    else if (etat.phase === "actuel") { // boutons « encore maintenant ? »
      const passe = ["nein", "non", "no"].includes(String(cas.reponses.actuel ?? "").toLowerCase());
      message = passe ? "@passe" : "@present";
    } else if (etat.phase === "carte") message = String(cas.carte ?? "nicht dabei");
    else message = String(cas.reponses[questions[etat.index].champ] ?? "");
    await service.envoyer(id, message);
  }
  return id;
}

async function main() {
  const service = new ServiceConversations({ magasin: magasinProduction(), llm: null });
  if (process.argv.includes("--vider")) {
    console.log(`${await service.base.supprimerConversations()} cas effacés (les comptes restent).`);
    return;
  }
  const fichier = process.argv.slice(2).find((a) => /\.ya?ml$/.test(a)) ?? "data/demo/cas_demo.yaml";
  const tous: Cas[] = parse(readFileSync(fichier, "utf8")).cas;
  const auteurs = (await service.auth.lister()).map((u) => u.nom);
  if (!auteurs.length) auteurs.push("Demo");
  for (const [i, cas] of tous.entries()) {
    const id = await jouer(service, cas);
    // place le cas dans le passé (statistiques sur 14 jours)
    const quand = new Date(Date.now() - (cas.jours_passes ?? 0) * 86400000 - Math.random() * 600 * 60000);
    await service.base.dater(id, quand.toISOString().slice(0, 19) + "+00:00");
    if (cas.statut) await service.base.changerStatut(id, cas.statut);
    if (cas.note) await service.base.ajouterNote(id, auteurs[Math.floor(Math.random() * auteurs.length)], cas.note);
    process.stdout.write(`\r${i + 1}/${tous.length} cas joués`);
  }
  const stats = await service.statistiques();
  console.log(`\n\nTerminé. Total : ${stats.total} demandes, ${stats.patients} patients.`);
  console.log("Par urgence :", stats.par_niveau);
  console.log("Par accès   :", stats.par_acces);
}

if (process.argv[1]?.includes("remplir-demo")) await main();
