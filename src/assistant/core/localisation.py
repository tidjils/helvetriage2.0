"""Localisation du patient : code postal ou nom de localité -> canton et coordonnées.

Sources :
- data/localites.csv (tous les codes postaux suisses, swisstopo), généré par
  scripts/construire_localites.py ;
- sinon, repli sur data/localites_principales.yaml (grandes villes).
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from assistant.core.symptomes import normaliser

CODE_POSTAL = re.compile(r"\b([1-9]\d{3})\b")


@dataclass
class Lieu:
    localite: str
    canton: str
    latitude: float
    longitude: float


class Localisateur:
    def __init__(self, chemin_csv: str | Path | None, chemin_repli: str | Path):
        self.par_plz: dict[str, Lieu] = {}
        self.par_nom: dict[str, Lieu] = {}

        if chemin_csv and Path(chemin_csv).exists():
            with open(chemin_csv, encoding="utf-8", newline="") as f:
                for l in csv.DictReader(f):
                    lieu = Lieu(l["localite"], l["canton"], float(l["latitude"]), float(l["longitude"]))
                    self.par_plz[l["plz"]] = lieu
                    self.par_nom.setdefault(normaliser(l["localite"]).strip(), lieu)

        self.codes_postaux_disponibles = bool(self.par_plz)

        with open(chemin_repli, encoding="utf-8") as f:
            for l in yaml.safe_load(f)["localites"]:
                lieu = Lieu(l["nom"], l["canton"], l["latitude"], l["longitude"])
                for nom in [l["nom"], *l.get("alias", [])]:
                    self.par_nom.setdefault(normaliser(nom).strip(), lieu)

    def resoudre(self, texte: str) -> Lieu | None:
        # 1. Code postal à 4 chiffres
        for plz in CODE_POSTAL.findall(texte):
            if plz in self.par_plz:
                return self.par_plz[plz]
        # 2. Nom de localité. Dans une adresse suisse, la localité vient à la fin
        #    (« Avenue de Lausanne 3, 1950 Sion ») : on garde le nom trouvé le plus
        #    à droite, puis le plus long.
        texte_norm = normaliser(texte)
        trouves = [nom for nom in self.par_nom if f" {nom} " in texte_norm]
        if trouves:
            meilleur = max(trouves, key=lambda nom: (texte_norm.rfind(f" {nom} "), len(nom)))
            return self.par_nom[meilleur]
        return None
