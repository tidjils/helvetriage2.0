// Dates et heures avec fuseau horaire (Europe/Zurich), sans bibliothèque.
//
// Un « Moment » = un instant précis (ms depuis 1970, UTC) + le décalage horaire dans
// lequel on l'affiche. Écrit en ISO comme « 2026-12-03T14:40:00+01:00 ».

export interface Moment {
  ms: number; // instant UTC
  decalage: number; // minutes à ajouter à l'UTC pour obtenir l'heure locale
}

export interface Jour {
  annee: number;
  mois: number; // 1-12
  jour: number;
}

const formateurs = new Map<string, Intl.DateTimeFormat>();

/** Décalage (minutes) du fuseau à un instant donné. */
export function decalageFuseau(fuseau: string, ms: number): number {
  let f = formateurs.get(fuseau);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: fuseau, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
      hour: "numeric", minute: "numeric", second: "numeric",
    });
    formateurs.set(fuseau, f);
  }
  const p = Object.fromEntries(f.formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  const local = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second);
  return Math.round((local - Math.floor(ms / 1000) * 1000) / 60000);
}

/** Instant dans un fuseau. */
export const dansFuseau = (ms: number, fuseau: string): Moment => ({ ms, decalage: decalageFuseau(fuseau, ms) });

/** Heure locale « murale » -> instant (comme datetime.combine(jour, heure, ZoneInfo)). */
export function depuisHeureLocale(j: Jour, heure: number, minute: number, fuseau: string): Moment {
  const mural = Date.UTC(j.annee, j.mois - 1, j.jour, heure, minute);
  let ms = mural - decalageFuseau(fuseau, mural) * 60000;
  ms = mural - decalageFuseau(fuseau, ms) * 60000; // second passage : changement d'heure
  return dansFuseau(ms, fuseau);
}

/** Champs de l'heure locale d'un moment. */
export function champs(m: Moment) {
  const d = new Date(m.ms + m.decalage * 60000);
  return {
    annee: d.getUTCFullYear(), mois: d.getUTCMonth() + 1, jour: d.getUTCDate(),
    heure: d.getUTCHours(), minute: d.getUTCMinutes(), seconde: d.getUTCSeconds(),
    jourSemaine: (d.getUTCDay() + 6) % 7, // lundi = 0, comme weekday() en Python
  };
}

export const deux = (n: number) => String(n).padStart(2, "0");

export const jourIso = (j: Jour) => `${String(j.annee).padStart(4, "0")}-${deux(j.mois)}-${deux(j.jour)}`;

export function jourDe(m: Moment): Jour {
  const c = champs(m);
  return { annee: c.annee, mois: c.mois, jour: c.jour };
}

export function ajouterJours(j: Jour, n: number): Jour {
  const d = new Date(Date.UTC(j.annee, j.mois - 1, j.jour + n));
  return { annee: d.getUTCFullYear(), mois: d.getUTCMonth() + 1, jour: d.getUTCDate() };
}

export const jourSemaine = (j: Jour) => (new Date(Date.UTC(j.annee, j.mois - 1, j.jour)).getUTCDay() + 6) % 7;

/** ISO avec décalage, comme datetime.isoformat() de Python. */
export function iso(m: Moment): string {
  const c = champs(m);
  const signe = m.decalage < 0 ? "-" : "+";
  const abs = Math.abs(m.decalage);
  return `${jourIso(c)}T${deux(c.heure)}:${deux(c.minute)}:${deux(c.seconde)}${signe}${deux(Math.floor(abs / 60))}:${deux(abs % 60)}`;
}

/** Lit « 2026-12-03T14:40:00+01:00 » (ou « Z », ou sans décalage = UTC). */
export function lireIso(texte: string): Moment {
  const r = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/.exec(texte);
  if (!r) throw new Error(`date invalide : ${texte}`);
  let decalage = 0;
  if (r[7] && r[7] !== "Z") {
    const s = r[7].replace(":", "");
    decalage = (s[0] === "-" ? -1 : 1) * (Number(s.slice(1, 3)) * 60 + Number(s.slice(3, 5)));
  }
  const mural = Date.UTC(+r[1], +r[2] - 1, +r[3], +r[4], +r[5], +(r[6] ?? 0));
  return { ms: mural - decalage * 60000, decalage };
}

/** strftime limité aux codes utilisés (%d %m %Y %H %M). */
export function strftime(m: Moment, format: string): string {
  const c = champs(m);
  const codes: Record<string, string> = {
    d: deux(c.jour), m: deux(c.mois), Y: String(c.annee), H: deux(c.heure), M: deux(c.minute), "%": "%",
  };
  return format.replace(/%(.)/g, (tout, code: string) => codes[code] ?? tout);
}

/** Horodatage UTC à la seconde : « 2026-12-07T21:00:00+00:00 ». */
export const maintenantIso = (ms = Date.now()) => iso({ ms: Math.floor(ms / 1000) * 1000, decalage: 0 });
