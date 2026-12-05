"""Lecture des dates de naissance écrites par les patients."""

import re
from datetime import date

from assistant.core.symptomes import normaliser

AGE_MAX = 125


# Mois dans les trois langues (sans accents) : un touriste peut écrire « March 14, 1965 »
# dans le chat allemand, ou « 14 mars 1965 » dans le chat anglais.
MOIS_CONNUS = [
    ["januar", "februar", "maerz", "april", "mai", "juni", "juli", "august", "september",
     "oktober", "november", "dezember"],
    ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre",
     "octobre", "novembre", "decembre"],
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"],
]


def lire_date(texte: str, noms_mois: list[str], aujourd_hui: date | None = None) -> date | None:
    """Essaie d'abord les mois de la langue du patient, puis ceux des autres langues."""
    for liste in [noms_mois, *MOIS_CONNUS]:
        resultat = _lire_date(texte, liste, aujourd_hui)
        if resultat:
            return resultat
    return None


def _lire_date(texte: str, noms_mois: list[str], aujourd_hui: date | None = None) -> date | None:
    """« 14.03.1965 », « 14/3/1965 », « 1965-03-14 », « 14. März 1965 », « 14.03.65 »."""
    aujourd_hui = aujourd_hui or date.today()
    texte = texte.strip()
    jour = mois = annee = None

    if m := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", texte):
        annee, mois, jour = map(int, m.groups())
    elif m := re.search(r"\b(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{2}|\d{4})\b", texte):
        jour, mois, annee = map(int, m.groups())
        if annee < 100:                                   # « 65 » -> 1965, « 12 » -> 2012
            siecle = 2000 if annee <= aujourd_hui.year % 100 else 1900
            annee += siecle
    else:
        # « 14th », « 1st », « 1er » -> « 14 », « 1 »
        mots = [re.sub(r"^(\d{1,2})(st|nd|rd|th|er)$", r"\1", m) for m in normaliser(texte).split()]
        for i, mot in enumerate(mots):
            for numero, nom in enumerate(noms_mois, start=1):
                if len(mot) >= 3 and nom.startswith(mot) and i > 0 and i + 1 < len(mots):
                    if mots[i - 1].isdigit() and mots[i + 1].isdigit() and len(mots[i + 1]) == 4:
                        jour, mois, annee = int(mots[i - 1]), numero, int(mots[i + 1])
                # ordre anglais « March 14, 1965 »
                if (not jour and len(mot) >= 3 and nom.startswith(mot) and i + 2 < len(mots)
                        and mots[i + 1].isdigit() and mots[i + 2].isdigit() and len(mots[i + 2]) == 4):
                    jour, mois, annee = int(mots[i + 1]), numero, int(mots[i + 2])
            if jour:
                break

    if not jour:
        return None
    try:
        resultat = date(annee, mois, jour)
    except ValueError:
        return None                                       # 31.02., mois 13…
    if resultat > aujourd_hui or aujourd_hui.year - resultat.year > AGE_MAX:
        return None
    return resultat


def age_en_annees(naissance: date, aujourd_hui: date | None = None) -> float:
    """Âge en années ; décimales pour les enfants de moins de 2 ans (0.25 = 3 mois)."""
    aujourd_hui = aujourd_hui or date.today()
    annees = aujourd_hui.year - naissance.year - (
        (aujourd_hui.month, aujourd_hui.day) < (naissance.month, naissance.day))
    if annees >= 2:
        return annees
    return round((aujourd_hui - naissance).days / 365.25, 3)
