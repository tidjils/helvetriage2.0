"""Chef d'orchestre de l'échange, identique pour le chat et le téléphone.

Fonctionnement d'un tour :
1. la réponse du patient est interprétée pour la question en cours
   (nombre, oui/non, texte) ; le LLM, s'il est branché, peut en extraire plus ;
2. le moteur de triage réévalue le niveau : une urgence coupe l'échange ;
3. on passe à la prochaine question utile (conditions, champs déjà remplis) ;
4. quand le script est terminé : message de fin + orientation selon le niveau.

Ce mode « guidé » fonctionne sans LLM : c'est la base sûre. Le LLM ajoute
ensuite la compréhension des réponses libres et des reformulations naturelles.
"""

import re
from dataclasses import replace
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.core.agenda import Agenda, libelle_creneau
from assistant.core.dates import age_en_annees, lire_date
from assistant.core.assurance import VerificateurCarte, VerificateurFormat
from assistant.core.dossier import DossierPatient
from assistant.core.fiche_medecin import fiche_donnees, generer_fiche
from assistant.core.langue import traduire
from assistant.core.localisation import Localisateur
from assistant.core.orientation import (SourceEtablissements, etablissements_proches,
                                        message_orientation, options_orientation)
from assistant.core.symptomes import DetecteurSymptomes, normaliser
from assistant.core.triage import PRIORITAIRES, REGLE_AUCUN_SIGNE, MoteurTriage, ResultatTriage
from assistant.llm.base import ClientLLM, LLMFactice

NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")

# Réponses où l'on ne cherche pas de symptômes (antécédents, traitements… parlent du passé)
SANS_DETECTION = {"localisation_texte", "sexe", "appareils", "antecedents", "traitements", "allergies",
                  "nom", "prenom", "date_naissance", "email", "telephone", "en_suisse", "assure_suisse"}

MAX_RELANCES_LIEU = 2   # ensuite on continue : ne jamais bloquer le patient
MAX_RELANCES = 3        # date de naissance, e-mail : ensuite on passe la question
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TELEPHONE = re.compile(r"\+?[\d][\d\s./()-]{7,}\d")
SAUTER = object()       # réponse « je ne sais pas » : on passe la question
AGE_ENFANT = 16        # en dessous : règles « enfant » (data/regles_triage.yaml)
MAX_ESSAIS_CARTE = 10   # ensuite on continue : le médecin notera l'assurance au rappel

# « 3 Monate », « 2 semaines »… -> âge en années
UNITES_AGE = {"monat": 12, "mois": 12, "month": 12, "woche": 52, "semaine": 52, "week": 52,
              "tag": 365, "jour": 365, "day": 365}


@dataclass
class Tour:
    message: str
    terminee: bool
    niveau: str | None = None        # communiqué seulement à la fin de l'échange
    orientation: str | None = None   # version texte (téléphone, transcription)
    options: list[dict] = field(default_factory=list)   # solutions proposées (cartes)
    choix: list[dict] = field(default_factory=list)     # réponses à cliquer (créneaux…)


class Conversation:
    def __init__(self, moteur: MoteurTriage, script: dict, textes: dict, numeros: dict,
                 langue: str, llm: ClientLLM | None = None,
                 source_etablissements: SourceEtablissements | None = None,
                 detecteur: DetecteurSymptomes | None = None,
                 localisateur: Localisateur | None = None,
                 numeros_du_canton: Callable[[str | None], dict] | None = None,
                 config_orientation: dict | None = None,
                 agenda: Agenda | None = None, nombre_creneaux: int = 3,
                 verificateur_carte: VerificateurCarte | None = None,
                 cantons_touristes: list[str] | None = None):
        self.moteur = moteur
        self.questions = script["questions"]
        self.textes = textes
        self.numeros = numeros
        self.langue = langue
        self.llm = llm or LLMFactice()
        self.source = source_etablissements
        self.detecteur = detecteur
        self.localisateur = localisateur
        self.numeros_du_canton = numeros_du_canton
        self.config_orientation = {"rayon_km": 20, "nombre_max": 3, "etablissements_en_rouge": False,
                                   **(config_orientation or {})}
        self.dossier = DossierPatient()
        self.index = 0
        self.terminee = False
        self._annonces: set[str] = set()     # alertes déjà données au patient (orange, 145…)
        self._relances_lieu = 0
        self._relances: dict[str, int] = {}
        self.triage = ResultatTriage("non_classe", [])
        # Vérification « est-ce en ce moment ? » avant d'envoyer au 144 (faux rouges)
        self._confirmes: set[str] = set()      # signes confirmés présents
        self._passes: set[str] = set()         # signes confirmés passés
        self._a_confirmer: set[str] = set()
        self._question_suspendue: dict | None = None
        self._etape_actuel = "question"        # question -> (relance) -> relecture
        self._relance_actuel = False
        # Fin d'échange non urgente : créneau de rappel, puis carte d'assurance
        self.agenda = agenda
        self.nombre_creneaux = nombre_creneaux
        self.phase = "recueil"                 # recueil -> creneau -> carte -> terminée
        self._propositions: list = []
        self._essais_carte = 0
        self.verificateur_carte = verificateur_carte or VerificateurFormat()
        # Touristes acceptés seulement dans ces cantons (config/settings.yaml)
        self.cantons_touristes = [c.upper() for c in (cantons_touristes or ["VS"])]

    # -- Démarrage --------------------------------------------------------------
    def demarrer(self) -> str:
        message = f"{self.textes['avertissement']}\n\n{self._question_courante()}"
        self._noter("assistant", message)
        return message

    # -- Un tour de conversation -------------------------------------------------
    def repondre(self, message_patient: str) -> Tour:
        if self.terminee:
            return Tour(self.textes["relances"]["terminee"].format(urgence=self._urgence()), True)

        self._noter("patient", message_patient)
        if self.phase == "creneau":
            return self._tour_creneau(message_patient)
        if self.phase == "carte":
            return self._tour_carte(message_patient)
        if self.phase == "actuel":
            return self._tour_actuel(message_patient)
        question = self.questions[self.index]

        valeur = self._interpreter(question, message_patient)
        if valeur is None and question["type"] in ("date", "email", "telephone"):
            champ = question["champ"]
            self._relances[champ] = self._relances.get(champ, 0) + 1
            if self._relances[champ] > MAX_RELANCES:
                valeur = SAUTER                      # on ne bloque pas le patient
            else:
                return self._dire(self.textes["relances"][question["type"]])
        if valeur is None:
            relance = self.textes["relances"]["oui_non" if question["type"] == "oui_non" else "nombre"]
            return self._dire(f"{relance} {self._question_courante()}")

        if question["champ"] == "localisation_texte" and self._relancer_lieu(message_patient):
            relance = self.textes["relances"][
                "lieu_code_postal" if self.localisateur.codes_postaux_disponibles else "lieu_ville"]
            return self._dire(relance)

        self._enregistrer(question, valeur, message_patient)
        if self.detecteur:
            trouves = self.detecteur.detecter(message_patient)
            if question["champ"] in SANS_DETECTION:      # antécédents… : seulement le contexte
                trouves &= self.detecteur.contexte
            # LLM : comprend fautes, dialecte et tournures ; il AJOUTE des signes, n'en retire jamais
            if question["type"] == "texte" and question["champ"] not in SANS_DETECTION:
                trouves |= self._analyse_llm(message_patient)
            # un signe déjà confirmé « passé » reste passé s'il est mentionné à nouveau
            trouves = {f"{s}_passe" if s in self._passes else s for s in trouves}
            self.dossier.symptomes |= trouves
        self.llm.extraire_informations(message_patient, self.dossier)

        self.triage = self.moteur.evaluer(self.dossier)
        if self.triage.niveau == "rouge":
            a_confirmer = self._signes_a_confirmer()
            if a_confirmer:                          # le rouge ne tient qu'à des signes peut-être passés
                return self._demander_si_actuel(a_confirmer, question)
            return self._terminer()                  # l'urgence passe avant tout, pour tout le monde
        return self._suite(question)

    def _suite(self, question: dict) -> Tour:
        """Après le triage (hors rouge) : éligibilité, alerte éventuelle, question suivante."""
        if question.get("eligibilite") and not self._verifier_eligibilite(question["eligibilite"]):
            return self._terminer_non_eligible()

        self._avancer()
        if self.index >= len(self.questions):
            return self._fin_du_recueil()
        # Question complémentaire à un symptôme (vertige…) : sa réponse peut changer le
        # niveau, on prévient donc le patient seulement après.
        complementaire = "symptome" in (self.questions[self.index].get("si") or {})
        alerte = None if complementaire else self._alerte_immediate()
        question = self._question_courante()
        return self._dire(f"{alerte}\n\n{question}" if alerte else question)

    # -- LLM (facultatif) -------------------------------------------------------------
    def _symptomes_connus(self) -> dict[str, str]:
        return {ident: traduire(libelle, self.langue) for ident, libelle in self._libelles().items()
                if not ident.endswith("_passe")}

    def _analyse_llm(self, message: str) -> set[str]:
        try:
            return self.llm.analyser(message, self._symptomes_connus(), self.langue).trouves()
        except Exception:
            return set()                              # panne du LLM : les mots-clés suffisent

    # -- « Est-ce en ce moment ? » : éviter d'envoyer au 144 pour un signe passé ----------
    def _signes_a_confirmer(self) -> set[str]:
        """Signes à vérifier si, sans eux (rendus « passés »), le cas ne serait plus rouge."""
        if not self.detecteur:
            return set()
        candidats = (self.dossier.symptomes & self.detecteur.peut_etre_passe) - self._confirmes
        if not candidats:
            return set()
        symptomes = (self.dossier.symptomes - candidats) | {f"{s}_passe" for s in candidats}
        if self.moteur.evaluer(replace(self.dossier, symptomes=symptomes)).niveau == "rouge":
            return set()                             # rouge de toute façon : pas de question
        return candidats

    def _demander_si_actuel(self, signes: set[str], question: dict) -> Tour:
        self.phase = "actuel"
        self._etape_actuel = "question"
        self._relance_actuel = False
        self._a_confirmer = signes
        self._question_suspendue = question
        return self._dire_avec_choix(self.textes["actuel"]["question"].format(symptomes=self._libelles_a_confirmer()),
                                     ["present", "passe", "inconnu"])

    def _libelles_a_confirmer(self) -> str:
        return ", ".join(sorted(traduire(self._libelles().get(s, s), self.langue) for s in self._a_confirmer))

    def _dire_avec_choix(self, message: str, cles: list[str]) -> Tour:
        """Boutons à cliquer : la réponse n'est plus à formuler, donc plus d'ambiguïté."""
        boutons = self.textes["actuel"]["boutons"]
        self._noter("assistant", message)
        return Tour(message, False, choix=[{"valeur": f"@{c}", "libelle": boutons[c]} for c in cles])

    def _comprendre_actuel(self, texte: str) -> str | None:
        """« Encore maintenant ? » -> "present", "passe" ou None (ambigu).

        Les gens racontent souvent le DÉBUT au passé (« j'ai eu mal hier ») : un mot de
        temps ne suffit jamais à conclure que c'est fini. « Passé » seulement si la réponse
        le dit clairement et ne contient aucun indice que ça continue.
        """
        norm = normaliser(texte)
        t = self.textes["actuel"]
        encore = any(f" {normaliser(e).strip()} " in norm for e in t["encore"])
        termine = any(f" {normaliser(e).strip()} " in norm for e in t["termine"])
        if encore and not termine:
            return "present"
        if termine and not encore:
            return "passe"
        return None                                   # rien de clair, ou les deux à la fois

    def _tour_actuel(self, texte: str) -> Tour:
        """Encore là -> 144. Terminé -> relecture (« plus du tout, c'est bien ça ? »), puis orange.
        Ambigu -> le LLM aide ; sinon on redemande UNE fois avec des boutons ; toujours ambigu -> 144."""
        if self._etape_actuel == "relecture":
            return self._tour_relecture(texte)
        bouton = texte.strip()
        if bouton in ("@present", "@passe", "@inconnu"):
            etat = bouton[1:]
        else:
            etat = self._comprendre_actuel(texte)
            if etat is None:
                try:
                    etat = self.llm.symptome_actuel(texte, [self._libelles_a_confirmer()], self.langue)
                except Exception:
                    etat = None
        if etat is None and not self._relance_actuel:
            self._relance_actuel = True
            return self._dire_avec_choix(self.textes["actuel"]["relance"], ["present", "passe", "inconnu"])
        if etat != "passe":                           # encore là, « je ne sais pas », ou ambigu : 144
            return self._confirmer_present()
        # Avant de baisser le niveau : relecture, comme on relit un chiffre au téléphone
        self._etape_actuel = "relecture"
        return self._dire_avec_choix(
            self.textes["actuel"]["relecture"].format(symptomes=self._libelles_a_confirmer()),
            ["confirme", "encore"])

    def _tour_relecture(self, texte: str) -> Tour:
        """Seul un « oui, plus du tout » clair fait passer en orange. Tout le reste : 144."""
        reponse = texte.strip()
        if reponse in ("@confirme", "@encore"):
            confirme = reponse == "@confirme"
        else:
            # Ici « oui » veut dire « oui, c'est bien terminé » : on cherche donc un oui, sans
            # « non » ni indice que ça continue (« encore », « toujours »… hors oui/non).
            mots = set(re.findall(r"\w+", texte.lower()))
            norm = normaliser(texte)
            oui_non = set(self.textes["oui"]) | set(self.textes["non"])
            continue_ = any(f" {normaliser(e).strip()} " in norm
                            for e in self.textes["actuel"]["encore"] if e not in oui_non)
            confirme = bool(mots & set(self.textes["oui"])) and not mots & set(self.textes["non"]) \
                and not continue_
        if not confirme:
            return self._confirmer_present()
        self.phase = "recueil"
        signes, self._a_confirmer = self._a_confirmer, set()
        self._passes |= signes
        self.dossier.symptomes = (self.dossier.symptomes - signes) | {f"{s}_passe" for s in signes}
        self.triage = self.moteur.evaluer(self.dossier)
        if self.triage.niveau == "rouge":            # un autre signe impose quand même le 144
            return self._terminer()
        # Filet de sécurité : la consigne « si ça revient, 144 » est donnée tout de suite
        filet = self.textes["actuel"]["filet"].format(urgence=self._urgence())
        tour = self._suite(self._question_suspendue)
        tour.message = f"{filet}\n\n{tour.message}"
        return tour

    def _confirmer_present(self) -> Tour:
        self.phase = "recueil"
        self._confirmes |= self._a_confirmer
        self._a_confirmer = set()
        self.triage = self.moteur.evaluer(self.dossier)
        return self._terminer()

    # -- Fiche pour le médecin ------------------------------------------------------
    def _libelles(self) -> dict:
        return self.detecteur.libelles if self.detecteur else {}

    def fiche(self, textes: dict | None = None, langue: str | None = None) -> dict:
        """Fiche du médecin ; par défaut dans la langue du patient, sinon dans celle demandée."""
        return fiche_donnees(self.dossier, self.triage, textes or self.textes, langue or self.langue,
                             self._libelles())

    def fiche_texte(self, textes: dict | None = None, langue: str | None = None) -> str:
        return generer_fiche(self.dossier, self.triage, textes or self.textes, langue or self.langue,
                             self._libelles())

    # -- Interprétation des réponses ------------------------------------------------
    def _interpreter(self, question: dict, texte: str):
        texte = texte.strip()
        if question["type"] == "nombre":
            nombres = [float(n.replace(",", ".")) for n in NOMBRE.findall(texte)]
            if not nombres:
                return None
            return nombres                      # liste : « 140/90 » donne deux valeurs
        if question["type"] == "email":
            if trouve := EMAIL.search(texte):
                return trouve.group(0).lower()
            mots = set(re.findall(r"[\w']+", texte.lower()))
            refus = self.textes.get("refus_email", [])
            if any(r in mots or (" " in r and r in texte.lower()) for r in refus):
                return SAUTER
            return None
        if question["type"] == "telephone":
            if trouve := TELEPHONE.search(texte):
                chiffres = re.sub(r"\D", "", trouve.group(0))
                if 9 <= len(chiffres) <= 15:
                    return ("+" if trouve.group(0).startswith("+") else "") + chiffres
            mots = set(re.findall(r"[\w']+", texte.lower()))
            if mots & set(self.textes.get("refus_telephone", [])):
                return SAUTER
            return None
        if question["type"] == "date":
            if any(refus in texte.lower() for refus in self.textes.get("refus_date", [])):
                return SAUTER
            return lire_date(texte, self.textes.get("mois", []))
        if question["type"] == "oui_non":
            mots = set(re.findall(r"\w+", texte.lower()))
            if mots & set(self.textes["non"]):
                return False
            if mots & set(self.textes["oui"]):
                return True
            return None
        return texte or None

    def _enregistrer(self, question: dict, valeur, texte: str) -> None:
        champ = question["champ"]
        if valeur is SAUTER:
            return
        if question["type"] == "email":
            self.dossier.email = valeur
            return
        if question["type"] == "telephone":
            self.dossier.telephone = valeur
            return
        if question["type"] == "date":
            setattr(self.dossier, champ, valeur)
            if champ == "date_naissance":
                self.dossier.age = age_en_annees(valeur)     # la question de l'âge sera sautée
                self._maj_enfant()
            return

        if question["type"] == "oui_non":
            reponse = "oui" if valeur else "non"
            if champ == "urgence_immediate":
                self.dossier.urgence_immediate = (reponse == question.get("urgence_si"))
            else:
                setattr(self.dossier, champ, valeur)
            if not valeur and question.get("symptome_si_non"):
                self.dossier.symptomes.add(question["symptome_si_non"])   # ex. vertige -> vertige_grave
            if valeur and question.get("symptome_si_oui"):
                self.dossier.symptomes.add(question["symptome_si_oui"])   # ex. enceinte -> grossesse
            return

        if question["type"] == "nombre":
            nombre = valeur[0]
            if champ in ("pas", "pad") and nombre < 30:
                nombre *= 10                    # habitude orale : « 9 de tension » = 90 mmHg
            if champ == "glycemie" and nombre > 35:
                nombre = round(nombre / 18, 1)  # donnée en mg/dl (ex. 60) -> mmol/l
            if champ == "age":
                texte_min = texte.lower()
                for unite, diviseur in UNITES_AGE.items():
                    if unite in texte_min:
                        nombre = round(nombre / diviseur, 3)
                        break
            if question.get("constante"):
                self.dossier.constantes[champ] = nombre
                # « 140/90 » ou « 140 zu 90 » : on remplit aussi la diastolique
                if champ == "pas" and len(valeur) >= 2:
                    pad = valeur[1] * 10 if valeur[1] < 30 else valeur[1]
                    self.dossier.constantes["pad"] = pad
            else:
                setattr(self.dossier, champ, int(nombre) if nombre.is_integer() else nombre)
                if champ == "age":
                    self._maj_enfant()
            return

        setattr(self.dossier, champ, texte.strip())

    def _maj_enfant(self) -> None:
        """Âge connu : il décide si les règles « enfant » s'appliquent (moins de 16 ans)."""
        if self.dossier.age is None:
            return
        if self.dossier.age < AGE_ENFANT:
            self.dossier.symptomes.add("enfant")
        else:
            self.dossier.symptomes.discard("enfant")   # « mon fils » adulte : pas les règles enfant

    # -- Navigation dans le script ----------------------------------------------------
    def _avancer(self) -> None:
        self.index += 1
        while self.index < len(self.questions) and not self._a_poser(self.questions[self.index]):
            self.index += 1

    def _a_poser(self, question: dict) -> bool:
        champ = question["champ"]
        deja = (champ in self.dossier.constantes if question.get("constante")
                else getattr(self.dossier, champ, None) not in (None, ""))
        if deja:
            return False
        condition = question.get("si")
        if not condition:
            return True
        if "symptome" in condition:               # question complémentaire à un symptôme repéré
            return (condition["symptome"] in self.dossier.symptomes
                    and condition.get("sauf_symptome") not in self.dossier.symptomes)
        reponse = (getattr(self.dossier, condition["champ"], None) or "").lower()
        return any(mot in reponse for mot in condition["contient"])

    def _question_courante(self) -> str:
        question = self.questions[self.index]["question"]
        return self.llm.formuler_question(question, self.dossier)

    # -- Éligibilité : résidents suisses assurés, touristes dans certains cantons --------
    def _verifier_eligibilite(self, etape: str) -> bool:
        """Faux = la personne n'a pas accès au service (seulement les numéros d'urgence)."""
        d = self.dossier
        if etape == "pays":
            if d.en_suisse is False:
                d.eligibilite = "etranger"
                return False
            return True
        if etape == "assurance":
            if d.assure_suisse:
                d.eligibilite = "resident"
            elif d.canton and d.canton.upper() in self.cantons_touristes:
                d.eligibilite = "touriste"            # l'adresse de séjour remplace la carte
            else:
                d.eligibilite = "non_eligible"
                return False
        return True

    def _terminer_non_eligible(self) -> Tour:
        """Pas de questionnaire, pas de rappel : seulement les numéros d'urgence."""
        self.terminee = True
        self.phase = "terminee"
        t = self.textes["non_eligible"]
        etranger = self.dossier.eligibilite == "etranger"
        message = t["etranger"] if etranger else t["suisse"]
        options = []
        if etranger:
            options.append({"type": "appel", "importance": "primaire", "titre": t["titre_112"],
                            "description": t["description_112"], "telephone": "112",
                            "adresse": None, "distance_km": None, "itineraire": None, "etapes": []})
        else:
            urgence = self._urgence()
            options.append({"type": "appel", "importance": "primaire",
                            "titre": self.textes["options"]["appel_144_titre"].format(urgence=urgence),
                            "description": t["description_144"], "telephone": urgence,
                            "adresse": None, "distance_km": None, "itineraire": None, "etapes": []})
            numeros = [self.numeros["general"], *self.numeros.get("autres", [])]
            garde = self.numeros.get("garde")
            if garde:
                numeros.insert(1, garde)
            for n in numeros:
                options.append({"type": "appel", "importance": "secondaire", "titre": n["numero"],
                                "description": traduire(n["libelle"], self.langue),
                                "telephone": n["numero"], "adresse": None, "distance_km": None,
                                "itineraire": None, "etapes": []})
        lignes = "\n".join(f"{o['telephone']} – {o['description']}" for o in options)
        self._noter("assistant", f"{message}\n\n{lignes}")
        return Tour(message, True, self.triage.niveau, lignes, options)

    # -- Fin du recueil : créneau de rappel et carte d'assurance ------------------------
    def _fin_du_recueil(self) -> Tour:
        """Orange / jaune : rappel prioritaire, sans créneau. Sinon : bleu, prochain créneau libre."""
        if self.triage.niveau == "non_classe":       # recueil complet, aucun signe d'alerte
            self.triage = ResultatTriage("bleu", [REGLE_AUCUN_SIGNE])
        if self.triage.niveau == "bleu" and self.agenda:
            self.phase = "creneau"
            return self._proposer_creneaux(self.textes["creneau"]["question"])
        return self._terminer()

    def _proposer_creneaux(self, introduction: str, apres=None) -> Tour:
        t = self.textes["creneau"]
        self._propositions = self.agenda.prochains(self.nombre_creneaux, apres)
        if not self._propositions:
            return self._demander_carte(t["aucun"])
        choix = [{"valeur": str(i + 1), "libelle": libelle_creneau(c, self.textes)}
                 for i, c in enumerate(self._propositions)]
        choix.append({"valeur": "autres", "libelle": t["autres"]})
        lignes = "\n".join(f"{c['valeur']}. {c['libelle']}" for c in choix[:-1])
        self._noter("assistant", f"{introduction}\n{lignes}")
        return Tour(f"{introduction}\n{lignes}", False, choix=choix)

    def _tour_creneau(self, texte: str) -> Tour:
        t = self.textes["creneau"]
        reponse = texte.strip().lower()
        if reponse in ("autres", "autre", "andere") or reponse == t["autres"].lower():
            apres = self._propositions[-1] + self.agenda.duree if self._propositions else None
            return self._proposer_creneaux(self.textes["creneau"]["question"], apres)

        choisi = None
        numero = re.fullmatch(r"\D*(\d)\D*", reponse)
        if numero and 1 <= int(numero.group(1)) <= len(self._propositions):
            choisi = self._propositions[int(numero.group(1)) - 1]
        else:
            for c in self._propositions:
                if libelle_creneau(c, self.textes).lower() == reponse:
                    choisi = c
        if choisi is None:
            return self._proposer_creneaux(t["pas_compris"], self._propositions[0] - self.agenda.duree
                                           if self._propositions else None)
        if not self.agenda.reserver(choisi):
            return self._proposer_creneaux(t["plus_disponible"])

        self.dossier.rendez_vous = choisi
        self.dossier.rendez_vous_libelle = libelle_creneau(choisi, self.textes)
        return self._demander_carte(t["confirme"].format(creneau=self.dossier.rendez_vous_libelle))

    def _demander_carte(self, introduction: str) -> Tour:
        if self.dossier.eligibilite == "touriste":
            return self._terminer(introduction)      # l'adresse de séjour remplace la carte suisse
        self.phase = "carte"
        return self._dire(f"{introduction}\n\n{self.textes['carte']['question']}")

    def _tour_carte(self, texte: str) -> Tour:
        t = self.textes["carte"]
        if any(refus in texte.lower() for refus in t["pas_de_carte"]):
            return self._terminer(t["non_saisie"])

        resultat = self.verificateur_carte.verifier(texte)
        if resultat.format_valide and resultat.erreur is None:
            self.dossier.carte_assurance = resultat.numero
            return self._terminer(t["merci"])

        self._essais_carte += 1
        if self._essais_carte >= MAX_ESSAIS_CARTE:
            return self._terminer(t["non_saisie"])     # on ne bloque jamais le patient
        erreur = (t["longueur"].format(n=len(resultat.numero)) if resultat.erreur == "longueur"
                  else t["prefixe"])
        return self._dire(f"{erreur} {t['question']}")

    # -- Alerte en cours d'échange -----------------------------------------------------
    def _alerte_immediate(self) -> str | None:
        """Prévient tout de suite le patient (orange, jaune, 145…), puis le recueil continue."""
        lignes = []
        niveau = self.triage.niveau
        if niveau in PRIORITAIRES and niveau not in self._annonces:
            self._annonces.add(niveau)
            lignes.append(self.textes["alerte_rappel"].format(urgence=self._urgence(),
                                                              delai=self._delai(niveau)))
        libelles = {n["numero"]: traduire(n["libelle"], self.langue)
                    for n in self.numeros.get("autres", [])}
        for numero in self.triage.numeros_supplementaires:
            if numero not in self._annonces:
                self._annonces.add(numero)
                lignes.append(self.textes["alerte_numero"].format(
                    numero=numero, libelle=libelles.get(numero, "")))
        return "\n".join(lignes) or None

    # -- Fin de l'échange -------------------------------------------------------------
    def _terminer(self, introduction: str | None = None) -> Tour:
        self.terminee = True
        self.phase = "terminee"
        niveau = self.triage.niveau
        message = self.textes["messages"][niveau].format(
            urgence=self._urgence(), general=self.numeros["general"]["numero"], delai=self._delai(niveau))
        if niveau == "rouge" and self.dossier.telephone:
            # le patient ne sort pas du service : un médecin le rappelle ensuite pour le suivi
            message = f"{message}\n\n{self.textes['suivi_rouge'].format(telephone=self.dossier.telephone)}"
        if introduction:
            message = f"{introduction}\n\n{message}"
        supplementaires = self.triage.numeros_supplementaires
        proches = self._etablissements(niveau)
        orientation = message_orientation(niveau, self.numeros, self.textes, self.langue,
                                          proches, supplementaires)
        options = options_orientation(
            niveau, self.numeros, self.textes, self.langue, proches, supplementaires,
            localisation_connue=self.dossier.latitude is not None,
            etablissements_en_rouge=self.config_orientation["etablissements_en_rouge"],
            delai=self._delai(niveau),
            rendez_vous=(self.textes["creneau"]["rappel"].format(creneau=self.dossier.rendez_vous_libelle)
                         if self.dossier.rendez_vous_libelle else None))
        self._noter("assistant", f"{message}\n\n{orientation}")
        return Tour(message, True, niveau, orientation, options)

    def _relancer_lieu(self, texte: str) -> bool:
        """Lieu non reconnu -> on redemande (au plus MAX_RELANCES_LIEU fois)."""
        if not self.localisateur or self._localiser(texte):
            return False
        texte_min = texte.lower()
        if any(refus in texte_min for refus in self.textes.get("refus_lieu", [])):
            return False                         # le patient ne sait pas ou ne veut pas
        if self._relances_lieu >= MAX_RELANCES_LIEU:
            return False
        self._relances_lieu += 1
        return True

    def _localiser(self, texte: str) -> bool:
        if not self.localisateur:
            return False
        lieu = self.localisateur.resoudre(texte)
        if lieu is None:
            return False
        self.dossier.canton = lieu.canton
        self.dossier.latitude, self.dossier.longitude = lieu.latitude, lieu.longitude
        if self.numeros_du_canton:
            self.numeros = self.numeros_du_canton(lieu.canton)   # médecin de garde du canton
        return True

    def _etablissements(self, niveau: str) -> list:
        if niveau == "rouge" and not self.config_orientation["etablissements_en_rouge"]:
            return []
        if self.source is None or self.dossier.latitude is None:
            return []
        try:
            return etablissements_proches(self.source, self.dossier.latitude, self.dossier.longitude,
                                          self.config_orientation["rayon_km"],
                                          self.config_orientation["nombre_max"])
        except Exception:
            return []   # une panne de la recherche ne doit jamais bloquer l'échange

    # -- Utilitaires --------------------------------------------------------------------
    def _delai(self, niveau: str) -> int | None:
        return self.moteur.delai_rappel(niveau)

    def _urgence(self) -> str:
        return self.numeros["urgence_medicale"]["numero"]

    def _dire(self, message: str) -> Tour:
        self._noter("assistant", message)
        return Tour(message, False)

    def _noter(self, role: str, texte: str) -> None:
        self.dossier.transcription.append({"role": role, "texte": texte})
