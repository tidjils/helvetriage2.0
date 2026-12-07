"""Orientation du patient : numéros d'urgence du pays et établissements proches.

Règles de sécurité :
- ROUGE  : uniquement le 144.
           Jamais d'adresse : une personne en détresse ne doit pas se rendre
           aux urgences par ses propres moyens.
- ORANGE : numéro d'urgence en premier, puis les urgences les plus proches,
           « si votre état vous permet de vous déplacer, accompagné ».
- VERT / NON CLASSÉ : médecin de garde du canton (ou médecin traitant), puis
           les établissements proches ouverts.

La recherche des établissements passe par une interface (SourceEtablissements) :
- SourceAnnuaire : annuaire local de toute la Suisse (recommandé) ;
- SourceOpenStreetMap : requête en direct (dépannage) ;
- plus tard : une source avec temps d'attente en direct, si un canton la publie.
"""

import csv
import json
import math
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import yaml

from assistant.core.langue import traduire
from assistant.core.triage import PRIORITAIRES


# --- Numéros d'urgence (Suisse) ---------------------------------------------------

def charger_numeros(chemin: str | Path, canton: str | None = None) -> dict:
    """Numéros nationaux + numéro de garde du canton (None si non renseigné)."""
    with open(chemin, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    numeros = dict(config["national"])
    numeros["garde"] = config.get("garde_par_canton", {}).get((canton or "").upper())
    return numeros


# --- Établissements --------------------------------------------------------------

@dataclass
class Etablissement:
    nom: str
    latitude: float
    longitude: float
    telephone: str | None = None
    adresse: str | None = None
    horaires: str | None = None      # ex. "24/7" (OpenStreetMap : opening_hours)
    type: str = "hopital"            # hopital | clinique | permanence
    urgences: str = "inconnu"        # oui | non | inconnu
    canton: str | None = None
    attente_minutes: int | None = None  # seulement si une source fiable le fournit
    distance_km: float | None = None


def distance_km(lat1, lon1, lat2, lon2) -> float:
    """Distance à vol d'oiseau (formule de haversine)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class SourceEtablissements(ABC):
    @abstractmethod
    def rechercher(self, latitude: float, longitude: float, rayon_km: float) -> list[Etablissement]:
        """Renvoie les établissements avec service d'urgences autour d'une position."""


class SourceOpenStreetMap(SourceEtablissements):
    """Hôpitaux avec service d'urgences, via l'API Overpass d'OpenStreetMap (gratuite).

    Limites : les numéros et horaires dépendent de la qualité des données OSM,
    et OSM ne donne pas les temps d'attente en direct.
    """

    URL = "https://overpass-api.de/api/interpreter"

    def rechercher(self, latitude, longitude, rayon_km):
        rayon_m = int(rayon_km * 1000)
        requete = f"""
        [out:json][timeout:20];
        nwr(around:{rayon_m},{latitude},{longitude})[amenity=hospital][emergency=yes];
        out center tags;
        """
        donnees = urllib.parse.urlencode({"data": requete}).encode()
        with urllib.request.urlopen(self.URL, data=donnees, timeout=25) as reponse:
            elements = json.load(reponse)["elements"]

        resultats = []
        for e in elements:
            tags = e.get("tags", {})
            lat = e.get("lat") or e.get("center", {}).get("lat")
            lon = e.get("lon") or e.get("center", {}).get("lon")
            if lat is None or lon is None:
                continue
            adresse = " ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber"),
                                             tags.get("addr:postcode"), tags.get("addr:city")]))
            resultats.append(Etablissement(
                nom=tags.get("name", "Hôpital (nom inconnu)"),
                latitude=lat, longitude=lon,
                telephone=tags.get("phone") or tags.get("contact:phone"),
                adresse=adresse or None,
                horaires=tags.get("opening_hours"),
            ))
        return resultats


class SourceAnnuaire(SourceEtablissements):
    """Annuaire local (CSV) de tous les établissements suisses.

    Généré par scripts/construire_annuaire.py, puis relu et corrigé à la main.
    Plus rapide et plus fiable qu'une requête en direct pendant l'appel.
    Par défaut : les hôpitaux dont le service d'urgences est confirmé
    (urgences = oui), puis ceux où l'information manque (inconnu), signalés
    comme tels. Les cliniques et les « urgences = non » sont exclus.
    """

    def __init__(self, chemin_csv: str | Path, urgences_seulement: bool = False):
        with open(chemin_csv, encoding="utf-8", newline="") as f:
            lignes = list(csv.DictReader(f))
        self.etablissements = [
            Etablissement(
                nom=l["nom"], latitude=float(l["latitude"]), longitude=float(l["longitude"]),
                telephone=l.get("telephone") or None, adresse=l.get("adresse") or None,
                horaires=l.get("horaires") or None, type=l.get("type") or "hopital",
                urgences=l.get("urgences") or "inconnu", canton=l.get("canton") or None,
            )
            for l in lignes
        ]
        if urgences_seulement:
            self.etablissements = [e for e in self.etablissements if e.urgences == "oui"]
        else:
            self.etablissements = [e for e in self.etablissements
                                   if e.urgences == "oui" or (e.urgences == "inconnu" and e.type == "hopital")]

    def rechercher(self, latitude, longitude, rayon_km):
        return [e for e in self.etablissements
                if distance_km(latitude, longitude, e.latitude, e.longitude) <= rayon_km]


def etablissements_proches(source: SourceEtablissements, latitude: float, longitude: float,
                           rayon_km: float = 20, nombre: int = 3) -> list[Etablissement]:
    etablissements = source.rechercher(latitude, longitude, rayon_km)
    for e in etablissements:
        e.distance_km = round(distance_km(latitude, longitude, e.latitude, e.longitude), 1)
    # Services d'urgences confirmés d'abord, puis les plus proches
    return sorted(etablissements, key=lambda e: (e.urgences != "oui", e.distance_km))[:nombre]


# --- Message d'orientation selon le niveau ----------------------------------------

def _lignes_numeros_supplementaires(numeros: dict, supplementaires: list[str], t: dict,
                                    langue: str) -> list[str]:
    libelles = {n["numero"]: traduire(n["libelle"], langue) for n in numeros.get("autres", [])}
    return [t["autre_numero"].format(numero=n, libelle=libelles.get(n, ""))
            for n in supplementaires]


def message_orientation(niveau: str, numeros: dict, textes: dict, langue: str,
                        etablissements: list[Etablissement] | None = None,
                        numeros_supplementaires: list[str] | None = None) -> str:
    """Textes dans la langue du patient (data/<langue>/textes.yaml)."""
    t = textes["orientation"]
    urgence = numeros["urgence_medicale"]["numero"]
    supplementaires = _lignes_numeros_supplementaires(numeros, numeros_supplementaires or [], t, langue)

    if niveau == "rouge":
        # Volontairement AUCUNE adresse
        return "\n".join([t["rouge"].format(urgence=urgence), *supplementaires])

    lignes = []
    if niveau not in PRIORITAIRES:
        garde = numeros.get("garde")
        if garde:
            lignes.append(t["garde"].format(numero=garde["numero"],
                                            libelle=traduire(garde["libelle"], langue)))
        else:
            lignes.append(t["medecin_traitant"])
    lignes.append(t["aggravation"].format(urgence=urgence))
    lignes.extend(supplementaires)

    if etablissements:
        lignes.append(t["intro_orange"] if niveau in PRIORITAIRES else t["intro_autres"])
        for e in etablissements:
            details = [f"{e.distance_km} km"]
            if e.telephone:
                details.append(f"{t['telephone']} {e.telephone}")
            if e.horaires:
                details.append(f"{t['horaires']}: {e.horaires}")
            if e.attente_minutes is not None:
                details.append(f"{t['attente']}: {e.attente_minutes} min")
            ligne = f"- {e.nom}"
            if e.adresse:
                ligne += f", {e.adresse}"
            lignes.append(f"{ligne} ({', '.join(details)})")
        lignes.append(t["appeler_avant"])

    return "\n".join(lignes)


# --- Solutions proposées au patient (cartes cliquables) ------------------------------

def _option(type_: str, titre: str, description: str | None = None, *, importance: str = "secondaire",
            telephone: str | None = None, adresse: str | None = None,
            distance_km: float | None = None, itineraire: str | None = None,
            etapes: list[str] | None = None) -> dict:
    return {"type": type_, "importance": importance, "titre": titre, "description": description,
            "telephone": telephone, "adresse": adresse, "distance_km": distance_km,
            "itineraire": itineraire, "etapes": etapes or []}


def _lien_itineraire(e: Etablissement) -> str:
    return f"https://www.google.com/maps/dir/?api=1&destination={e.latitude},{e.longitude}"


def options_orientation(niveau: str, numeros: dict, textes: dict, langue: str,
                        etablissements: list[Etablissement] | None = None,
                        numeros_supplementaires: list[str] | None = None,
                        localisation_connue: bool = False,
                        etablissements_en_rouge: bool = False,
                        rendez_vous: str | None = None,
                        delai: int | None = None) -> list[dict]:
    """Les différentes solutions, de la plus importante à la moins importante.

    - ROUGE : 144 en premier ; « en attendant » ; numéros utiles (143, 145).
      Les Notfallstationen ne sont montrées qu'en information, et seulement si
      la configuration le demande (etablissements_en_rouge).
    - ORANGE / JAUNE : rappel par un médecin dans les {delai} minutes, numéros
      utiles, Notfallstationen proches, médecin de garde du canton, 144 si aggravation.
    - BLEU / NON CLASSÉ : rappel (créneau choisi), médecin traitant, médecin de garde,
      Notfallstationen proches, 144 si aggravation.
    """
    t = textes["options"]
    urgence = numeros["urgence_medicale"]["numero"]
    libelles = {n["numero"]: traduire(n["libelle"], langue) for n in numeros.get("autres", [])}
    etablissements = etablissements or []
    options: list[dict] = []

    def numeros_utiles(importance: str):
        for n in numeros_supplementaires or []:
            options.append(_option("appel", libelles.get(n, n), t["numero_utile"],
                                   importance=importance, telephone=n))

    def cartes_etablissements(info_rouge: bool = False):
        for e in etablissements:
            cle = "etablissement" if e.urgences == "oui" else "etablissement_non_confirme"
            description = t[cle].format(distance=e.distance_km)
            if info_rouge:
                description = f"{description} – {t['etablissement_info_rouge'].format(urgence=urgence)}"
            options.append(_option("etablissement", e.nom, description, telephone=e.telephone,
                                   adresse=e.adresse, distance_km=e.distance_km,
                                   itineraire=_lien_itineraire(e)))
        if not etablissements and not localisation_connue:
            options.append(_option("info", t["localisation_manquante_titre"],
                                   t["localisation_manquante"]))

    def garde():
        g = numeros.get("garde")
        if g:
            options.append(_option("appel", t["garde_titre"], traduire(g["libelle"], langue),
                                   telephone=g["numero"]))

    if niveau == "rouge":
        options.append(_option("appel", t["appel_144_titre"].format(urgence=urgence),
                               t["appel_144_rouge"], importance="primaire", telephone=urgence))
        options.append(_option("info", t["attente_titre"], etapes=t["attente"]))
        numeros_utiles("primaire")
        if etablissements_en_rouge:
            cartes_etablissements(info_rouge=True)
        return options

    if niveau in PRIORITAIRES:
        options.append(_option("rappel", t["rappel_prioritaire_titre"].format(delai=delai),
                               t["rappel_prioritaire"].format(delai=delai), importance="primaire"))
        numeros_utiles("primaire")
        cartes_etablissements()
        garde()
    else:
        options.append(_option("rappel", t["rappel_titre"],
                               rendez_vous or t["rappel"], importance="primaire"))
        numeros_utiles("secondaire")
        options.append(_option("info", t["medecin_traitant_titre"], t["medecin_traitant"]))
        garde()
        cartes_etablissements()

    options.append(_option("appel", t["appel_144_titre"].format(urgence=urgence),
                           t["appel_144_aggravation"], telephone=urgence))
    return options
