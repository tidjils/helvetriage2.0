"""Base de données (dossier patient persistant) et connexion du personnel."""

import pytest

from assistant.auth import ErreurConnexion, hacher, verifier
from assistant.service import ServiceConversations
from tests.aide import repondre_jusqua

CARTE = "80756012345678901234"


def parcours(service, reponses=None, carte=True):
    ident = service.creer("de")["id"]
    repondre_jusqua(service.sessions[ident].conversation, {"sexe": "Frau", **(reponses or {})})
    service.envoyer(ident, "1")                             # 1er créneau
    service.envoyer(ident, CARTE if carte else "nicht dabei")
    return ident


def test_tout_survit_au_redemarrage(tmp_path):
    fichier = tmp_path / "patients.db"
    avant = ServiceConversations(base=fichier)
    ident = parcours(avant)
    rdv = avant.fiche(ident)["patient"]["rendez_vous"]

    apres = ServiceConversations(base=fichier)              # « on ferme et on relance le serveur »
    assert [f["id"] for f in apres.liste_fiches()] == [ident]
    fiche = apres.fiche(ident, "fr")
    assert fiche["patient"]["nom"] == "Muster" and fiche["patient"]["carte_assurance"] == CARTE
    assert fiche["niveau_libelle"] == "NON CLASSÉ"           # libellés dans la langue demandée
    assert fiche["statut"] == "a_rappeler"                   # un rappel réservé = à rappeler
    # le créneau réservé n'est plus proposé après le redémarrage
    from datetime import datetime
    assert datetime.fromisoformat(rdv) not in apres.agenda.prochains(30)


def test_meme_patient_retrouve_avec_son_historique():
    s = ServiceConversations()
    premier = parcours(s, {"motif_texte": "Halsweh"})
    second = parcours(s, {"motif_texte": "Rückenschmerzen", "nom": "  muster ", "prenom": "ANNA"})
    f1, f2 = s.fiche(premier), s.fiche(second)
    assert f1["patient_id"] == f2["patient_id"] is not None
    assert [h["motif"] for h in f2["historique"]] == ["Halsweh"]


def test_statut_et_notes():
    s = ServiceConversations()
    ident = parcours(s)
    s.changer_statut(ident, "traite")
    notes = s.ajouter_note(ident, "Dr. Weber", "Rückruf erledigt, Patientin beruhigt.")
    fiche = s.fiche(ident)
    assert fiche["statut"] == "traite" and fiche["notes"][0]["auteur"] == "Dr. Weber"
    assert notes == fiche["notes"]
    with pytest.raises(ValueError):
        s.changer_statut(ident, "n_importe_quoi")
    with pytest.raises(ValueError):
        s.ajouter_note(ident, "x", "   ")


def test_cas_traites_en_bas_de_liste():
    s = ServiceConversations()
    a, b = parcours(s), parcours(s, {"nom": "Meier"})
    s.changer_statut(b, "traite")
    assert [f["id"] for f in s.liste_fiches()] == [a, b]


def test_non_eligibles_hors_liste_mais_comptes_dans_les_statistiques():
    s = ServiceConversations()
    parcours(s)
    etranger = s.creer("de")["id"]
    for reponse in ("ja", "079 123 45 67", "Halsweh", "nein"):          # « Befinden Sie sich in der Schweiz? » -> nein
        dernier = s.envoyer(etranger, reponse)
    assert dernier["terminee"] and dernier["options"][0]["telephone"] == "112"
    assert len(s.liste_fiches()) == 1
    stats = s.statistiques()
    assert stats["total"] == 2 and stats["par_acces"]["etranger"] == 1
    assert stats["par_acces"]["resident"] == 1 and stats["patients"] == 1
    assert stats["par_jour"][-1]["nombre"] == 2


def test_agenda_equipe_et_export_csv():
    s = ServiceConversations()
    ident = parcours(s)
    rappels = s.agenda_equipe("de")
    assert [r["id"] for r in rappels] == [ident] and rappels[0]["nom"] == "Muster Anna"
    csv = s.export_csv("de")
    assert csv.startswith("﻿id;cree_le") and "Muster;Anna;1965-03-14" in csv and CARTE in csv


# -- Connexion -----------------------------------------------------------------------
def test_mot_de_passe_jamais_en_clair():
    empreinte = hacher("geheim123")
    assert "geheim123" not in empreinte and verifier("geheim123", empreinte)
    assert not verifier("falsch", empreinte)
    assert hacher("geheim123") != empreinte                 # sel aléatoire


def test_premier_demarrage_cree_un_admin_une_seule_fois():
    s = ServiceConversations()
    mdp = s.auth.assurer_admin()
    assert mdp and s.auth.assurer_admin() is None
    session = s.auth.connecter("admin", mdp)
    assert session["utilisateur"]["role"] == "admin"
    assert s.auth.utilisateur_par_jeton(session["jeton"])["identifiant"] == "admin"


def test_connexion_roles_desactivation_et_blocage():
    s = ServiceConversations()
    u = s.auth.creer("Dr.Weber", "Dr. Weber", "medecin", "sicher-123")
    assert u["identifiant"] == "dr.weber" and "mot_de_passe" not in u
    jeton = s.auth.connecter("dr.weber", "sicher-123")["jeton"]
    s.auth.modifier(u["id"], actif=False)
    assert s.auth.utilisateur_par_jeton(jeton) is None         # désactivé = déconnecté partout
    with pytest.raises(ErreurConnexion):
        s.auth.connecter("dr.weber", "sicher-123")
    s.auth.modifier(u["id"], actif=True)
    for _ in range(5):
        with pytest.raises(ErreurConnexion):
            s.auth.connecter("dr.weber", "faux")
    with pytest.raises(ErreurConnexion, match="bloque"):
        s.auth.connecter("dr.weber", "sicher-123")             # même le bon mot de passe : bloqué 5 min


def test_regles_des_comptes():
    s = ServiceConversations()
    with pytest.raises(ValueError):
        s.auth.creer("x", "X", "chef", "longmotdepasse")        # rôle inconnu
    with pytest.raises(ValueError):
        s.auth.creer("x", "X", "operateur", "court")            # mot de passe trop court
    s.auth.creer("x", "X", "operateur", "longmotdepasse")
    with pytest.raises(ValueError):
        s.auth.creer("X", "X", "operateur", "longmotdepasse")   # identifiant déjà pris
    assert s.auth.utilisateur_par_jeton("inventé") is None
