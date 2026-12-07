"""Dossier patient : tout ce que l'assistant recueille pendant l'échange."""

from dataclasses import dataclass, field, fields
from datetime import date, datetime


@dataclass
class DossierPatient:
    # Identité
    nom: str | None = None
    prenom: str | None = None
    date_naissance: date | None = None
    email: str | None = None
    telephone: str | None = None        # numéro de rappel
    age: float | None = None            # en années (0.25 = 3 mois), calculé depuis la date de naissance
    sexe: str | None = None

    # Adresse (ou adresse de séjour pour un touriste) : sert à l'orientation et à l'éligibilité
    localisation_texte: str | None = None   # adresse telle que donnée par le patient
    canton: str | None = None               # déduit plus tard du code postal
    latitude: float | None = None
    longitude: float | None = None

    # Motif
    motif: str | None = None            # motif normalisé (ex. "douleur_thoracique"), rempli par le LLM
    motif_texte: str | None = None      # mots du patient
    debut: str | None = None
    intensite: int | None = None        # 0 à 10
    evolution: str | None = None
    deplacement_sans_aide: bool | None = None   # question complémentaire en cas de vertige

    # Symptômes repérés par le LLM (identifiants normalisés)
    symptomes: set[str] = field(default_factory=set)

    # Constantes déclarées par le patient : pas, pad, fc, temperature, spo2, glycemie
    appareils: str | None = None
    constantes: dict[str, float] = field(default_factory=dict)

    # Terrain
    antecedents: str | None = None
    traitements: str | None = None
    allergies: str | None = None
    grossesse: bool | None = None
    remarques: str | None = None

    # Rendez-vous de rappel et assurance
    rendez_vous: datetime | None = None
    rendez_vous_libelle: str | None = None
    carte_assurance: str | None = None      # 20 chiffres, commence par 807560

    # Éligibilité au service (décision d'audit n°1)
    en_suisse: bool | None = None        # se trouve actuellement en Suisse ?
    assure_suisse: bool | None = None    # assurance maladie suisse ?
    eligibilite: str | None = None       # resident | touriste | non_eligible | etranger

    # Sécurité
    urgence_immediate: bool = False     # ne respire pas normalement / inconscient

    # Historique de la conversation (pour la fiche médecin)
    transcription: list[dict] = field(default_factory=list)


# --- Sauvegarde : dossier <-> dictionnaire (JSON) --------------------------------------
# Pour la base de données : dates en texte ISO, ensembles en listes triées.

def dossier_vers_dict(dossier: DossierPatient) -> dict:
    donnees = {}
    for champ in fields(dossier):
        valeur = getattr(dossier, champ.name)
        if isinstance(valeur, (date, datetime)):
            valeur = valeur.isoformat()
        elif isinstance(valeur, set):
            valeur = sorted(valeur)
        donnees[champ.name] = valeur
    return donnees


def dossier_depuis_dict(donnees: dict) -> DossierPatient:
    connus = {champ.name for champ in fields(DossierPatient)}
    d = DossierPatient(**{k: v for k, v in donnees.items() if k in connus})
    if isinstance(d.date_naissance, str):
        d.date_naissance = date.fromisoformat(d.date_naissance)
    if isinstance(d.rendez_vous, str):
        d.rendez_vous = datetime.fromisoformat(d.rendez_vous)
    d.symptomes = set(d.symptomes or [])
    d.constantes = dict(d.constantes or {})
    d.transcription = list(d.transcription or [])
    return d
