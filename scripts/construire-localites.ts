// Construit data/localites.csv : code postal -> localité, canton, coordonnées.
// Source officielle : swisstopo, « Amtliches Ortschaftenverzeichnis mit Postleitzahl und
// Perimeter » (CSV WGS84), mis à jour chaque mois. Citer la source (swisstopo).
//   npx tsx scripts/construire-localites.ts   (puis npm run donnees, ou redéployer)
import { writeFileSync } from "node:fs";
import { inflateRawSync } from "node:zlib";

const URL_ZIP = "https://data.geo.admin.ch/ch.swisstopo-vd.ortschaftenverzeichnis_plz/"
  + "ortschaftenverzeichnis_plz/ortschaftenverzeichnis_plz_4326.csv.zip";

/** Premier fichier .csv d'une archive ZIP (lecture du répertoire central). */
function extraireCsv(zip: Buffer): Buffer {
  let fin = zip.length - 22;
  while (fin >= 0 && zip.readUInt32LE(fin) !== 0x06054b50) fin--;
  let p = zip.readUInt32LE(fin + 16);
  const n = zip.readUInt16LE(fin + 10);
  for (let i = 0; i < n; i++) {
    const methode = zip.readUInt16LE(p + 10), taille = zip.readUInt32LE(p + 20);
    const lNom = zip.readUInt16LE(p + 28), lExtra = zip.readUInt16LE(p + 30), lCom = zip.readUInt16LE(p + 32);
    const local = zip.readUInt32LE(p + 42);
    const nom = zip.subarray(p + 46, p + 46 + lNom).toString();
    if (nom.toLowerCase().endsWith(".csv")) {
      const debut = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
      const donnees = zip.subarray(debut, debut + taille);
      return methode === 0 ? donnees : inflateRawSync(donnees);
    }
    p += 46 + lNom + lExtra + lCom;
  }
  throw new Error("aucun CSV dans l'archive");
}

function colonne(entetes: string[], ...candidats: string[]): number {
  for (const c of candidats) { const i = entetes.findIndex((e) => e.trim().toLowerCase() === c); if (i >= 0) return i; }
  for (const c of candidats) { const i = entetes.findIndex((e) => e.trim().toLowerCase().includes(c)); if (i >= 0) return i; }
  return -1;
}
const nombre = (t = "") => parseFloat(t.replace("%", "").replace(",", ".").trim() || "0");

console.log("Téléchargement depuis swisstopo…");
const brut = extraireCsv(Buffer.from(await (await fetch(URL_ZIP)).arrayBuffer()));
let texte = new TextDecoder("utf-8", { fatal: false }).decode(brut).replace(/^\uFEFF/, "");
if (texte.includes("\uFFFD")) texte = brut.toString("latin1");
const [entete, ...lignes] = texte.split(/\r?\n/).filter(Boolean).map((l) => l.split(";"));
const [cNom, cPlz, cCanton, cE, cN, cPart] = [colonne(entete, "ortschaftsname", "ortschaft"), colonne(entete, "plz"),
  colonne(entete, "kantonskürzel", "kantonskuerzel", "kanton"), colonne(entete, "e"), colonne(entete, "n"),
  colonne(entete, "adressenanteil")];
if ([cNom, cPlz, cCanton, cE, cN].includes(-1)) throw new Error(`colonnes introuvables : ${entete.join(", ")}`);

// Un code postal peut couvrir plusieurs communes : on garde la part d'adresses la plus grande
const meilleures = new Map<string, { localite: string; canton: string; lat: number; lon: number; part: number }>();
for (const l of lignes) {
  const plz = l[cPlz]?.trim();
  if (!plz) continue;
  const part = cPart >= 0 ? nombre(l[cPart]) : 0;
  const actuel = meilleures.get(plz);
  if (!actuel || part > actuel.part) {
    meilleures.set(plz, { localite: l[cNom].trim(), canton: l[cCanton].trim(), lat: nombre(l[cN]), lon: nombre(l[cE]), part });
  }
}
const csv = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
const sortie = ["plz,localite,canton,latitude,longitude", ...[...meilleures.entries()].sort(([a], [b]) => a.localeCompare(b))
  .map(([plz, l]) => [plz, csv(l.localite), l.canton, +l.lat.toFixed(5), +l.lon.toFixed(5)].join(","))];
writeFileSync("data/localites.csv", sortie.join("\n") + "\n");
console.log(`${meilleures.size} codes postaux enregistrés dans data/localites.csv`);
