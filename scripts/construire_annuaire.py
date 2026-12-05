"""Construit l'annuaire de tous les hôpitaux et cliniques de Suisse, canton par canton.

Source : OpenStreetMap (API Overpass, gratuite).
Sortie : data/annuaire_etablissements.csv

Utilisation (depuis la racine du projet, avec une connexion internet) :
    python scripts/construire_annuaire.py

⚠️ L'annuaire produit est un POINT DE DÉPART :
- la colonne « urgences » vaut « oui » seulement si OpenStreetMap l'indique ;
  sinon « inconnu » -> à vérifier ;
- les téléphones et adresses peuvent manquer ou être périmés ;
- relire et corriger le fichier (colonne « verifie » = oui une fois contrôlé),
  en le comparant aux sites des hôpitaux et à la liste officielle de l'OFSP.
"""

import csv
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://overpass-api.de/api/interpreter"
SORTIE = Path(__file__).parents[1] / "data" / "annuaire_etablissements.csv"

CANTONS = ["AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
           "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH"]

COLONNES = ["nom", "type", "urgences", "telephone", "adresse", "npa", "ville", "canton",
            "latitude", "longitude", "horaires", "site_web", "osm_id", "verifie"]


def requete_canton(canton: str) -> list[dict]:
    requete = f"""
    [out:json][timeout:90];
    area["ISO3166-2"="CH-{canton}"]->.c;
    (
      nwr(area.c)[amenity=hospital];
      nwr(area.c)[amenity=clinic];
      nwr(area.c)[healthcare=hospital];
    );
    out center tags;
    """
    donnees = urllib.parse.urlencode({"data": requete}).encode()
    with urllib.request.urlopen(URL, data=donnees, timeout=120) as reponse:
        return json.load(reponse)["elements"]


def vers_ligne(element: dict, canton: str) -> dict | None:
    tags = element.get("tags", {})
    lat = element.get("lat") or element.get("center", {}).get("lat")
    lon = element.get("lon") or element.get("center", {}).get("lon")
    if lat is None or lon is None or not tags.get("name"):
        return None

    est_hopital = tags.get("amenity") == "hospital" or tags.get("healthcare") == "hospital"
    urgences = {"yes": "oui", "no": "non"}.get(tags.get("emergency"), "inconnu")
    rue = " ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber")]))

    return {
        "nom": tags["name"],
        "type": "hopital" if est_hopital else "clinique",
        "urgences": urgences,
        "telephone": tags.get("phone") or tags.get("contact:phone") or "",
        "adresse": rue,
        "npa": tags.get("addr:postcode", ""),
        "ville": tags.get("addr:city", ""),
        "canton": canton,
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "horaires": tags.get("opening_hours", ""),
        "site_web": tags.get("website") or tags.get("contact:website") or "",
        "osm_id": f"{element['type']}/{element['id']}",
        "verifie": "non",
    }


def main():
    lignes, vus = [], set()
    for canton in CANTONS:
        try:
            elements = requete_canton(canton)
        except Exception as erreur:
            print(f"{canton} : erreur ({erreur}), canton ignoré")
            continue
        n = 0
        for e in elements:
            ligne = vers_ligne(e, canton)
            if ligne and ligne["osm_id"] not in vus:
                vus.add(ligne["osm_id"])
                lignes.append(ligne)
                n += 1
        print(f"{canton} : {n} établissements")
        time.sleep(2)          # politesse envers le serveur Overpass

    lignes.sort(key=lambda l: (l["canton"], l["type"], l["nom"]))
    SORTIE.parent.mkdir(exist_ok=True)
    with open(SORTIE, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLONNES)
        writer.writeheader()
        writer.writerows(lignes)

    hop = sum(l["type"] == "hopital" for l in lignes)
    urg = sum(l["urgences"] == "oui" for l in lignes)
    print(f"\n{len(lignes)} établissements ({hop} hôpitaux, dont {urg} avec urgences confirmées)")
    print(f"Fichier : {SORTIE}")
    print("Étape suivante : relire le fichier, compléter « urgences » et les téléphones,"
          " puis mettre « verifie » à oui.")


if __name__ == "__main__":
    main()
