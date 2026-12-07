"""Détection des symptômes d'alerte par mots-clés (sans LLM).

Principes :
- normalisation : minuscules, ä->ae, ö->oe, ü->ue, ß->ss, accents retirés ;
- une expression d'un seul mot est un radical (« brustschmerz » trouve
  « Brustschmerzen ») ; une expression de plusieurs mots doit se terminer
  sur une fin de mot (« keine luft » ne trouve pas « keine Luftnot ») ;
- une expression précédée de près par une négation (« keine Atemnot »,
  « pas de douleur ») est ignorée, sauf si une conjonction les sépare
  (« pas de fièvre mais mal à la poitrine ») ;
- en cas de doute, on préfère détecter à tort que manquer une urgence.
"""

import re
import unicodedata
from pathlib import Path

import yaml

FENETRE_NEGATION = 3   # nombre de mots examinés avant l'expression


def normaliser(texte: str) -> str:
    texte = texte.lower()
    for umlaut, remplacement in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        texte = texte.replace(umlaut, remplacement)
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = re.sub(r"[^a-z0-9]+", " ", texte)    # ponctuation, apostrophes -> espaces
    return f" {texte.strip()} "


class DetecteurSymptomes:
    def __init__(self, chemin: str | Path):
        with open(chemin, encoding="utf-8") as f:
            config = yaml.safe_load(f)
        self.negations = {normaliser(m).strip() for mots in config["negations"].values() for m in mots}
        self.separateurs = {normaliser(m).strip()
                            for mots in config.get("separateurs", {}).values() for m in mots}
        self.libelles = {ident: s["libelle"] for ident, s in config["symptomes"].items()}
        # Symptômes « de contexte » (chimiothérapie…) : repérés aussi dans les antécédents
        self.contexte = {ident for ident, s in config["symptomes"].items() if s.get("contexte")}
        # Symptômes dont on vérifie qu'ils sont actuels avant d'envoyer au 144
        self.peut_etre_passe = {ident for ident, s in config["symptomes"].items() if s.get("peut_etre_passe")}
        suffixe = {"fr": " (plus présent)", "de": " (nicht mehr vorhanden)", "en": " (no longer present)"}
        for ident in self.peut_etre_passe:
            self.libelles[f"{ident}_passe"] = {l: t + suffixe[l] for l, t in self.libelles[ident].items()}
        self.motifs: list[tuple[str, re.Pattern]] = []
        for ident, s in config["symptomes"].items():
            for langue in ("de", "fr", "en"):
                for expression in s.get(langue, []):
                    expr = normaliser(expression).strip()
                    fin = r"(?=\s)" if " " in expr else ""
                    self.motifs.append((ident, re.compile(rf"(?<=\s){re.escape(expr)}{fin}")))

    def detecter(self, texte: str) -> set[str]:
        texte_norm = normaliser(texte)
        trouves = set()
        for ident, motif in self.motifs:
            if ident in trouves:
                continue
            for correspondance in motif.finditer(texte_norm):
                if not self._nie(texte_norm[:correspondance.start()].split()):
                    trouves.add(ident)
                    break
        return trouves

    def _nie(self, mots_avant: list[str]) -> bool:
        """Négation dans les derniers mots, sans conjonction entre elle et l'expression."""
        for mot in reversed(mots_avant[-FENETRE_NEGATION:]):
            if mot in self.separateurs:
                return False
            if mot in self.negations:
                return True
        return False
