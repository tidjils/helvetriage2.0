"""Petits outils pour les contenus multilingues (allemand, français, anglais)."""

from pathlib import Path

import yaml

RACINE = Path(__file__).parents[3]


def traduire(valeur, langue: str):
    """Une valeur peut être un texte simple ou un dictionnaire {fr: ..., de: ...}."""
    if isinstance(valeur, dict):
        return (valeur.get(langue) or valeur.get("de") or valeur.get("fr")
                or next(iter(valeur.values())))
    return valeur


def charger_yaml(chemin: str | Path) -> dict:
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def charger_contenus(langue: str, racine: Path = RACINE) -> tuple[dict, dict]:
    """Script de recueil et textes de l'assistant pour une langue."""
    dossier = racine / "data" / langue
    return charger_yaml(dossier / "script_recueil.yaml"), charger_yaml(dossier / "textes.yaml")
