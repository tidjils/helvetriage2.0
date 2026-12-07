// Fonction Netlify : toute l'API (/api/*) de Helvetriage.
// Données : Netlify Blobs (magasin « helvetriage »). Variables d'environnement :
// - LLM_API_KEY        : clé Claude (facultative ; sans clé : mots-clés seuls) ;
// - ADMIN_MOT_DE_PASSE : mot de passe du compte « admin » créé au premier démarrage.
import type { Config } from "@netlify/functions";
import { MagasinBlobs } from "../../server/magasin.js";
import { creerRouteur } from "../../server/routes.js";
import { ServiceConversations } from "../../server/service.js";

const routeur = creerRouteur(new ServiceConversations({ magasin: new MagasinBlobs() }), {
  motDePasseAdmin: process.env.ADMIN_MOT_DE_PASSE,
});

export default (requete: Request) => routeur(requete);

export const config: Config = { path: "/api/*" };
