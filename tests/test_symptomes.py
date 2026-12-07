"""Détection des signes d'alerte : formulations libres, fautes, négations."""

import pytest

from assistant.core.langue import RACINE
from assistant.core.symptomes import DetecteurSymptomes


@pytest.fixture(scope="module")
def detecteur():
    return DetecteurSymptomes(RACINE / "data" / "symptomes.yaml")


@pytest.mark.parametrize("texte, symptome", [
    # « pas » fait partie du symptôme : ce n'est pas une négation
    ("j'arrive pas à respirer", "detresse_respiratoire"),
    ("je n'arrive plus à respirer depuis ce matin", "detresse_respiratoire"),
    ("je peux plus respirer", "detresse_respiratoire"),
    ("on arrive pas à le réveiller", "inconscience"),
    ("ich krieg keine Luft", "detresse_respiratoire"),
    ("wir können ihn nicht wecken", "inconscience"),
    # une conjonction coupe la négation
    ("pas de fièvre mais mal à la poitrine", "douleur_thoracique"),
    ("kein Fieber, aber Druck auf der Brust", "douleur_thoracique"),
    ("no fever but chest pain", "douleur_thoracique"),
    # vertige
    ("j'ai des vertiges", "vertige"),
    ("mir ist schwindlig", "vertige"),
    ("I feel dizzy", "vertige"),
    # 2e série (déc. 2026)
    ("j'ai des fourmillements dans le bras gauche depuis 3 jours", "fourmillements_un_cote"),
    ("mein Puls ist unregelmässig", "palpitations"),
    ("my heart is racing", "palpitations"),
    ("j'ai été opéré du genou il y a 10 jours", "operation_recente"),
    ("Seit der Operation ist meine Wade geschwollen", "douleur_mollet"),
    ("je n'arrive plus à avaler ma salive", "gorge_bloquee"),
    ("Er kann nicht mehr schlucken und sabbert", "gorge_bloquee"),
    ("mon fils a le ventre tout dur", "ventre_dur"),
    ("Ich hab keinen Stuhlgang und keine Winde", "occlusion"),
    ("pas de selles ni de gaz depuis hier", "occlusion"),
    ("j'urine très peu depuis hier", "urines_diminuees"),
    ("fièvre tous les soirs depuis 3 semaines", "fievre_prolongee"),
    ("je transpire la nuit", "sueurs_nocturnes"),
    ("das Baby wurde gestern geimpft", "vaccin_recent"),
])
def test_detecte(detecteur, texte, symptome):
    assert symptome in detecteur.detecter(texte)


@pytest.mark.parametrize("texte", [
    "pas de douleur à la poitrine",
    "keine Atemnot",
    "no chest pain",
    "pas de vertige",
    "kein Schwindel",
])
def test_negation_respectee(detecteur, texte):
    assert detecteur.detecter(texte) == set()


@pytest.mark.parametrize("texte, attendus", [
    ("Mein Vater ist plötzlich ganz verwirrt", {"confusion"}),
    ("il est tombé de l'échelle", {"chute_hauteur"}),
    ("fièvre et la nuque raide", {"fievre", "raideur_nuque"}),
    ("des petites taches qui ne s'effacent pas", {"eruption_non_effacable"}),
    ("je suis enceinte et j'ai des pertes de sang", {"grossesse", "saignement_vaginal"}),
    ("I hit my head and threw up", {"choc_tete", "vomissement"}),
    ("schwarzer Stuhl seit gestern", {"selles_noires"}),
    ("je n'arrive pas à uriner depuis ce matin", {"retention_urinaire"}),
    ("Hodenschmerzen seit einer Stunde", {"douleur_testicule"}),
    ("he got an electric shock", {"electrocution"}),
    ("die Fruchtblase ist geplatzt", {"accouchement"}),
])
def test_nouveaux_signes(detecteur, texte, attendus):
    assert attendus <= detecteur.detecter(texte)


@pytest.mark.parametrize("texte", ["hypotension connue", "les douleurs ne disparaissent pas", "pas de fièvre",
                                   "je suis confus de vous déranger"])
def test_pas_de_faux_positif(detecteur, texte):
    assert detecteur.detecter(texte) == set()


@pytest.mark.parametrize("texte, attendu", [
    ("je crache du sang depuis ce matin", "hemoptysie"),
    ("de l'eau de javel dans l'oeil", "urgence_oeil"),
    ("l'os sort de la jambe", "fracture_ouverte"),
    ("er hat den Arm gebrochen", "fracture"),
    ("une coupure profonde à la main", "plaie"),
])
def test_deuxieme_passe(detecteur, texte, attendu):
    assert attendu in detecteur.detecter(texte)


def test_hernie_pas_une_fracture(detecteur):
    assert "fracture" not in detecteur.detecter("Ich habe einen Leistenbruch")


def test_confusion_vraie_toujours_reperee(detecteur):
    assert "confusion" in detecteur.detecter("mon père est confus depuis ce matin")
    assert "confusion" in detecteur.detecter("elle est toute confuse et désorientée")
