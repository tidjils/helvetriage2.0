"""Agenda des rappels médicaux : créneaux libres et réservations.

Prototype : réservations gardées en mémoire (perdues au redémarrage).
En production : brancher l'agenda réel du centre (base de données, API…).
"""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


class Agenda:
    def __init__(self, config: dict, maintenant: Callable[[], datetime] | None = None):
        self.fuseau = ZoneInfo(config.get("fuseau", "Europe/Zurich"))
        self.duree = timedelta(minutes=config.get("duree_minutes", 20))
        self.delai = timedelta(minutes=config.get("delai_minimum_minutes", 30))
        self.horizon_jours = config.get("horizon_jours", 7)
        self.horaires: dict[int, tuple[time, time] | None] = {}
        for i, jour in enumerate(JOURS):
            plage = config.get("horaires", {}).get(jour)
            self.horaires[i] = (time.fromisoformat(plage[0]), time.fromisoformat(plage[1])) if plage else None
        self.maintenant = maintenant or (lambda: datetime.now(self.fuseau))
        self.reserves: set[datetime] = set()

    def _creneaux_du_jour(self, jour: date):
        plage = self.horaires[jour.weekday()]
        if not plage:
            return
        debut = datetime.combine(jour, plage[0], self.fuseau)
        fin = datetime.combine(jour, plage[1], self.fuseau)
        while debut + self.duree <= fin:
            yield debut
            debut += self.duree

    def prochains(self, nombre: int = 3, apres: datetime | None = None) -> list[datetime]:
        """Les prochains créneaux libres (au moins « delai » après maintenant)."""
        limite = max(self.maintenant() + self.delai, apres or datetime.min.replace(tzinfo=self.fuseau))
        resultat = []
        jour = self.maintenant().date()
        for _ in range(self.horizon_jours + 1):
            for creneau in self._creneaux_du_jour(jour):
                if creneau >= limite and creneau not in self.reserves:
                    resultat.append(creneau)
                    if len(resultat) == nombre:
                        return resultat
            jour += timedelta(days=1)
        return resultat

    def reserver(self, creneau: datetime) -> bool:
        if creneau in self.reserves or creneau < self.maintenant():
            return False
        self.reserves.add(creneau)
        return True


def libelle_creneau(creneau: datetime, textes: dict) -> str:
    """« Do, 03.12. um 14:20 » (allemand) ou « jeu. 03.12 à 14:20 » (français)."""
    t = textes["creneau"]
    return t["format"].format(jour=t["jours"][creneau.weekday()],
                              date=creneau.strftime(t["format_date"]),
                              heure=creneau.strftime("%H:%M"))
