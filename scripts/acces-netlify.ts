// Accès à la base de production (Netlify Blobs) depuis un script local.
// - site : NETLIFY_SITE_ID, sinon .netlify/state.json (après « netlify link ») ;
// - jeton : NETLIFY_AUTH_TOKEN, sinon celui de la Netlify CLI (« netlify login »).
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { MagasinBlobs } from "../server/magasin.js";

function configCli(): string | undefined {
  const chemins = [
    join(process.env.APPDATA ?? "", "netlify", "Config", "config.json"),
    join(homedir(), "Library", "Preferences", "netlify", "config.json"),
    join(homedir(), ".config", "netlify", "config.json"),
  ];
  for (const chemin of chemins) {
    if (!existsSync(chemin)) continue;
    const c = JSON.parse(readFileSync(chemin, "utf8"));
    const u = c.users?.[c.userId];
    if (u?.auth?.token) return u.auth.token;
  }
  return undefined;
}

export function magasinProduction(): MagasinBlobs {
  const siteID = process.env.NETLIFY_SITE_ID
    ?? (existsSync(".netlify/state.json") ? JSON.parse(readFileSync(".netlify/state.json", "utf8")).siteId : undefined);
  const token = process.env.NETLIFY_AUTH_TOKEN ?? configCli();
  if (!siteID || !token) {
    console.error("Site Netlify inconnu : lancez « netlify login » puis « netlify link » (ou définissez NETLIFY_SITE_ID et NETLIFY_AUTH_TOKEN).");
    process.exit(1);
  }
  return new MagasinBlobs({ siteID, token });
}
