"""Outil de test : répondre selon la question posée, quel que soit l'ordre du script."""

REPONSES_PAR_DEFAUT = {
    "urgence_immediate": "ja",
    "telephone": "079 123 45 67",
    "motif_texte": "Halsweh",
    "en_suisse": "ja",
    "localisation_texte": "Bern",
    "assure_suisse": "ja",
    "nom": "Muster",
    "prenom": "Anna",
    "date_naissance": "14.03.1965",
    "age": "60",
    "sexe": "Frau",
    "email": "anna.muster@beispiel.ch",
    "debut": "seit gestern",
    "intensite": "3",
    "evolution": "gleich",
    "deplacement_sans_aide": "ja",
    "appareils": "keine",
    "pas": "120", "pad": "80", "fc": "70", "temperature": "37", "spo2": "98", "glycemie": "5",
    "antecedents": "keine",
    "traitements": "keine",
    "allergies": "keine",
    "grossesse": "nein",
    "remarques": "nein",
}


def champ_courant(conversation) -> str | None:
    if conversation.phase != "recueil" or conversation.terminee:
        return None
    return conversation.questions[conversation.index]["champ"]


def repondre_jusqua(conversation, reponses: dict | None = None, arret: str | None = None,
                    max_tours: int = 60):
    """Répond à chaque question (réponses données, sinon valeurs par défaut).

    S'arrête à la fin du recueil, quand l'échange se termine, ou juste AVANT
    la question « arret ». Renvoie le dernier tour (ou None si aucun)."""
    reponses = {**REPONSES_PAR_DEFAUT, **(reponses or {})}
    tour = None
    for _ in range(max_tours):
        champ = champ_courant(conversation)
        if champ is None or champ == arret:
            return tour
        tour = conversation.repondre(reponses[champ])
    raise AssertionError("trop de tours")
