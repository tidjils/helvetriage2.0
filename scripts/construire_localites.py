"""Construit data/localites.csv : code postal -> localité, canton, coordonnées.

Source officielle : swisstopo, « Amtliches Ortschaftenverzeichnis mit
Postleitzahl und Perimeter » (version CSV en WGS84), mise à jour chaque mois.
Conditions d'utilisation : citer la source (swisstopo).

Utilisation (depuis la racine du projet, avec une connexion internet) :
    python scripts/construire_localites.py
"""

import csv
import io
import urllib.request
import zipfile
from pathlib import Path

URL = ("https://data.geo.admin.ch/ch.swisstopo-vd.ortschaftenverzeichnis_plz/"
       "ortschaftenverzeichnis_plz/ortschaftenverzeichnis_plz_4326.csv.zip")
SORTIE = Path(__file__).parents[1] / "data" / "localites.csv"


def colonne(entetes: list[str], *candidats: str) -> str:
    """Trouve une colonne par son nom (insensible à la casse, correspondance partielle)."""
    for c in candidats:
        for e in entetes:
            if e.strip().lower() == c:
                return e
    for c in candidats:
        for e in entetes:
            if c in e.strip().lower():
                return e
    raise KeyError(f"Colonne introuvable parmi {entetes} : {candidats}")


def nombre(texte: str) -> float:
    return float(texte.replace("%", "").replace(",", ".").strip() or 0)


def main():
    print("Téléchargement depuis swisstopo…")
    with urllib.request.urlopen(URL, timeout=120) as reponse:
        archive = zipfile.ZipFile(io.BytesIO(reponse.read()))
    nom_csv = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
    brut = archive.read(nom_csv)
    try:
        texte = brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = brut.decode("latin-1")

    lecteur = csv.DictReader(io.StringIO(texte), delimiter=";")
    entetes = lecteur.fieldnames or []
    c_nom = colonne(entetes, "ortschaftsname", "ortschaft")
    c_plz = colonne(entetes, "plz")
    c_canton = colonne(entetes, "kantonskürzel", "kantonskuerzel", "kanton")
    c_e = colonne(entetes, "e")
    c_n = colonne(entetes, "n")
    try:
        c_part = colonne(entetes, "adressenanteil")
    except KeyError:
        c_part = None

    # Un code postal peut couvrir plusieurs communes : on garde la part d'adresses la plus grande
    meilleures: dict[str, dict] = {}
    for ligne in lecteur:
        plz = ligne[c_plz].strip()
        part = nombre(ligne[c_part]) if c_part else 0
        if plz not in meilleures or part > meilleures[plz]["_part"]:
            meilleures[plz] = {
                "plz": plz,
                "localite": ligne[c_nom].strip(),
                "canton": ligne[c_canton].strip(),
                "latitude": round(nombre(ligne[c_n]), 5),
                "longitude": round(nombre(ligne[c_e]), 5),
                "_part": part,
            }

    SORTIE.parent.mkdir(exist_ok=True)
    with open(SORTIE, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["plz", "localite", "canton", "latitude", "longitude"])
        writer.writeheader()
        for ligne in sorted(meilleures.values(), key=lambda l: l["plz"]):
            ligne.pop("_part")
            writer.writerow(ligne)

    print(f"{len(meilleures)} codes postaux enregistrés dans {SORTIE}")


if __name__ == "__main__":
    main()
