// Évaluation : mots-clés seuls contre mots-clés + LLM, sur des phrases FICTIVES.
//   npx tsx scripts/evaluer-llm.ts                                  # mots-clés seuls
//   LLM_API_KEY=... npx tsx scripts/evaluer-llm.ts [--modele claude-sonnet-5-5]
// Mesures (data/evaluation/phrases.yaml) : signes manqués, faux signes, temps compris.
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { DetecteurSymptomes } from "../server/core/symptomes.js";
import { DONNEES, traduire } from "../server/donnees.js";
import { ClientClaude } from "../server/llm/claude.js";

type Phrase = { texte: string; langue: string; attendus?: string[]; absents?: string[]; temps?: string };
const phrases: Phrase[] = parse(readFileSync("data/evaluation/phrases.yaml", "utf8"), { version: "1.1" }).phrases;
const detecteur = new DetecteurSymptomes(DONNEES.symptomes);
const nb = phrases.reduce((n, p) => n + (p.attendus?.length ?? 0), 0);

async function evaluer(llm: ClientClaude | null) {
  const connus = Object.entries(detecteur.libelles).filter(([id]) => !id.endsWith("_passe"));
  const r = { manques: [] as [string, string][], faux: [] as [string, string][], tempsOk: 0, tempsTotal: 0 };
  for (const p of phrases) {
    const trouves = detecteur.detecter(p.texte);
    let temps: Record<string, string> = {};
    if (llm) {
      const analyse = await llm.analyser(p.texte, Object.fromEntries(connus.map(([i, l]) => [i, traduire(l, p.langue)])), p.langue);
      for (const s of analyse.trouves()) trouves.add(s);
      temps = analyse.symptomes;
    }
    for (const s of p.attendus ?? []) {
      if (!trouves.has(s)) r.manques.push([p.texte, s]);
      else if (llm && p.temps) {
        r.tempsTotal++;
        if (temps[s] === p.temps) r.tempsOk++;
      }
    }
    for (const s of p.absents ?? []) if (trouves.has(s)) r.faux.push([p.texte, s]);
  }
  return r;
}

function afficher(titre: string, r: Awaited<ReturnType<typeof evaluer>>) {
  console.log(`\n=== ${titre} ===\nSignes manqués : ${r.manques.length} / ${nb}`);
  for (const [t, s] of r.manques) console.log(`   - ${s.padEnd(24)} « ${t} »`);
  console.log(`Faux signes    : ${r.faux.length}`);
  for (const [t, s] of r.faux) console.log(`   - ${s.padEnd(24)} « ${t} »`);
  if (r.tempsTotal) console.log(`Temps compris (présent / passé) : ${r.tempsOk} / ${r.tempsTotal}`);
}

console.log(`${phrases.length} phrases, ${nb} signes attendus`);
afficher("Mots-clés seuls", await evaluer(null));
if (!process.env.LLM_API_KEY) {
  console.log("\n(LLM_API_KEY absente : comparaison avec Claude non faite)");
} else {
  const i = process.argv.indexOf("--modele");
  const modele = (i > 0 && process.argv[i + 1]) || DONNEES.settings.llm?.modele || "claude-haiku-5-5";
  const llm = new ClientClaude(modele);
  afficher(`Mots-clés + ${modele}`, await evaluer(llm));
  if (llm.derniereErreur) console.log(`\n⚠️  Dernière erreur de l'API : ${llm.derniereErreur}`);
}
