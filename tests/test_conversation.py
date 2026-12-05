"""Tests de la conversation guidée en allemand (sans LLM)."""

from pathlib import Path

import pytest

from assistant.core.conversation import Conversation
from assistant.core.langue import charger_contenus
from assistant.core.orientation import charger_numeros
from assistant.core.symptomes import DetecteurSymptomes
from assistant.core.triage import MoteurTriage
from tests.aide import repondre_jusqua

RACINE = Path(__file__).parents[1]


@pytest.fixture
def conversation():
    script, textes = charger_contenus("de")
    return Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                        charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), "de",
                        detecteur=DetecteurSymptomes(RACINE / "data" / "symptomes.yaml"))


def test_accueil_avec_avertissement_et_premiere_question(conversation):
    accueil = conversation.demarrer()
    assert "keine Diagnose" in accueil and "Bewusstsein" in accueil


def test_personne_inconsciente_rouge_immediatement(conversation):
    conversation.demarrer()
    tour = conversation.repondre("Nein, sie reagiert nicht")
    assert tour.terminee and tour.niveau == "rouge"
    assert "144" in tour.message and "144" in tour.orientation


def test_reponse_ambigue_relance(conversation):
    conversation.demarrer()
    tour = conversation.repondre("vielleicht")
    assert not tour.terminee and "Ja oder Nein" in tour.message


def test_parcours_complet_avec_tension_basse_et_pouls_rapide(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"motif_texte": "Mir ist schwindlig und ich bin sehr schwach",
                                   "intensite": "7", "evolution": "schlimmer",
                                   "appareils": "Ja, ein Blutdruckmessgerät"}, arret="pas")
    tour = conversation.repondre("95 zu 60")          # remplit aussi la diastolique
    assert "Puls" in tour.message                     # la question du « unteren Wert » est sautée
    tour = conversation.repondre("Puls 120")
    assert tour.terminee and tour.niveau == "rouge"
    assert conversation.dossier.constantes == {"pas": 95, "pad": 60, "fc": 120}


def test_habitude_orale_9_de_tension(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"motif_texte": "Kopfweh", "appareils": "Blutdruckmessgerät"},
                    arret="pas")
    conversation.repondre("9")
    assert conversation.dossier.constantes["pas"] == 90


def test_sans_appareil_pas_de_questions_de_constantes_et_fin_non_classe(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"sexe": "Mann", "appareils": "nein, keine"})
    assert tour.terminee and tour.niveau == "non_classe"    # jamais « vert » par défaut
    assert conversation.dossier.constantes == {}
    assert "Hausarzt" in tour.orientation
    fiche = conversation.fiche()
    assert fiche["niveau_libelle"] == "NICHT EINGESTUFT"
    assert fiche["patient"]["motif"] == "Halsweh"


def test_question_grossesse_seulement_pour_une_femme(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"sexe": "Frau"}, arret="grossesse")
    assert conversation.questions[conversation.index]["champ"] == "grossesse"


def test_pas_de_question_grossesse_pour_un_homme(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"sexe": "Mann"})
    assert conversation.dossier.grossesse is None


def test_douleur_thoracique_detectee_des_le_motif(conversation):
    conversation.demarrer()
    conversation.repondre("Ja")
    tour = conversation.repondre("Starke Brustschmerzen, es drückt und strahlt in den linken Arm")
    assert tour.terminee and tour.niveau == "rouge" and "144" in tour.message   # 2e question !
    fiche = conversation.fiche()
    assert "Schmerzen / Druck in der Brust" in fiche["symptomes"]
    assert fiche["regles"][0]["source"].startswith("Schweizerische Herzstiftung")


def test_negation_ne_declenche_pas(conversation):
    conversation.demarrer()
    conversation.repondre("Ja")
    tour = conversation.repondre("Husten, aber keine Atemnot und keine Brustschmerzen")
    assert not tour.terminee
    assert conversation.dossier.symptomes == set()


def test_antecedents_ne_declenchent_pas(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"motif_texte": "Rückenschmerzen"}, arret="antecedents")
    tour = conversation.repondre("Herzinfarkt vor 5 Jahren, seitdem manchmal Atemnot")
    assert not tour.terminee                     # on ne cherche pas dans les antécédents


def test_idees_suicidaires_donnent_aussi_le_143(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    tour = conversation.repondre("Ich kann nicht mehr, ich will nicht mehr leben")
    assert tour.niveau == "rouge" and "143" in tour.orientation and "144" in tour.orientation


def test_bebe_age_par_date_de_naissance_et_fievre():
    from datetime import date, timedelta
    script, textes = charger_contenus("de")
    c = Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                     charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), "de")
    c.demarrer()
    naissance = (date.today() - timedelta(days=61)).strftime("%d.%m.%Y")     # ~2 mois
    tour = repondre_jusqua(c, {"motif_texte": "Fieber", "date_naissance": naissance, "sexe": "Junge",
                               "evolution": "schlimmer", "appareils": "ein Fieberthermometer",
                               "temperature": "38,4"})
    assert c.dossier.age == pytest.approx(0.167, abs=0.01)
    assert tour.terminee and tour.niveau == "orange"


def test_intoxication_annoncee_tout_de_suite_puis_recueil_continue(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    tour = conversation.repondre("Meine Tochter hat Putzmittel getrunken")
    assert not tour.terminee
    assert "145" in tour.message and "vorrangig" in tour.message
    assert "in der Schweiz" in tour.message           # la question suivante est quand même posée
    conversation.repondre("ja")
    tour = conversation.repondre("Bern")
    assert "145" not in tour.message                  # annoncé une seule fois


@pytest.fixture
def conversation_localisee():
    from assistant.core.localisation import Localisateur
    script, textes = charger_contenus("de")
    return Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                        charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), "de",
                        localisateur=Localisateur(None, RACINE / "data" / "localites_principales.yaml"),
                        numeros_du_canton=lambda c: charger_numeros(
                            RACINE / "config" / "numeros_urgence.yaml", c))


def test_lieu_inconnu_on_redemande_puis_on_reconnait(conversation_localisee):
    c = conversation_localisee
    c.demarrer()
    c.repondre("ja")
    c.repondre("Halsweh")
    c.repondre("ja")                                   # en Suisse
    tour = c.repondre("Hinterdupfingen")
    assert "nicht erkannt" in tour.message and "grössere Stadt" in tour.message
    tour = c.repondre("in der Nähe von Lausanne")
    assert "krankenversichert" in tour.message
    assert c.dossier.canton == "VD" and c.numeros["garde"]["numero"] == "058 6 116 116"


def test_lieu_au_plus_deux_relances_puis_on_continue(conversation_localisee):
    c = conversation_localisee
    c.demarrer()
    c.repondre("ja")
    c.repondre("Halsweh")
    c.repondre("ja")                                   # en Suisse
    assert "nicht erkannt" in c.repondre("Xyz").message
    assert "nicht erkannt" in c.repondre("Abc").message
    tour = c.repondre("Qwertz")
    assert "krankenversichert" in tour.message                    # on ne bloque jamais le patient
    assert c.dossier.localisation_texte == "Qwertz" and c.dossier.canton is None


def test_lieu_refus_on_continue_sans_insister(conversation_localisee):
    c = conversation_localisee
    c.demarrer()
    c.repondre("ja")
    c.repondre("Halsweh")
    c.repondre("ja")                                   # en Suisse
    assert "krankenversichert" in c.repondre("Weiss nicht").message



def test_identite_date_et_email(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"nom": "Müller", "prenom": "Hans", "date_naissance": "1.2.1950",
                                   "email": "Hans.Mueller@Beispiel.CH"}, arret="debut")
    d = conversation.dossier
    assert (d.nom, d.prenom, d.date_naissance.year) == ("Müller", "Hans", 1950)
    assert d.age >= 75 and d.email == "hans.mueller@beispiel.ch"
    fiche = conversation.fiche()["patient"]
    assert fiche["date_naissance"] == "01.02.1950" and fiche["nom"] == "Müller"


def test_date_incomprise_relance_puis_age_si_echec(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, arret="date_naissance")
    tour = conversation.repondre("im Frühling")
    assert "TT.MM.JJJJ" in tour.message
    for _ in range(3):
        tour = conversation.repondre("weiss ich gerade nicht genau")
    assert "Wie alt" in tour.message                  # la question de l'âge prend le relais


def test_date_refus_passe_directement_a_l_age(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, arret="date_naissance")
    assert "Wie alt" in conversation.repondre("weiss nicht").message


def test_email_invalide_relance_et_refus(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, arret="email")
    assert "nicht korrekt" in conversation.repondre("anna at beispiel").message
    tour = conversation.repondre("Ich habe keine")
    assert "Seit wann" in tour.message and conversation.dossier.email is None


def test_nom_ne_declenche_pas_de_symptome(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"nom": "Blau", "prenom": "Krampf"}, arret="debut")
    assert conversation.dossier.symptomes == set()
