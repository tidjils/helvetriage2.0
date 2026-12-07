// Mot de passe administrateur oublié ? Depuis le dossier du projet :
//   npx tsx scripts/reinitialiser-admin.ts
// Un nouveau mot de passe est créé pour le compte « admin » (base de production) et affiché une fois.
import { ServiceConversations } from "../server/service.js";
import { magasinProduction } from "./acces-netlify.js";

const motDePasse = await new ServiceConversations({ magasin: magasinProduction(), llm: null }).auth.reinitialiserAdmin();
console.log("\nCompte « admin » réinitialisé.");
console.log(`Nouveau mot de passe : ${motDePasse}`);
console.log("Notez-le maintenant. Toutes les anciennes connexions de « admin » sont fermées.\n");
