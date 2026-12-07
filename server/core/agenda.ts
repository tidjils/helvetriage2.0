// Agenda des rappels médicaux : créneaux libres et réservations.
//
// Les créneaux déjà réservés viennent de la base (le service les charge avant
// chaque message) : un créneau pris par un patient n'est plus proposé aux autres.
import type { Dict } from "../donnees.js";
import { formater } from "../py.js";
import {
  type Jour, type Moment, ajouterJours, champs, dansFuseau, depuisHeureLocale, jourDe, jourSemaine, strftime,
} from "../temps.js";

const JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];

export class Agenda {
  fuseau: string;
  dureeMs: number;
  delaiMs: number;
  horizonJours: number;
  horaires: ([number, number, number, number] | null)[] = [];
  maintenant: () => Moment;
  reserves = new Set<number>(); // instants (ms) déjà pris

  constructor(config: Dict, maintenant?: () => Moment) {
    this.fuseau = config.fuseau ?? "Europe/Zurich";
    this.dureeMs = (config.duree_minutes ?? 20) * 60000;
    this.delaiMs = (config.delai_minimum_minutes ?? 30) * 60000;
    this.horizonJours = config.horizon_jours ?? 7;
    for (const jour of JOURS) {
      const plage = config.horaires?.[jour];
      if (!plage) {
        this.horaires.push(null);
        continue;
      }
      const [h1, m1] = String(plage[0]).split(":").map(Number);
      const [h2, m2] = String(plage[1]).split(":").map(Number);
      this.horaires.push([h1, m1 || 0, h2, m2 || 0]);
    }
    this.maintenant = maintenant ?? (() => dansFuseau(Date.now(), this.fuseau));
  }

  private *creneauxDuJour(jour: Jour): Generator<Moment> {
    const plage = this.horaires[jourSemaine(jour)];
    if (!plage) return;
    let debut = depuisHeureLocale(jour, plage[0], plage[1], this.fuseau);
    const fin = depuisHeureLocale(jour, plage[2], plage[3], this.fuseau);
    while (debut.ms + this.dureeMs <= fin.ms) {
      yield debut;
      debut = this.decaler(debut, this.dureeMs);
    }
  }

  /** Ajoute une durée (heure murale, comme en Python) et recalcule le décalage horaire. */
  decaler(m: Moment, ms: number): Moment {
    const c = champs(m);
    const minutes = c.heure * 60 + c.minute + ms / 60000;
    const jour = ajouterJours(jourDe(m), Math.floor(minutes / 1440));
    const reste = ((minutes % 1440) + 1440) % 1440;
    return depuisHeureLocale(jour, Math.floor(reste / 60), reste % 60, this.fuseau);
  }

  /** Les prochains créneaux libres (au moins « délai » après maintenant). */
  prochains(nombre = 3, apres: Moment | null = null): Moment[] {
    const maintenant = this.maintenant();
    const limite = Math.max(maintenant.ms + this.delaiMs, apres ? apres.ms : -Infinity);
    const resultat: Moment[] = [];
    let jour = jourDe(maintenant);
    for (let i = 0; i < this.horizonJours + 1; i++) {
      for (const creneau of this.creneauxDuJour(jour)) {
        if (creneau.ms >= limite && !this.reserves.has(creneau.ms)) {
          resultat.push(creneau);
          if (resultat.length === nombre) return resultat;
        }
      }
      jour = ajouterJours(jour, 1);
    }
    return resultat;
  }

  reserver(creneau: Moment): boolean {
    if (this.reserves.has(creneau.ms) || creneau.ms < this.maintenant().ms) return false;
    this.reserves.add(creneau.ms);
    return true;
  }
}

/** « Do, 03.12. um 14:20 » (allemand) ou « jeu. 03.12 à 14:20 » (français). */
export function libelleCreneau(creneau: Moment, textes: Dict): string {
  const t = textes.creneau;
  return formater(t.format, {
    jour: t.jours[champs(creneau).jourSemaine],
    date: strftime(creneau, t.format_date),
    heure: strftime(creneau, "%H:%M"),
  });
}
