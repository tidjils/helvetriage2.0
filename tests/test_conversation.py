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


def test_sans_appareil_pas_de_questions_de_constantes_et_fin_bleu(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"sexe": "Mann", "appareils": "nein, keine"})
    # Recueil complet sans signe d'alerte : bleu (rappel au prochain créneau)
    assert tour.terminee and tour.niveau == "bleu"
    assert conversation.dossier.constantes == {}
    assert "Hausarzt" in tour.orientation
    fiche = conversation.fiche()
    assert fiche["niveau_libelle"] == "BLAU"
    assert fiche["regles"][0]["description"] == "Befragung vollständig, keine Warnzeichen erkannt"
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
    conversation.repondre("079 123 45 67")         # téléphone
    tour = conversation.repondre("Starke Brustschmerzen, es drückt und strahlt in den linken Arm")
    assert "JETZT NOCH" in tour.message                 # vérification : encore maintenant ?
    assert [c["valeur"] for c in tour.choix] == ["@present", "@passe", "@inconnu"]   # boutons
    tour = conversation.repondre("ja")
    assert tour.terminee and tour.niveau == "rouge" and "144" in tour.message
    assert "0791234567" in tour.message                   # suivi : l'équipe rappelle ensuite
    fiche = conversation.fiche()
    assert "Schmerzen / Druck in der Brust" in fiche["symptomes"]
    assert fiche["regles"][0]["source"].startswith("Schweizerische Herzstiftung")


def test_negation_ne_declenche_pas(conversation):
    conversation.demarrer()
    conversation.repondre("Ja")
    conversation.repondre("079 123 45 67")         # téléphone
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
    conversation.repondre("079 123 45 67")         # téléphone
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
    conversation.repondre("079 123 45 67")         # téléphone
    tour = conversation.repondre("Meine Tochter hat Putzmittel getrunken")
    assert not tour.terminee
    assert "145" in tour.message and "15 Minuten" in tour.message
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
    c.repondre("079 123 45 67")         # téléphone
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
    c.repondre("079 123 45 67")         # téléphone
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
    c.repondre("079 123 45 67")         # téléphone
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


def test_echange_interrompu_reste_non_classe(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, arret="nom")
    assert conversation.triage.niveau == "non_classe"     # jamais « bleu » sans recueil complet


# -- Vertige : question complémentaire « se déplacer sans aide ? » ----------------------

def test_vertige_sans_pouvoir_se_deplacer_rouge(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    conversation.repondre("079 123 45 67")         # téléphone
    tour = conversation.repondre("Mir ist seit heute Morgen extrem schwindlig")
    assert "ohne fremde Hilfe" in tour.message            # question posée tout de suite
    tour = conversation.repondre("nein")
    assert tour.terminee and tour.niveau == "rouge" and "144" in tour.message


def test_vertige_mais_se_deplace_jaune_rappel_30_minutes(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    conversation.repondre("079 123 45 67")         # téléphone
    conversation.repondre("Mir ist schwindlig")
    tour = conversation.repondre("ja")
    assert "30 Minuten" in tour.message                   # prévenu tout de suite
    assert "in der Schweiz" in tour.message               # puis le recueil continue
    tour = repondre_jusqua(conversation)
    assert tour.terminee and tour.niveau == "jaune"
    assert tour.choix == [] and "30 Minuten" in tour.message   # pas de créneau : rappel sous 30 min
    assert tour.options[0]["titre"] == "Ärztlicher Rückruf innert 30 Min."


def test_vertige_violent_pas_de_question_complementaire(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    conversation.repondre("079 123 45 67")         # téléphone
    tour = conversation.repondre("heftiger Schwindel, ich kann nicht mehr gehen")
    assert tour.terminee and tour.niveau == "rouge"


def test_vertige_mentionne_plus_tard_question_posee_une_fois(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, arret="evolution")
    tour = conversation.repondre("schlimmer, jetzt ist mir auch schwindlig")
    assert "ohne fremde Hilfe" in tour.message
    conversation.repondre("ja")
    assert conversation.triage.niveau == "jaune"


# -- Bébé avec de la fièvre ----------------------------------------------------------

def _bebe(conversation, age: str, temperature: str):
    conversation.demarrer()
    return repondre_jusqua(conversation, {"motif_texte": "Mein Baby hat Fieber", "date_naissance": "weiss nicht",
                                          "age": age, "sexe": "Knabe", "appareils": "Thermometer",
                                          "temperature": temperature})


def test_bebe_2_mois_fievre_38_orange_rappel_15_minutes(conversation):
    tour = _bebe(conversation, "2 Monate", "38.2")
    assert tour.niveau == "orange" and "15 Minuten" in tour.message


def test_bebe_5_mois_fievre_38_orange_a_valider(conversation):
    tour = _bebe(conversation, "5 Monate", "38.5")
    assert tour.niveau == "orange"
    assert conversation.fiche()["regles"][0]["a_valider"]


def test_bebe_8_mois_fievre_38_pas_de_regle_bebe(conversation):
    tour = _bebe(conversation, "8 Monate", "38.5")
    assert tour.niveau == "bleu"


def test_grossesse_et_saignement_orange(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"motif_texte": "Ich habe eine vaginale Blutung", "sexe": "Frau",
                                          "grossesse": "ja"})
    assert tour.niveau == "orange"


def test_glycemie_en_mg_dl_convertie(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"motif_texte": "Ich zittere", "appareils": "Blutzuckermessgerät",
                                          "glycemie": "60"})
    assert conversation.dossier.constantes["glycemie"] == 3.3
    assert tour.niveau == "orange"


def test_chimio_dans_les_traitements_et_fievre(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"motif_texte": "Ich habe Fieber seit heute Morgen",
                                          "traitements": "Chemotherapie seit 2 Wochen"})
    assert "chimiotherapie" in conversation.dossier.symptomes      # repéré dans les traitements
    assert tour.niveau == "orange"


def test_antecedents_ne_declenchent_pas_les_symptomes_passes(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"antecedents": "Herzinfarkt vor 5 Jahren, Brustschmerzen damals"})
    assert "douleur_thoracique" not in conversation.dossier.symptomes
    assert tour.niveau == "bleu"


def test_enfant_par_l_age_fievre_et_respiration_rapide_rouge(conversation):
    conversation.demarrer()
    from datetime import date, timedelta
    naissance = (date.today() - timedelta(days=700)).strftime("%d.%m.%Y")   # ~2 ans
    tour = repondre_jusqua(conversation, {"motif_texte": "Fieber und atmet sehr schnell",
                                          "date_naissance": naissance, "sexe": "Knabe"})
    assert "enfant" in conversation.dossier.symptomes
    assert tour.terminee and tour.niveau == "rouge"


def test_mon_fils_adulte_pas_de_regle_enfant(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"motif_texte": "Mein Sohn atmet schnell", "date_naissance": "14.03.1990"})
    assert "enfant" not in conversation.dossier.symptomes      # l'âge l'emporte sur « mon fils »



# -- Faux rouges : « est-ce en ce moment ? » ---------------------------------------------

def _douleur(conversation, texte="Ich hatte Brustschmerzen"):
    conversation.demarrer()
    conversation.repondre("ja")
    conversation.repondre("079 123 45 67")
    return conversation.repondre(texte)


def test_douleur_passee_devient_orange_et_la_consultation_continue(conversation):
    tour = _douleur(conversation)
    assert "JETZT NOCH" in tour.message
    tour = conversation.repondre("nein, ganz vorbei")
    assert "ÜBERHAUPT NICHT MEHR" in tour.message         # relecture avant de baisser le niveau
    tour = conversation.repondre("@confirme")
    assert not tour.terminee                              # pas de 144 : la consultation continue
    assert "wiederkommt" in tour.message                  # filet de sécurité : si ça revient, 144
    assert "15 Minuten" in tour.message and "in der Schweiz" in tour.message
    assert conversation.triage.niveau == "orange"
    assert "Schmerzen / Druck in der Brust (nicht mehr vorhanden)" in conversation.fiche()["symptomes"]


def test_reponse_pas_claire_144(conversation):
    _douleur(conversation)
    tour = conversation.repondre("weiss nicht genau")
    assert not tour.terminee and tour.choix                # on redemande une fois, avec des boutons
    tour = conversation.repondre("hmm")
    assert tour.terminee and tour.niveau == "rouge"      # toujours pas clair : 144


def test_douleur_passee_mentionnee_a_nouveau_reste_passee(conversation):
    _douleur(conversation)
    conversation.repondre("nein")
    conversation.repondre("ja, stimmt")                   # relecture confirmée
    tour = repondre_jusqua(conversation, {"remarques": "wie gesagt, Brustschmerzen gestern"})
    assert tour.niveau == "orange"                       # pas de nouvelle question, pas de 144


def test_avc_meme_passe_reste_144_sans_question(conversation):
    tour = _douleur(conversation, "Mein Vater hatte plötzlich einen hängenden Mundwinkel")
    assert tour.terminee and tour.niveau == "rouge"      # Herzstiftung : 144 même si c'est passé


def test_telephone_valide_et_refus(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    tour = conversation.repondre("123")
    assert "unvollständig" in tour.message
    conversation.repondre("+41 79 123 45 67")
    assert conversation.dossier.telephone == "+41791234567"



# -- Ambiguïtés : on parle souvent du DÉBUT au passé ------------------------------------
@pytest.mark.parametrize("langue, reponse, attendu", [
    ("fr", "ça a commencé hier et j'ai encore mal", "144"),
    ("fr", "j'ai plus mal qu'hier", "144"),                 # « plus » = davantage
    ("fr", "hier", "redemande"),                            # un mot de temps ne dit pas « fini »
    ("fr", "ça va mieux", "redemande"),                     # mieux, mais encore là ?
    ("fr", "je n'ai plus mal", "relecture"),
    ("fr", "@inconnu", "144"),                              # bouton « je ne sais pas »
    ("de", "Es hat gestern angefangen und ist immer noch da", "144"),
    ("de", "Seit gestern, war schlimmer", "144"),
    ("de", "gestern", "redemande"),
    ("de", "nein, jetzt nicht mehr", "relecture"),
    ("en", "it started yesterday and I still have it", "144"),
    ("en", "I had it yesterday", "redemande"),
    ("en", "no, it's gone now", "relecture"),
])
def test_reponses_ambigues(langue, reponse, attendu):
    script, textes = charger_contenus(langue)
    c = Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                     charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), langue,
                     detecteur=DetecteurSymptomes(RACINE / "data" / "symptomes.yaml"))
    c.demarrer()
    c.repondre({"fr": "oui", "de": "ja", "en": "yes"}[langue])
    c.repondre("079 123 45 67")
    c.repondre({"fr": "j'ai eu mal à la poitrine", "de": "Ich hatte Brustschmerzen", "en": "I had chest pain"}[langue])
    tour = c.repondre(reponse)
    if attendu == "144":
        assert tour.terminee and tour.niveau == "rouge"
    elif attendu == "redemande":
        assert c.phase == "actuel" and c._etape_actuel == "question" and tour.choix
    else:
        assert c.phase == "actuel" and c._etape_actuel == "relecture"


@pytest.mark.parametrize("reponse, attendu", [
    ("ja, stimmt", "orange"), ("@confirme", "orange"),
    ("ja, aber es tut noch ein bisschen weh", "144"), ("nein", "144"), ("@encore", "144"), ("hmm", "144"),
])
def test_relecture(conversation, reponse, attendu):
    _douleur(conversation)
    conversation.repondre("@passe")
    tour = conversation.repondre(reponse)
    if attendu == "144":
        assert tour.terminee and tour.niveau == "rouge"
    else:
        assert not tour.terminee and conversation.triage.niveau == "orange"


def test_relecture_non_144(conversation):
    _douleur(conversation)
    conversation.repondre("@passe")
    tour = conversation.repondre("@encore")              # « non, j'en ai encore un peu »
    assert tour.terminee and tour.niveau == "rouge"
