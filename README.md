# Helvetriage

**Assistant de pré-consultation pour la télémédecine en Suisse** – chat aujourd'hui, téléphone demain. Allemand, français, anglais.


Un assistant d'accueil pour la télémédecine en **Suisse**. Il fait le travail d'un téléconseiller pendant que le patient attend le médecin :

1. **il recueille** les informations du patient avec des questions guidées (motif, symptômes, constantes, antécédents…) ;
2. **il évalue le niveau d'urgence** avec des règles fixes, inspirées des échelles publiques de la SFMU ;
3. **il rassure et oriente**, sans jamais poser de diagnostic : 144, médecin de garde du canton et, si l'état du patient le permet, les urgences les plus proches avec leur téléphone ;
4. **il prépare une fiche structurée** pour le médecin.

> ⚠️ **Démonstrateur non validé cliniquement.** L'assistant ne pose pas de diagnostic et ne donne pas de conseil médical. Les règles de triage fournies sont des exemples à faire valider par un médecin.

## Aperçu

*Captures réalisées avec des données entièrement fictives (`scripts/generer-cas-demo.ts`).*

### Côté patient (mobile)

| Conversation (DE) | Urgence détectée (FR) | Créneau de rappel (EN) | Hors service : numéros d'urgence |
|:---:|:---:|:---:|:---:|
| <img src="docs/captures/01_chat.png" width="200"> | <img src="docs/captures/02_urgence_rouge.png" width="200"> | <img src="docs/captures/03_creneaux.png" width="200"> | <img src="docs/captures/04_numeros_urgence.png" width="200"> |

Les signes d'alerte sont repérés dès la 2e question : une douleur thoracique déclenche immédiatement le niveau ROUGE et le 144. Une personne hors du périmètre (touriste hors Valais) ne reçoit que les numéros d'urgence ; depuis l'étranger, seulement le 112.

### Côté équipe (connexion obligatoire)

**Cas et fiche du patient** : niveau d'urgence, règles déclenchées avec leur source, statut, rendez-vous, carte d'assurance, identité, réponses, notes, demandes précédentes, transcription.

![Cas et fiche](docs/captures/06_cas_et_fiche.png)

| Agenda des rappels | Statistiques |
|:---:|:---:|
| ![Agenda](docs/captures/07_agenda.png) | ![Statistiques](docs/captures/08_statistiques.png) |

| Connexion | Gestion des comptes (admin) |
|:---:|:---:|
| ![Connexion](docs/captures/05_connexion.png) | ![Comptes](docs/captures/09_comptes.png) |

## Principes de conception

| Principe | Pourquoi |
|---|---|
| **Le LLM converse, les règles décident** | Le LLM extrait les informations de la conversation ; un moteur de règles fixes et testées décide du niveau d'urgence. Un signal vital n'est jamais laissé à l'appréciation du LLM. |
| **Télémédecine : le médecin décide du 144** | Un médecin rappelle dans les 15 minutes, évalue, donne les premiers conseils et envoie aux urgences si besoin. Le 144 **direct** est réservé aux cas où quelques minutes comptent : inconscience ou respiration anormale, infarctus, AVC, détresse respiratoire, lèvres bleues, anaphylaxie, hémorragie, convulsions, étouffement, accouchement, état de choc, confusion soudaine, brûlure étendue, idées suicidaires. Les autres situations que les sources classent « 999 » sont en 🟠 ⚠️ (choix du service, à valider). |
| **Quatre niveaux, une action claire** | 🔴 rouge : 144 (ambulance) · 🟠 orange : rappel par un médecin dans les 15 min · 🟡 jaune : rappel dans les 30 min · 🔵 bleu : pas d'urgence, rappel au prochain créneau libre. Délais réglables dans `data/regles_triage.yaml`. |
| **Jamais « bleu » sans recueil complet** | Le bleu n'est donné qu'à la fin d'un questionnaire complet sans aucun signe d'alerte. Un échange interrompu reste « non classé » et part en revue humaine. |
| **Pas de faux rouge, sans ambiguïté** | Avant d'envoyer au 144 sur un signe repéré dans le texte (douleur thoracique, gêne respiratoire, malaise…), l'assistant demande « l'avez-vous **encore** en ce moment, même un peu ? » avec des **boutons** (Oui, encore / Non, complètement terminé / Je ne sais pas). Les patients racontent souvent le **début** au passé (« j'ai eu mal hier ») : un mot de temps ne suffit jamais à conclure que c'est fini. Réponse ambiguë → on redemande une fois, puis 144. « Terminé » → 🟠 médecin dans les 15 min, avec la consigne « si ça revient, 144 ». AVC, mal de tête brutal et convulsions restent au 144 même s'ils sont passés. |
| **Personne ne sort du service** | Le numéro de rappel est demandé dès la 2e question. Même en rouge, l'équipe médicale rappelle ensuite pour le suivi. |
| **Une urgence coupe tout** | Le triage est recalculé à chaque message : dès qu'un niveau rouge apparaît, l'assistant oriente vers le 144 (112 depuis l'étranger). |
| **Jamais d'adresse en cas d'urgence vitale** | En rouge, l'assistant donne uniquement le numéro d'urgence : une personne en détresse ne doit pas se rendre aux urgences par ses propres moyens. Les établissements proches ne sont proposés qu'en orange / jaune (accompagné) ou en bleu. |
| **Pas de conseil médical inventé** | Les messages se limitent à l'orientation et aux consignes de sécurité. Un module de fiches-conseils validées par un médecin est prévu, désactivé par défaut. |
| **Un cœur, deux canaux** | Le chat et le téléphone utilisent exactement le même cœur ; le téléphone ajoute seulement la transcription et la synthèse vocale. |
| **Indépendant du LLM** | Claude, GPT ou un modèle local se branchent derrière la même interface. |

## Règles de triage et sources

Les symptômes sont repérés dans les réponses du patient (allemand, français et anglais), avec gestion des négations (« keine Atemnot » ne déclenche rien, mais « pas de fièvre mais mal à la poitrine » déclenche bien la douleur). Chaque règle cite sa source.

Certains symptômes entraînent une **question complémentaire** qui décide du niveau : en cas de vertige, « Pouvez-vous vous déplacer sans aide ? » (non → rouge, oui → jaune).

| Niveau | Situation | Source |
|---|---|---|
| 🔴 144 | Inconscience, respiration absente ou anormale | Schweizerische Herzstiftung |
| 🔴 144 | Douleur / oppression thoracique (infarctus) | Schweizerische Herzstiftung |
| 🔴 144 | Signes d'AVC : paralysie, trouble de la parole ou de la vision, vertige violent, céphalée brutale | Schweizerische Herzstiftung |
| 🔴 144 | Difficulté à respirer | Stadt Zürich |
| 🔴 144 | Lèvres bleues, réaction allergique grave, saignement important | Notfallstation Kinderspital Zürich |
| 🔴 144 | Brûlure étendue | Kanton Basel-Stadt |
| 🔴 144 | Convulsions | Ligue suisse contre l'épilepsie / Epi-Suisse |
| 🔴 144 + 143 | Idées suicidaires | Kanton Basel-Stadt, BAG (reden-kann-retten.ch) |
| 🔴 144 | Tension systolique ≤ 70, ou ≤ 100 avec pouls > 100 | SFMU, échelle FRENCH |
| 🟠 + 145 | Intoxication / surdose | Stadt Zürich |
| 🟠 | Raideur de la nuque, somnolence importante, ne boit plus / vomit sans cesse | Kinderspital Zürich |
| 🟠 | Nourrisson de moins de 3 mois avec fièvre ≥ 38 °C | Kinderspital Zürich, UKBB, NICE NG143 |
| 🟠 ⚠️ | Bébé de 3 à 6 mois avec fièvre ≥ 38 °C | expérience terrain ; NICE : risque intermédiaire dès 39 °C |
| 🟠 ⚠️ | Fièvre ≥ 41 °C ; douleur ≥ 8/10 | à valider |
| 🟡 ⚠️ | Vertige, mais la personne se déplace sans aide (sinon : signe d'AVC, 🔴) | expérience terrain |
| 🔴 | Confusion soudaine, étouffement, accouchement en cours | NHS 111, ambulances NHS |
| 🟠 ⚠️ | Accident grave | NHS 111 (« 999 ») |
| 🟠 ⚠️ | Taches qui ne s'effacent pas à la pression ; fièvre + nuque raide | NHS « Meningitis » (« 999 ») |
| 🟠 ⚠️ | Chute de hauteur ; choc à la tête avec écoulement oreille/nez | NHS « Head injury » (« 999 ») |
| 🟠 ⚠️ | Saturation ≤ 92 % | NHS England, Oximetry @home (« urgences dans l'heure ou 999 ») |
| 🟠 ⚠️ | Selles noires + vertige ; enceinte + saignement + vertige | NHS, Healthdirect (« 999 ») |
| 🟠 | Tension ≥ 180 / ≥ 120 mmHg | American Heart Association |
| 🟠 | Douleur au testicule ; impossible d'uriner ; selles noires | NHS, UCLA Health |
| 🟠 | Enceinte + saignement ou fort mal de tête | NHS « Pregnancy », « Pre-eclampsia » |
| 🟠 | Choc à la tête + vomissements | NHS « Head injury » |
| 🟠 ⚠️ | Glycémie < 4 mmol/l ou hypoglycémie signalée ; électrocution | NHS « Low blood sugar », Healthdirect |
| 🟡 ⚠️ | Choc à la tête sans autre signe | NHS « Head injury » |
| 🟠 ⚠️ | Fracture ouverte (os visible) | NHS, St John Ambulance (« 999 ») |
| 🟠 | Tousse ou crache du sang | NHS « Coughing up blood » |
| 🟠 | Fièvre (ou ≥ 38 °C) sous chimiothérapie / immunosuppresseurs | NICE CG151 |
| 🟠 | Œil : produit chimique, objet, blessure, éclairs ou voile | NHS « Red eye », « Eye injuries » |
| 🟠 | Fracture probable (membre déformé, bras ou jambe cassé) | NHS « Broken arm », « Broken leg » |
| 🟡 | Fièvre ≥ 40 °C | Harvard Health Publishing |
| 🟡 | Plaie profonde ou béante | NHS « If your child has an accident » |
| 🟠 ⚠️ | Fourmillements ou engourdissement d'un seul côté (paralysie, parole : 🔴) | NHS « TIA », expérience terrain |
| 🟠 ⚠️ | Palpitations, pouls irrégulier | NHS « Heart palpitations » (« 999 » si elles ne passent pas) |
| 🟠 ⚠️ | N'arrive plus à avaler, bave, gorge qui se ferme | NHS « Sore throat » (« 999 ») |
| 🟠 ⚠️ | Ni selles ni gaz | NHS « Stomach ache » (« 999 ») |
| 🟠 ⚠️ | Mollet douloureux / jambe gonflée **après une opération** ; urine très peu **avec fièvre** | NHS « DVT », « Sepsis » |
| 🟡 | Mollet douloureux ou jambe gonflée (thrombose ?) ; urine très peu | NHS « DVT », « Sore throat » |
| 🟡 | Fièvre qui dure ou ne baisse pas (les sueurs nocturnes sont signalées au médecin) | NHS « Fever in adults », « Night sweats » |

**Enfants** (moins de 16 ans d'après la date de naissance, ou « mon fils », « notre bébé »… tant que l'âge n'est pas connu) :

| Niveau | Situation | Source |
|---|---|---|
| 🟠 ⚠️ | Enfant fiévreux + somnolent, peau marbrée/grise, respire vite, cri anormal, refuse de boire, tout mou | NHS « Fever in children » (liste 999) |
| 🟠 ⚠️ | Fièvre + gêne à la lumière ou fontanelle bombée | NHS « Meningitis » (« 999 ») |
| 🟠 ⚠️ | Bébé de moins d'un an : choc à la tête ; pile bouton avalée | NHS « Head injury », Tox Info Suisse |
| 🟠 | Enfant qui respire vite, peau marbrée, cri anormal, couches sèches, tout mou ; fontanelle bombée ; température < 36 °C ; 3–6 mois ≥ 39 °C | NHS « Is your baby or toddler seriously ill? » |
| 🟠 | Fièvre après un voyage en zone de paludisme ; enfant fiévreux avec maladie chronique | OFSP « Malaria », UKBB |
| 🟡 | Enfant fiévreux avec frissons violents ou articulation gonflée | NICE NG143 (colonne ambre) |
| 🟠 | Enfant avec le ventre dur ou gonflé | Oxford Children's Hospital « Intussusception » |
| 🟠 ⚠️ | Enfant qui n'urine presque plus | NHS « Sepsis » (« 999 ») |
| 🟡 ⚠️ | Enfant fiévreux après un vaccin (ne baisse **jamais** le niveau : un bébé de moins de 3 mois reste 🟠) | Healthier Together (NHS), Alder Hey |

Correspondance utilisée avec les sources : « appelez le 999 / 144 » → 🔴 ; « urgences / médecin tout de suite » → 🟠 ; « 111 / médecin le jour même » → 🟡. Les adresses complètes des sources sont dans `data/regles_triage.yaml`.

⚠️ « À valider » : proposition qui n'est pas reprise telle quelle d'une source ; elle est signalée au médecin dans le tableau de bord. **Aucune règle n'a encore été validée par un médecin.**

## Solutions proposées au patient

À la fin de l'échange, l'assistant affiche **plusieurs solutions sous forme de cartes**, avec des boutons pour appeler ou obtenir l'itinéraire :

| Niveau | Solutions, dans l'ordre |
|---|---|
| 🔴 Rouge | 144 · « En attendant l'ambulance » (ne pas rester seul, ouvrir la porte…) · numéros utiles (143, 145) |
| 🟠 Orange / 🟡 Jaune | Rappel par un médecin dans les 15 / 30 minutes · numéros utiles (145…) · Notfallstationen les plus proches (distance, téléphone, itinéraire) · médecin de garde du canton · 144 si aggravation |
| 🔵 Bleu / ⚪ | Rappel par un médecin au créneau choisi · médecin traitant · médecin de garde du canton · Notfallstationen proches · 144 si aggravation |

**Rendez-vous de rappel et carte d'assurance (niveau bleu).** À la fin du recueil, l'assistant propose les 3 prochains créneaux libres (boutons à cliquer, « Andere Termine » pour en voir d'autres), puis demande le numéro de la carte d'assurance, qui doit comporter **20 chiffres et commencer par 807560** (espaces acceptés ; message précis si la longueur ou le début est faux ; 10 essais au maximum ; possibilité de répondre « nicht dabei »). Le numéro n'est pas vérifié en ligne. Le rendez-vous et la carte apparaissent dans le tableau de bord du médecin. En orange et en jaune, pas de créneau : le médecin rappelle dans les 15 ou 30 minutes. Horaires et durée des créneaux : `agenda` dans config/settings.yaml.

En rouge, les Notfallstationen ne sont pas proposées par défaut : la consigne est d'appeler le 144, pas de se déplacer. Le réglage `etablissements_en_rouge` (config/settings.yaml) permet de les afficher pour information.

En orange et en jaune, le patient est prévenu **immédiatement** du délai de rappel (ainsi que des numéros utiles comme le 145), puis le recueil continue pour le médecin. En rouge, l'échange s'arrête et seul le 144 est donné.

## Compréhension par LLM (Claude, facultatif)

Les mots-clés ratent les fautes, le suisse-allemand et les tournures indirectes. Sur le jeu d'évaluation (`data/evaluation/phrases.yaml`, 35 phrases fictives), **ils manquent 20 signes d'alerte sur 32**. Le LLM comble ce trou, avec des garde-fous :

- il choisit uniquement dans la liste fermée des signes de `data/symptomes.yaml`, avec leur temps (présent / passé / nié) ;
- il **ajoute** des signes, il n'en retire jamais : les mots-clés restent actifs ;
- « passé » ne fait pas baisser le niveau à lui seul : la question « est-ce en ce moment ? » reste posée, le LLM aide seulement à comprendre la réponse ; dans le doute, 144 ;
- les **règles** décident du niveau, jamais le LLM ;
- en cas de panne (réseau, crédits épuisés), l'assistant continue avec les mots-clés ;
- seul le message en cours est envoyé (jamais le nom, la date de naissance ni l'adresse).

**Activer :** il suffit de définir la variable d'environnement `LLM_API_KEY` (sur Netlify : *Project configuration → Environment variables*, puis redéployer ; `llm.fournisseur: auto` dans `config/settings.yaml`, modèle `claude-haiku-5-5`). `GET /api/sante` indique `"llm": true` quand il est actif ; sans clé, l'assistant fonctionne avec les mots-clés seuls. `factice` désactive le LLM même avec une clé.

```bash
export LLM_API_KEY=sk-ant-...            # PowerShell : $env:LLM_API_KEY="sk-ant-..."
npx tsx scripts/evaluer-llm.ts           # compare mots-clés seuls / mots-clés + Claude
```

⚠️ Données fictives uniquement : avec de vrais patients, un contrat de traitement des données (LPD) est nécessaire avant tout envoi à une API externe.

## Architecture

```
React (web/)                         Téléphone (à venir)
 ├─ chat patient          (#/)              │
 └─ tableau de bord médecin (#/arzt)        │
          │  HTTP /api                       │
          ▼                                  ▼
API TypeScript (Netlify Function, netlify/functions/api.mts) ──► Service des conversations
                                            │
           Cœur : recueil guidé + moteur de triage + orientation + fiche
                                            │
                     (LLM en option : compréhension et reformulation)
                                            │
                          Netlify Blobs (patients, conversations, notes, comptes)
```

Tout le projet est en **TypeScript** : le site (React, `web/`) et l'API (`server/`, servie par une fonction Netlify). Une fonction Netlify ne garde rien en mémoire entre deux requêtes : après chaque message, l'**état complet de la conversation** est enregistré, puis rechargé au message suivant.

Ordre des questions : sécurité → **motif** (les signes d'alerte sont repérés dès la 2e question) → en Suisse ? → **adresse** → assuré en Suisse ? → nom, prénom, date de naissance → sexe, e-mail → détails des symptômes, constantes, antécédents.

### Qui a accès au service ?

| Situation | Ce que la personne reçoit |
|---|---|
| Urgence détectée (n'importe qui) | Consignes ROUGE : 144 / 112, tout de suite |
| Assurée en Suisse | Parcours complet, créneau de rappel, carte d'assurance |
| Touriste dans un canton accepté (`eligibilite.cantons_touristes`, Valais par défaut) | Parcours complet, créneau ; l'adresse de séjour remplace la carte |
| Autre personne en Suisse | Seulement les numéros d'urgence (144, 112, garde du canton, 145, 1414, 143, 147) |
| À l'étranger | Seulement le 112 (le 144 ne fonctionne pas depuis l'étranger) |

## Espace de l'équipe (connexion obligatoire)

Les pages de l'équipe sont protégées par un mot de passe : **Fälle** (cas), **Agenda** (rappels des 7 prochains jours), **Statistik**, et **Benutzer** (comptes, administrateur seulement).

- **Premier démarrage** : à la première connexion, l'API crée le compte `admin` avec le mot de passe de la variable d'environnement `ADMIN_MOT_DE_PASSE` (à définir sur Netlify, 8 caractères minimum). Sans cette variable, un mot de passe est tiré au hasard et écrit **une seule fois** dans le journal de la fonction (*Logs → Functions → api*). Mot de passe perdu : `npx tsx scripts/reinitialiser-admin.ts`.
- **Rôles** : `operateur` (accueil), `medecin`, `admin` (gère aussi les comptes).
- **Mots de passe** : jamais stockés en clair (hachage PBKDF2 salé) ; connexion valable 12 h ; blocage de 5 minutes après 5 erreurs.
- **Dossier patient** : un même patient (nom + prénom + date de naissance) est retrouvé d'un appel à l'autre ; l'équipe voit ses demandes précédentes, ajoute des **notes** et change le **statut** (nouveau, à rappeler, en cours, traité).
- **Export** : bouton « Drucken / PDF » sur chaque fiche, et « Export (CSV) » de la liste (s'ouvre dans Excel ; utile pour importer dans un autre logiciel).

## Base de données

Tout est enregistré dans **Netlify Blobs** (magasin `helvetriage`, cohérence forte) après **chaque message** : rien n'est perdu entre deux requêtes. Une valeur JSON par enregistrement : `conversations/…`, `patients/…`, `notes/…`, `utilisateurs/…`, `jetons/…`, `agenda/…` (créneaux réservés). Compteurs et réservations utilisent des écritures conditionnelles : deux requêtes simultanées ne s'écrasent pas. Le code d'accès est isolé dans `server/magasin.ts` (une version en mémoire sert aux tests).

⚠️ Données de santé : ce démonstrateur est fait pour des **données fictives**. Pour de vrais patients : base hébergée en Suisse, chiffrée et sauvegardée, avec journal des accès (LPD) — il suffit d'écrire une autre implémentation de `Magasin`.

Le recueil fonctionne **sans LLM** (mode guidé : une question, une réponse interprétée). Le LLM viendra améliorer la compréhension des réponses libres, sans jamais décider du niveau d'urgence.


### Données de démonstration (fictives)

Deux étapes : un script **génère** des cas variés dans un fichier YAML, puis les **joue** dans le vrai assistant (questions, triage, agenda), comme des patients dans le chat. Les cas sont écrits dans la base du site Netlify relié (`netlify login` puis `netlify link`).

```bash
npm run demo:generer -- 50 --graine 42   # -> data/demo/cas_demo.yaml (modifiable à la main)
npm run demo:remplir                     # joue le fichier dans la base Netlify
npm run demo:remplir -- --vider          # efface tous les cas (garde les comptes)
```

Scénarios : cas simples (bleu), jaune (vertige), orange (bébé fiévreux, enfant somnolent, intoxication, douleur 9/10…), rouge (douleur thoracique, AVC, vertige sans pouvoir marcher, anaphylaxie…), touristes en Valais (acceptés), touristes ailleurs (numéros seulement), personnes à l'étranger (112), en DE / FR / EN.
## Structure du projet

```
helvetriage2.0/
├── package.json                 # un seul projet Node (site + API + scripts)
├── netlify.toml                 # build, dossier publié, fonctions
├── config/
│   ├── settings.yaml            # langue (de), LLM, orientation, agenda
│   └── numeros_urgence.yaml     # 144, 112 et médecins de garde par canton
├── data/
│   ├── de/ fr/ en/              # script_recueil.yaml (questions) et textes.yaml, par langue
│   ├── symptomes.yaml           # lexique des signes d'alerte (de + fr + en)
│   ├── regles_triage.yaml       # symptômes × valeurs → niveau, avec sources
│   ├── localites_principales.yaml   # grandes villes (repli)
│   └── annuaire_etablissements.csv  # généré par scripts/, puis vérifié
├── netlify/functions/api.mts    # la fonction Netlify : toute l'API /api/*
├── server/                      # l'API en TypeScript
│   ├── routes.ts                # routes patient publiques, routes équipe protégées
│   ├── service.ts               # logique : conversations, fiches, agenda, statistiques, export
│   ├── stockage.ts              # patients, conversations, notes, réservations
│   ├── magasin.ts               # accès aux données (Netlify Blobs ou mémoire)
│   ├── auth.ts                  # comptes, mots de passe, rôles, jetons
│   ├── donnees.ts               # les YAML, compilés en JSON au build (npm run donnees)
│   ├── core/
│   │   ├── conversation.ts      # recueil guidé, interprétation des réponses
│   │   ├── symptomes.ts         # détection des symptômes (mots-clés, négations)
│   │   ├── triage.ts            # moteur de règles
│   │   ├── orientation.ts       # numéros + urgences les plus proches
│   │   ├── agenda.ts            # créneaux de rappel (fuseau Europe/Zurich)
│   │   ├── fiche-medecin.ts     # fiche pour le médecin
│   │   └── dossier.ts, dates.ts, localisation.ts, assurance.ts
│   └── llm/                     # interface LLM + connecteur Claude
├── scripts/                     # données de démo, annuaire, localités, évaluation LLM, admin
├── web/                         # interface React + TypeScript (Vite)
│   └── src/                     # App, api.ts, i18n, composants (chat, tableau de bord…)
└── tests/                       # Vitest : service, API, connexion
```

## Lancer le projet

**En ligne** : chaque push sur `main` est déployé automatiquement par Netlify (build : `npm run build`, dossier publié : `web/dist`, API : `netlify/functions/`). Variables d'environnement à définir sur Netlify : `ADMIN_MOT_DE_PASSE` (conseillé) et `LLM_API_KEY` (facultatif).

**En local (Node.js 22+)** :

```bash
npm install
npm run dev        # netlify dev : site + API ensemble, sur http://localhost:8888
```

Puis ouvrir http://localhost:8888 (chat patient) et http://localhost:8888/#/arzt (espace de l'équipe : `admin`).

**Données de localisation (une fois, avec internet)** — pour afficher les Notfallstationen les plus proches :

```bash
npx tsx scripts/construire-localites.ts   # codes postaux -> localité, canton, position (swisstopo)
npx tsx scripts/construire-annuaire.ts    # hôpitaux et cliniques de Suisse (OpenStreetMap)
```

Sans ces fichiers, l'assistant reconnaît seulement les grandes villes et ne peut pas lister les hôpitaux. L'annuaire généré est à **vérifier** avant toute utilisation réelle.

**Tests et vérification des types**

```bash
npm test
npm run typecheck
```

## Feuille de route

**Fait**
- [x] Moteur de triage par règles, testé
- [x] Lexique des signes d'alerte (allemand, français, anglais) et règles fondées sur des sources suisses publiques
- [x] Recueil guidé en allemand, français et anglais (fonctionne sans LLM)
- [x] Boutons DE / FR / EN : changer de langue relance une conversation ; la vue médecin
      s'affiche dans la langue choisie par le médecin (réponses du patient telles quelles,
      badge de la langue du patient sur chaque cas)
- [x] Orientation : 144 / 112, numéros complémentaires (143, 145), médecins de garde (VD, NE, VS, ZH)
- [x] API et interface React, tout en TypeScript, déployés sur Netlify : chat patient + tableau de bord médecin
- [x] Script de construction de l'annuaire des hôpitaux et cliniques suisses
- [x] Solutions multiples sous forme de cartes (appel, itinéraire), localisation par code postal ou ville (avec relance)
- [x] Choix d'un créneau de rappel et saisie vérifiée de la carte d'assurance
- [x] Identité : nom, prénom, date de naissance (âge calculé automatiquement), e-mail vérifié
- [x] Base de données (Netlify Blobs), dossier patient avec historique, notes et statuts
- [x] Connexion de l'équipe avec rôles, agenda d'équipe, statistiques, export PDF / CSV
- [x] Accès réservé (résidents assurés, touristes en Valais) ; 112 depuis l'étranger ; adresse pour tous
- [ ] Production : PostgreSQL hébergé en Suisse, chiffré, sauvegardes, journal des accès (LPD)
- [ ] Lien avec le logiciel de l'entreprise (API ou import), à voir avec le fournisseur

**À faire**
- [ ] Compléter les questions et les règles avec l'expérience terrain
- [ ] **Faire valider toutes les règles par un médecin**
- [ ] Brancher le LLM : compréhension des réponses libres, reformulation, confirmation des chiffres
- [ ] Médecins de garde des autres cantons (BE, GE, BS, LU…)
- [ ] Générer et vérifier l'annuaire (croisement avec la liste de l'OFSP)
- [ ] Évaluation sur un grand jeu de scénarios fictifs : aucune urgence manquée
- [ ] Canal téléphone (voix)
- [ ] Italien

## Références

- Codes postaux : swisstopo, Amtliches Ortschaftenverzeichnis.
- Numéros d'urgence : ch.ch ; médecins de garde : sites cantonaux (ex. vd.ch/centrale-sante).
- Établissements : OpenStreetMap (API Overpass, licence ODbL : attribution obligatoire), à croiser avec les « Chiffres-clés des hôpitaux suisses » de l'OFSP (opendata.swiss).

- SFMU, *FRENCH : French Emergency Nurses Classification in-Hospital triage*, v1.1 (2018).
- SFMU, *Échelle de tri ARM* (assistants de régulation médicale, appels SAMU).
