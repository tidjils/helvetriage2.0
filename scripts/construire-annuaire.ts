// Construit l'annuaire des hôpitaux et cliniques de Suisse, canton par canton.
// Source : OpenStreetMap (API Overpass, gratuite). Sortie : data/annuaire_etablissements.csv
//   npx tsx scripts/construire-annuaire.ts   (puis npm run donnees, ou redéployer)
//
// ⚠️ POINT DE DÉPART à relire : « urgences » = oui seulement si OpenStreetMap l'indique
// (sinon « inconnu ») ; téléphones et adresses peuvent manquer. Mettre « verifie » à oui
// après contrôle (sites des hôpitaux, liste officielle de l'OFSP).
import { writeFileSync } from "node:fs";

const URL_API = "https://overpass-api.de/api/interpreter";
const CANTONS = ["AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
  "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH"];
const COLONNES = ["nom", "type", "urgences", "telephone", "adresse", "npa", "ville", "canton",
  "latitude", "longitude", "horaires", "site_web", "osm_id", "verifie"] as const;
type Ligne = Record<(typeof COLONNES)[number], string>;

async function requeteCanton(canton: string): Promise<any[]> {
  const requete = `[out:json][timeout:90];
area["ISO3166-2"="CH-${canton}"]->.c;
(nwr(area.c)[amenity=hospital]; nwr(area.c)[amenity=clinic]; nwr(area.c)[healthcare=hospital];);
out center tags;`;
  const r = await fetch(URL_API, { method: "POST", body: new URLSearchParams({ data: requete }), signal: AbortSignal.timeout(120000) });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return ((await r.json()) as { elements: any[] }).elements;
}

function versLigne(e: any, canton: string): Ligne | null {
  const tags = e.tags ?? {};
  const lat = e.lat ?? e.center?.lat, lon = e.lon ?? e.center?.lon;
  if (lat == null || lon == null || !tags.name) return null;
  const hopital = tags.amenity === "hospital" || tags.healthcare === "hospital";
  return {
    nom: tags.name, type: hopital ? "hopital" : "clinique",
    urgences: ({ yes: "oui", no: "non" } as Record<string, string>)[tags.emergency] ?? "inconnu",
    telephone: tags.phone || tags["contact:phone"] || "",
    adresse: [tags["addr:street"], tags["addr:housenumber"]].filter(Boolean).join(" "),
    npa: tags["addr:postcode"] ?? "", ville: tags["addr:city"] ?? "", canton,
    latitude: String(+lat.toFixed(6)), longitude: String(+lon.toFixed(6)),
    horaires: tags.opening_hours ?? "", site_web: tags.website || tags["contact:website"] || "",
    osm_id: `${e.type}/${e.id}`, verifie: "non",
  };
}

const lignes: Ligne[] = [];
const vus = new Set<string>();
for (const canton of CANTONS) {
  try {
    let n = 0;
    for (const e of await requeteCanton(canton)) {
      const l = versLigne(e, canton);
      if (l && !vus.has(l.osm_id)) { vus.add(l.osm_id); lignes.push(l); n++; }
    }
    console.log(`${canton} : ${n} établissements`);
  } catch (erreur) {
    console.log(`${canton} : erreur (${erreur}), canton ignoré`);
  }
  await new Promise((r) => setTimeout(r, 2000)); // politesse envers le serveur Overpass
}
lignes.sort((a, b) => a.canton.localeCompare(b.canton) || a.type.localeCompare(b.type) || a.nom.localeCompare(b.nom));
const csv = (v: string) => (/[",\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
writeFileSync("data/annuaire_etablissements.csv",
  [COLONNES.join(","), ...lignes.map((l) => COLONNES.map((c) => csv(l[c])).join(","))].join("\r\n") + "\r\n");
const hop = lignes.filter((l) => l.type === "hopital").length, urg = lignes.filter((l) => l.urgences === "oui").length;
console.log(`\n${lignes.length} établissements (${hop} hôpitaux, dont ${urg} avec urgences confirmées)`);
console.log("Étape suivante : relire le fichier, compléter « urgences » et les téléphones, puis mettre « verifie » à oui.");
