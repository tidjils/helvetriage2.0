"""Fiche transmise au médecin : en données structurées (pour l'interface) et en texte."""

from assistant.core.dossier import DossierPatient
from assistant.core.agenda import libelle_creneau
from assistant.core.langue import traduire
from assistant.core.triage import ResultatTriage

ICONES = {"rouge": "🔴", "orange": "🟠", "jaune": "🟡", "bleu": "🔵", "non_classe": "⚪"}


def fiche_donnees(dossier: DossierPatient, triage: ResultatTriage, textes: dict, langue: str,
                  libelles_symptomes: dict | None = None) -> dict:
    niveau = textes["niveaux"][triage.niveau]
    libelles_symptomes = libelles_symptomes or {}
    return {
        "niveau": triage.niveau,
        "niveau_libelle": niveau["libelle"],
        "action": niveau["action"],
        "regles": [{"description": traduire(r.get("description", r["id"]), langue),
                    "source": traduire(r.get("source", ""), langue),
                    "a_valider": r.get("statut") == "a_valider"}
                   for r in triage.regles_declenchees],
        "symptomes": sorted(traduire(libelles_symptomes.get(s, s), langue) for s in dossier.symptomes),
        "patient": {
            "nom": dossier.nom, "prenom": dossier.prenom,
            "date_naissance": dossier.date_naissance.strftime("%d.%m.%Y") if dossier.date_naissance else None,
            "email": dossier.email,
            "telephone": dossier.telephone,
            "age": dossier.age, "sexe": dossier.sexe,
            "localisation": dossier.localisation_texte,
            "canton": dossier.canton,
            "eligibilite": dossier.eligibilite,
            "eligibilite_libelle": (textes["fiche"][dossier.eligibilite].format(canton=dossier.canton or "?")
                                    if dossier.eligibilite in ("resident", "touriste") else None),
            "motif": dossier.motif_texte, "debut": dossier.debut,
            "intensite": dossier.intensite, "evolution": dossier.evolution,
            "constantes": dict(dossier.constantes),
            "antecedents": dossier.antecedents, "traitements": dossier.traitements,
            "allergies": dossier.allergies, "grossesse": dossier.grossesse,
            "remarques": dossier.remarques,
            "rendez_vous": dossier.rendez_vous.isoformat() if dossier.rendez_vous else None,
            # recalculé dans la langue de la fiche (« Do, 03.12. um 14:40 » / « Thu, 03.12. at 14:40 »)
            "rendez_vous_libelle": (libelle_creneau(dossier.rendez_vous, textes)
                                    if dossier.rendez_vous and "creneau" in textes
                                    else dossier.rendez_vous_libelle),
            "carte_assurance": dossier.carte_assurance,
        },
        "transcription": list(dossier.transcription),
    }


def generer_fiche(dossier: DossierPatient, triage: ResultatTriage, textes: dict, langue: str,
                  libelles_symptomes: dict | None = None) -> str:
    d = fiche_donnees(dossier, triage, textes, langue, libelles_symptomes)
    t = textes["fiche"]
    p = d["patient"]

    def v(x):
        return t["non_renseigne"] if x in (None, "", {}) else x

    constantes = ", ".join(f"{k} = {val:g}" for k, val in p["constantes"].items())
    regles = "\n".join(f"  - {r['description']} ({r['source']})" for r in d["regles"]) \
        or f"  - {t['aucune']}"

    return f"""{t['titre']}
{ICONES.get(d['niveau'], '')} {t['niveau']} : {d['niveau_libelle']} -> {d['action']}
{t['regles']} :
{regles}

{t['nom']}       : {v(" ".join(filter(None, [p['nom'], p['prenom']])))}
{t['date_naissance']} : {v(p['date_naissance'])}
{t['email']}      : {v(p['email'])}
{t['telephone']}  : {v(p['telephone'])}
{t['patient']}   : {v(p['age'])} {t['ans']}, {v(p['sexe'])}
{t['localisation']} : {v(p['localisation'])}
{t['motif']}     : {v(p['motif'])}
{t['symptomes']} : {v(', '.join(d['symptomes']))}
{t['debut']}     : {v(p['debut'])} | {t['intensite']} : {v(p['intensite'])}/10 | {t['evolution']} : {v(p['evolution'])}
{t['constantes']} : {v(constantes)}
{t['antecedents']} : {v(p['antecedents'])}
{t['traitements']} : {v(p['traitements'])}
{t['allergies']}   : {v(p['allergies'])}
{t['remarques']}   : {v(p['remarques'])}
{t['rendez_vous']}  : {v(p['rendez_vous_libelle'])}
{t['carte_assurance']} : {v(p['carte_assurance'])}

{t['pied']}
"""
