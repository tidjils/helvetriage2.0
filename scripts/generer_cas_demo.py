"""Génère des cas FICTIFS variés et les écrit dans un fichier YAML.

Depuis le dossier du projet :
    python scripts/generer_cas_demo.py              # 40 cas -> data/demo/cas_demo.yaml
    python scripts/generer_cas_demo.py 100          # 100 cas
    python scripts/generer_cas_demo.py 100 --graine 7   # même graine = mêmes cas (reproductible)

Ensuite : python scripts/remplir_demo.py   (joue les cas du fichier dans l'assistant)

Le fichier YAML peut aussi être modifié à la main : ajouter un cas, changer un motif…
Les noms sont tirés au hasard : aucune vraie personne.
"""

import argparse
import random
from datetime import datetime, timedelta
from pathlib import Path

import yaml

FICHIER = Path(__file__).parents[1] / "data" / "demo" / "cas_demo.yaml"

NOMS = ["Muster", "Meier", "Keller", "Brunner", "Baumann", "Frei", "Huber", "Gerber", "Moser", "Widmer",
        "Favre", "Rochat", "Girard", "Perret", "Bonvin", "Rey", "Fournier", "Smith", "Taylor", "Rossi",
        "Bianchi", "Schmid", "Graf", "Lehmann", "Steiner", "Zimmermann", "Bühler", "Roth", "Studer", "Pittet"]
PRENOMS_F = ["Anna", "Lea", "Laura", "Sarah", "Nina", "Julie", "Camille", "Emma", "Chloé", "Mia",
             "Sofia", "Elena", "Claire", "Sophie", "Lina"]
PRENOMS_M = ["Lukas", "Noah", "David", "Marco", "Thomas", "Luca", "Julien", "Nicolas", "Hugo", "Leon",
             "Daniel", "Simon", "Pierre", "James", "Elias"]

ADRESSES = {   # (adresse, canton) – rues inventées, localités réelles
    "BE": ["Bundesgasse 12, 3011 Bern", "Marktgasse 4, 3800 Interlaken", "Bahnhofstrasse 8, Biel"],
    "ZH": ["Seestrasse 21, 8002 Zürich", "Stadthausstrasse 3, Winterthur"],
    "VD": ["Rue du Lac 4, 1003 Lausanne", "Grand-Rue 18, Montreux"],
    "GE": ["Rue de Berne 5, 1201 Genève"],
    "BS": ["Freie Strasse 7, Basel"],
    "LU": ["Pilatusstrasse 9, Luzern"],
    "VS": ["Avenue de la Gare 10, 1950 Sion", "Bahnhofstrasse 2, Zermatt", "Rue du Bourg 6, Martigny",
           "Kantonsstrasse 15, Brig", "Route de Crans 3, Crans-Montana"],
}

# Mots de réponse selon la langue
MOTS = {
    "de": {"oui": "ja", "non": "nein", "aucun": "keine", "femme": "Frau", "homme": "Mann",
           "fille": "Mädchen", "garcon": "Junge",
           "debut": ["seit gestern", "seit 3 Tagen", "seit heute Morgen", "seit einer Woche"],
           "evolution": ["gleich", "schlimmer", "besser"], "pas_carte": "nicht dabei",
           "appareils_tension": "Ja, ein Blutdruckmessgerät", "appareils_temp": "ein Fieberthermometer"},
    "fr": {"oui": "oui", "non": "non", "aucun": "aucun", "femme": "Femme", "homme": "Homme",
           "fille": "Fille", "garcon": "Garçon",
           "debut": ["depuis hier", "depuis 3 jours", "depuis ce matin", "depuis une semaine"],
           "evolution": ["pareil", "pire", "mieux"], "pas_carte": "je ne l'ai pas sur moi",
           "appareils_tension": "oui, un tensiomètre", "appareils_temp": "un thermomètre"},
    "en": {"oui": "yes", "non": "no", "aucun": "none", "femme": "Woman", "homme": "Man",
           "fille": "Girl", "garcon": "Boy",
           "debut": ["since yesterday", "for 3 days", "since this morning", "for a week"],
           "evolution": ["the same", "worse", "better"], "pas_carte": "not with me",
           "appareils_tension": "yes, a blood pressure monitor", "appareils_temp": "a thermometer"},
}

# Scénarios : motif par langue + réponses particulières. poids = fréquence relative.
SCENARIOS = [
    # --- bleu : pas d'urgence, prochain créneau ---
    dict(nom="mal_de_gorge", poids=6, motif={"de": "Halsweh und Schluckbeschwerden", "fr": "Mal de gorge", "en": "Sore throat"}),
    dict(nom="dos", poids=5, motif={"de": "Rückenschmerzen nach dem Heben", "fr": "Mal de dos", "en": "Back pain"}, intensite=5),
    dict(nom="toux", poids=4, motif={"de": "Husten und Schnupfen", "fr": "Toux et nez qui coule", "en": "Cough and runny nose"}),
    dict(nom="oreille", poids=3, motif={"de": "Ohrenschmerzen links", "fr": "Mal à l'oreille", "en": "Earache"}),
    dict(nom="eruption", poids=3, motif={"de": "Hautausschlag am Arm", "fr": "Plaques rouges sur le bras", "en": "Rash on my arm"}),
    dict(nom="genou_ski", poids=3, motif={"de": "Knie beim Skifahren verdreht", "fr": "Entorse du genou au ski",
                         "en": "Twisted my knee skiing"}, intensite=6),
    dict(nom="mal_de_tete_leger", poids=2, motif={"de": "Leichte Kopfschmerzen", "fr": "Léger mal de tête", "en": "Mild headache"}),
    dict(nom="fievre", poids=2, motif={"de": "Fieber seit gestern", "fr": "Fièvre depuis hier", "en": "Fever since yesterday"},
         appareils="temp", temperature="38.6"),
    dict(nom="urinaire", poids=2, motif={"de": "Brennen beim Wasserlösen", "fr": "Brûlures en urinant",
                         "en": "Burning when urinating"}, sexe="femme"),
    # --- jaune : rappel dans les 30 minutes ---
    dict(nom="vertige_marche", poids=2, motif={"de": "Mir ist seit gestern schwindlig", "fr": "J'ai des vertiges depuis hier",
                         "en": "I have been dizzy since yesterday"}),
    # --- orange : rappel dans les 15 minutes ---
    dict(nom="bebe_fievre", poids=1, motif={"de": "Unser Baby hat Fieber", "fr": "Notre bébé a de la fièvre",
                         "en": "Our baby has a fever"}, bebe=True, appareils="temp", temperature="38.4"),
    dict(nom="enfant_somnolent", poids=2, motif={"de": "Mein Sohn ist sehr schläfrig und trinkt nichts",
                         "fr": "Mon fils est très somnolent et ne boit plus",
                         "en": "My son is very drowsy and not drinking"}, enfant=True, sexe="homme"),
    dict(nom="ventre_intense", poids=2, motif={"de": "Starke Bauchschmerzen", "fr": "Très forte douleur au ventre",
                         "en": "Severe stomach pain"}, intensite=9),
    dict(nom="intoxication_enfant", poids=1, motif={"de": "Meine Tochter hat Putzmittel getrunken",
                         "fr": "Ma fille a avalé un produit ménager", "en": "My daughter drank bleach"},
         enfant=True, sexe="femme"),
    dict(nom="nuque_raide", poids=1, motif={"de": "Kopfschmerzen und steifer Nacken", "fr": "Mal de tête et nuque raide",
                         "en": "Headache and stiff neck"}),
    dict(nom="tension_basse_pouls_rapide", poids=1, motif={"de": "Schwindel und schwach", "fr": "Vertiges et faiblesse", "en": "Dizzy and weak"},
         appareils="tension", pas="95", fc="118"),
    # --- rouge : 144 ---
    dict(nom="vertige_sans_marche", poids=1, motif={"de": "Plötzlich starker Schwindel", "fr": "Vertige d'un coup, tout tourne",
                         "en": "Sudden dizziness, the room is spinning"}, deplacement="non"),
    dict(nom="douleur_thoracique", poids=2, motif={"de": "Starke Brustschmerzen, strahlt in den linken Arm",
                         "fr": "Douleur dans la poitrine qui irradie dans le bras",
                         "en": "Chest pain spreading to my left arm"}),
    dict(nom="avc", poids=1, motif={"de": "Mein Vater spricht plötzlich undeutlich, Mundwinkel hängt",
                         "fr": "Mon père parle bizarrement, la bouche de travers",
                         "en": "My father suddenly has slurred speech, face drooping"}),
    dict(nom="douleur_passee", poids=2, motif={"de": "Ich hatte gestern Brustschmerzen", "fr": "J'ai eu mal à la poitrine hier",
                         "en": "I had chest pain yesterday"}, passe=True),                     # orange, pas 144
    dict(nom="anaphylaxie", poids=1, motif={"de": "Nach Wespenstich ist die Zunge geschwollen",
                         "fr": "Après une piqûre, la langue gonflée",
                         "en": "After a wasp sting my tongue is swollen"}),
    dict(nom="ne_respire_pas", poids=1, securite="non"),                                   # ne respire pas normalement
    # --- accès ---
    dict(nom="etranger", poids=2, motif={"de": "Halsweh", "fr": "Mal de gorge", "en": "Sore throat"}, etranger=True),
    dict(nom="touriste_valais", poids=3, motif={"de": "Knöchel verstaucht beim Wandern", "fr": "Cheville tordue en randonnée",
                         "en": "Sprained ankle while hiking"}, touriste="VS"),
    dict(nom="touriste_zurich", poids=2, motif={"de": "Magen-Darm-Grippe", "fr": "Gastro", "en": "Stomach bug"}, touriste="ZH"),
]

STATUTS = ["nouveau", "a_rappeler", "en_cours", "traite"]
NOTES = ["Patient/in zurückgerufen, Zustand stabil.", "Rezept an Apotheke geschickt.",
         "Termin in der Praxis vereinbart.", "Keine Antwort, erneut versuchen.",
         "Rappel effectué, conseils donnés par le médecin.", "Called back, appointment booked."]


def date_naissance(enfant: bool, bebe: bool = False) -> str:
    aujourd_hui = datetime.now().date()
    if bebe:
        jours = random.randint(20, 80)            # moins de 3 mois
    elif enfant:
        jours = random.randint(200, 365 * 10)
    else:
        jours = random.randint(365 * 18, 365 * 88)
    return (aujourd_hui - timedelta(days=jours)).strftime("%d.%m.%Y")


def reponses_du_cas(sc: dict, langue: str) -> dict:
    m = MOTS[langue]
    femme = sc.get("sexe") == "femme" or (sc.get("sexe") is None and random.random() < 0.5)
    enfant = sc.get("enfant", False) or sc.get("bebe", False)
    if sc.get("touriste"):
        canton = sc["touriste"]
    else:
        canton = random.choices(list(ADRESSES), weights=[4, 4, 3, 2, 2, 2, 3])[0]
    nom = random.choice(NOMS)
    prenom = random.choice(PRENOMS_F if femme else PRENOMS_M)
    appareils = {"tension": m["appareils_tension"], "temp": m["appareils_temp"]}.get(sc.get("appareils"), m["aucun"])
    r = {
        "urgence_immediate": m["non"] if sc.get("securite") == "non" else m["oui"],
        "telephone": f"07{random.randint(5, 9)} {random.randint(100, 999)} {random.randint(10, 99)} {random.randint(10, 99)}",
        "motif_texte": sc.get("motif", {}).get(langue, "?"),
        "en_suisse": m["non"] if sc.get("etranger") else m["oui"],
        "localisation_texte": random.choice(ADRESSES[canton]),
        "assure_suisse": m["non"] if sc.get("touriste") else m["oui"],
        "nom": nom, "prenom": prenom,
        "date_naissance": date_naissance(enfant, sc.get("bebe", False)),
        "age": "40",
        "sexe": (m["fille"] if femme else m["garcon"]) if enfant else (m["femme"] if femme else m["homme"]),
        "email": f"{prenom}.{nom}@beispiel.ch".lower() if random.random() < 0.7 else m["aucun"],
        "debut": random.choice(m["debut"]),
        "intensite": str(sc.get("intensite", random.randint(2, 6))),
        "evolution": random.choice(m["evolution"]),
        # question complémentaire en cas de vertige : se déplace sans aide ?
        "deplacement_sans_aide": m["non"] if sc.get("deplacement") == "non" else m["oui"],
        # « est-ce en ce moment ? » (signe d'alerte) : oui par défaut
        "actuel": m["non"] if sc.get("passe") else m["oui"],
        "appareils": appareils,
        "pas": sc.get("pas", "125"), "pad": "80", "fc": sc.get("fc", "78"),
        "temperature": sc.get("temperature", "37.2"), "spo2": "97", "glycemie": "5.5",
        "antecedents": random.choice([m["aucun"], "Asthma", "Diabetes Typ 2", "Bluthochdruck", m["aucun"]]),
        "traitements": random.choice([m["aucun"], "Ibuprofen", "Metformin", m["aucun"]]),
        "allergies": random.choice([m["aucun"], m["aucun"], "Penicillin"]),
        "grossesse": m["non"],
        "remarques": m["non"],
    }
    return r



def generer(nombre: int) -> list[dict]:
    cas = []
    for _ in range(nombre):
        sc = random.choices(SCENARIOS, weights=[s["poids"] for s in SCENARIOS])[0]
        langue = random.choices(["de", "fr", "en"], weights=[6, 3, 1])[0]
        if sc.get("touriste") or sc.get("etranger"):
            langue = random.choice(["de", "fr", "en", "en"])
        un_cas = {
            "scenario": sc["nom"],
            "langue": langue,
            "jours_passes": random.randint(0, 13),          # pour répartir les statistiques
            "reponses": reponses_du_cas(sc, langue),
            # fin du parcours non urgent : 1er créneau, puis la carte (ou « pas sur moi »)
            "carte": ("807560" + "".join(random.choice("0123456789") for _ in range(14))
                      if random.random() < 0.8 else MOTS[langue]["pas_carte"]),
        }
        if random.random() < 0.5:
            un_cas["statut"] = random.choice(STATUTS)
        if random.random() < 0.3:
            un_cas["note"] = random.choice(NOTES)
        cas.append(un_cas)
    return cas


def main() -> None:
    parametres = argparse.ArgumentParser(description="Génère des cas fictifs (YAML).")
    parametres.add_argument("nombre", nargs="?", type=int, default=40, help="nombre de cas (40)")
    parametres.add_argument("--graine", type=int, help="même graine = mêmes cas")
    arguments = parametres.parse_args()
    if arguments.graine is not None:
        random.seed(arguments.graine)
    nombre = arguments.nombre
    cas = generer(nombre)
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    entete = (f"# Cas FICTIFS générés par scripts/generer_cas_demo.py le {datetime.now():%d.%m.%Y %H:%M}\n"
              f"# {len(cas)} cas. Modifiable à la main. Rejouer : python scripts/remplir_demo.py\n\n")
    FICHIER.write_text(entete + yaml.safe_dump({"cas": cas}, allow_unicode=True, sort_keys=False,
                                                width=110), encoding="utf-8")
    print(f"{len(cas)} cas écrits dans {FICHIER.relative_to(FICHIER.parents[2])}")


if __name__ == "__main__":
    main()
