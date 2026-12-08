// Génère des cas FICTIFS variés et les écrit dans data/demo/cas_demo.yaml.
//   npm run demo:generer                 # 40 cas
//   npm run demo:generer -- 100          # 100 cas
//   npm run demo:generer -- 100 --graine 7   # même graine = mêmes cas
// Ensuite : npm run demo:remplir (joue les cas dans l'assistant).
// Scénarios, noms, adresses : scripts/scenarios-demo.json (modifiable). Aucune vraie personne.
import { readFileSync, writeFileSync } from "node:fs";
import { stringify } from "yaml";

const D = JSON.parse(readFileSync(new URL("./scenarios-demo.json", import.meta.url), "utf8"));
type Sc = Record<string, any>;

const args = process.argv.slice(2);
const nombre = Number(args.find((a) => /^\d+$/.test(a) && args[args.indexOf(a) - 1] !== "--graine") ?? 40);
const iGraine = args.indexOf("--graine");
let graine = iGraine >= 0 ? Number(args[iGraine + 1]) : Math.floor(Math.random() * 2 ** 31);
const hasard = () => { // générateur reproductible (mulberry32)
  graine = (graine + 0x6d2b79f5) | 0;
  let t = Math.imul(graine ^ (graine >>> 15), 1 | graine);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const entre = (a: number, b: number) => a + Math.floor(hasard() * (b - a + 1));
const un = <T>(l: T[]) => l[Math.floor(hasard() * l.length)];
const pondere = <T>(l: T[], poids: number[]) => {
  let r = hasard() * poids.reduce((a, b) => a + b, 0);
  for (let i = 0; i < l.length; i++) if ((r -= poids[i]) < 0) return l[i];
  return l[l.length - 1];
};
const d2 = (n: number) => String(n).padStart(2, "0");

function dateNaissance(enfant: boolean, bebe: boolean): string {
  const jours = bebe ? entre(20, 80) : enfant ? entre(200, 365 * 10) : entre(365 * 18, 365 * 88);
  const d = new Date(Date.now() - jours * 86400000);
  return `${d2(d.getDate())}.${d2(d.getMonth() + 1)}.${d.getFullYear()}`;
}

function reponsesDuCas(sc: Sc, langue: string) {
  const m = D.MOTS[langue];
  const femme = sc.sexe === "femme" || (sc.sexe === undefined && hasard() < 0.5);
  const enfant = !!(sc.enfant || sc.bebe);
  const canton = sc.touriste ?? pondere(Object.keys(D.ADRESSES), [4, 4, 3, 2, 2, 2, 3]);
  const nom = un(D.NOMS as string[]), prenom = un((femme ? D.PRENOMS_F : D.PRENOMS_M) as string[]);
  const appareils = ({ tension: m.appareils_tension, temp: m.appareils_temp } as Sc)[sc.appareils] ?? m.aucun;
  return {
    urgence_immediate: sc.securite === "non" ? m.non : m.oui,
    telephone: `07${entre(5, 9)} ${entre(100, 999)} ${entre(10, 99)} ${entre(10, 99)}`,
    motif_texte: sc.motif?.[langue] ?? "?",
    en_suisse: sc.etranger ? m.non : m.oui,
    localisation_texte: un(D.ADRESSES[canton] as string[]),
    assure_suisse: sc.touriste ? m.non : m.oui,
    nom, prenom,
    date_naissance: dateNaissance(enfant, !!sc.bebe),
    age: "40",
    sexe: enfant ? (femme ? m.fille : m.garcon) : femme ? m.femme : m.homme,
    email: hasard() < 0.7 ? `${prenom}.${nom}@beispiel.ch`.toLowerCase() : m.aucun,
    debut: un(m.debut as string[]),
    intensite: String(sc.intensite ?? entre(2, 6)),
    evolution: un(m.evolution as string[]),
    deplacement_sans_aide: sc.deplacement === "non" ? m.non : m.oui, // complément en cas de vertige
    actuel: sc.passe ? m.non : m.oui, // « est-ce en ce moment ? »
    appareils,
    pas: sc.pas ?? "125", pad: "80", fc: sc.fc ?? "78",
    temperature: sc.temperature ?? "37.2", spo2: "97", glycemie: "5.5",
    antecedents: un([m.aucun, "Asthma", "Diabetes Typ 2", "Bluthochdruck", m.aucun]),
    traitements: un([m.aucun, "Ibuprofen", "Metformin", m.aucun]),
    allergies: un([m.aucun, m.aucun, "Penicillin"]),
    grossesse: m.non,
    remarques: m.non,
  };
}

const cas = Array.from({ length: nombre }, () => {
  const sc: Sc = pondere(D.SCENARIOS, D.SCENARIOS.map((s: Sc) => s.poids));
  let langue = pondere(["de", "fr", "en"], [6, 3, 1]);
  if (sc.touriste || sc.etranger) langue = un(["de", "fr", "en", "en"]);
  const c: Sc = {
    scenario: sc.nom, langue, jours_passes: entre(0, 13), reponses: reponsesDuCas(sc, langue),
    // fin du parcours non urgent : 1er créneau, puis la carte (ou « pas sur moi »)
    carte: hasard() < 0.8 ? "807560" + Array.from({ length: 14 }, () => entre(0, 9)).join("") : D.MOTS[langue].pas_carte,
  };
  if (hasard() < 0.5) c.statut = un(D.STATUTS as string[]);
  if (hasard() < 0.3) c.note = un(D.NOTES as string[]);
  return c;
});

const maintenant = new Date();
const entete = `# Cas FICTIFS générés par scripts/generer-cas-demo.ts le ${d2(maintenant.getDate())}.${d2(maintenant.getMonth() + 1)}.${maintenant.getFullYear()}\n`
  + `# ${cas.length} cas. Modifiable à la main. Rejouer : npm run demo:remplir\n\n`;
writeFileSync("data/demo/cas_demo.yaml", entete + stringify({ cas }, { lineWidth: 110 }));
console.log(`${cas.length} cas écrits dans data/demo/cas_demo.yaml`);
