// Compile les données YAML (règles, symptômes, scripts, textes…) en un seul JSON
// importé par l'API : la fonction Netlify n'a ainsi aucun fichier à lire au démarrage.
//
// YAML 1.1 : même lecture que la version d'origine (PyYAML), par ex. « yes » / « no »
// non guillemetés deviennent des booléens. Les fichiers guillemettent ces mots.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { parse } from "yaml";

const racine = join(dirname(fileURLToPath(import.meta.url)), "..");
const lire = (chemin) => parse(readFileSync(join(racine, chemin), "utf8"), { version: "1.1", merge: true });

/** CSV simple (virgules, guillemets doubles) -> liste d'objets ; null si absent. */
function lireCsv(chemin) {
  if (!chemin || !existsSync(join(racine, chemin))) return null;
  const texte = readFileSync(join(racine, chemin), "utf8").replace(/^\uFEFF/, "");
  const lignes = [];
  let champ = "", ligne = [], guillemets = false;
  for (let i = 0; i < texte.length; i++) {
    const c = texte[i];
    if (guillemets) {
      if (c === '"' && texte[i + 1] === '"') { champ += '"'; i++; }
      else if (c === '"') guillemets = false;
      else champ += c;
    } else if (c === '"') guillemets = true;
    else if (c === ",") { ligne.push(champ); champ = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && texte[i + 1] === "\n") i++;
      ligne.push(champ); champ = "";
      if (ligne.some((x) => x !== "")) lignes.push(ligne);
      ligne = [];
    } else champ += c;
  }
  if (champ !== "" || ligne.length) { ligne.push(champ); lignes.push(ligne); }
  const [entete, ...corps] = lignes;
  return corps.map((l) => Object.fromEntries(entete.map((nom, i) => [nom, l[i] ?? ""])));
}

const settings = lire("config/settings.yaml");
const f = settings.fichiers;
const donnees = {
  settings,
  regles: lire(f.regles),
  symptomes: lire(f.symptomes),
  numeros: lire(f.numeros),
  localites_repli: lire(f.localites_repli),
  localites_csv: lireCsv(f.localites),
  annuaire_csv: lireCsv(settings.orientation?.annuaire),
  langues: Object.fromEntries(["de", "fr", "en"].map((l) => [l, {
    script: lire(`data/${l}/script_recueil.yaml`),
    textes: lire(`data/${l}/textes.yaml`),
  }])),
};

const sortie = join(racine, "server", "generated", "donnees.json");
mkdirSync(dirname(sortie), { recursive: true });
writeFileSync(sortie, JSON.stringify(donnees));
console.log(`Données compilées -> server/generated/donnees.json`);
