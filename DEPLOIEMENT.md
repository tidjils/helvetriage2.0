# Déployer Helvetriage

Ce guide explique comment Helvetriage est mis en ligne, et ce qu'il faut faire à chaque modification.
En résumé : **on ne déploie jamais à la main**. On pousse sur GitHub, Netlify fait le reste.

- Site en ligne : https://helvetriage2-0.netlify.app
- Espace de l'équipe : https://helvetriage2-0.netlify.app/#/arzt
- Tableau de bord Netlify : https://app.netlify.com/projects/helvetriage2-0

---

## 1. Comment ça marche

```
  ton PC                    GitHub                         Netlify
┌──────────┐  git push  ┌──────────────┐   déclenche   ┌──────────────────────────────┐
│ code     │ ─────────► │ tidjils/     │ ────────────► │ npm run build                │
│ + YAML   │            │ helvetriage  │               │  1. YAML -> JSON             │
└──────────┘            │ 2.0          │               │  2. vérifie les types (tsc)  │
                        └──────────────┘               │  3. construit le site        │
                                                       │     (web/dist)               │
                                                       └──────────────┬───────────────┘
                                                                      │ publie
                                         ┌────────────────────────────┴─────────────┐
                                         │ site React (web/dist)                    │
                                         │ fonction « api » : toutes les /api/*     │
                                         │ données : Netlify Blobs (« helvetriage ») │
                                         └──────────────────────────────────────────┘
```

Tout est réglé dans **`netlify.toml`** (commande de build, dossier publié, dossier des fonctions).
Les réglages de build de l'interface Netlify sont vides exprès : c'est le fichier qui fait foi.

**Deux sortes de déploiements :**

| Ce que tu pousses | Ce que Netlify fait | Qui peut le voir |
|---|---|---|
| Une branche avec une pull request (PR) | Une **prévisualisation** (*deploy preview*), avec sa propre adresse | Toi seul : il faut être connecté à Netlify |
| La branche **`main`** | La **production** : https://helvetriage2-0.netlify.app | Tout le monde |

**Les données ne bougent pas avec le code.** Patients, conversations, notes et comptes sont dans Netlify Blobs. Un nouveau déploiement ou un retour en arrière ne les efface pas.

---

## 2. À faire maintenant (une seule fois)

### a) Fusionner la version TypeScript

Sur GitHub, ouvre la PR de la branche `typescript-netlify` (si elle n'existe pas encore : https://github.com/tidjils/helvetriage2.0/pull/new/typescript-netlify), puis clique sur **Merge pull request**.
Netlify met la production à jour en une à deux minutes (onglet *Deploys*).

### b) Définir les variables d'environnement

Dans Netlify : **Project configuration → Environment variables → Add a variable**.

| Variable | Obligatoire ? | Rôle |
|---|---|---|
| `ADMIN_MOT_DE_PASSE` | Conseillée | Mot de passe du compte `admin`, créé à la **première** connexion. 8 caractères minimum. Coche *Contains secret values*. |
| `LLM_API_KEY` | Facultative | Clé Claude (`sk-ant-…`). Sans elle, l'assistant fonctionne avec les mots-clés seuls. |
| `NODE_VERSION` | Déjà là | Version de Node.js pour le build (22). Ne pas toucher. |

Ou en ligne de commande, depuis le dossier du projet :

```bash
netlify env:set ADMIN_MOT_DE_PASSE "ton-mot-de-passe" --secret
netlify env:set LLM_API_KEY "sk-ant-..." --secret
```

⚠️ **Une variable n'est lue qu'au déploiement suivant.** Après l'avoir ajoutée ou modifiée : *Deploys → Trigger deploy → Deploy site*.

### c) Première connexion

Ouvre https://helvetriage2-0.netlify.app/#/arzt et connecte-toi avec `admin` et le mot de passe choisi.
Crée ensuite les comptes de l'équipe dans l'onglet **Benutzer**.

> Sans `ADMIN_MOT_DE_PASSE`, un mot de passe est tiré au hasard à la première tentative de connexion. Il est écrit **une seule fois** dans *Logs → Functions → api*.

### d) Facultatif : des cas de démonstration

```bash
netlify login        # une fois sur ce PC
netlify link         # une fois : relie le dossier au site helvetriage2-0
npm run demo:remplir # joue data/demo/cas_demo.yaml dans la base EN LIGNE
```

`npm run demo:remplir -- --vider` efface tous les cas et garde les comptes.

---

## 3. Déployer une modification (la routine)

Toujours le même chemin, que tu changes une règle de triage, un texte ou du code :

```bash
# 1. Partir d'un main à jour, sur une nouvelle branche
git checkout main
git pull
git checkout -b ma-modif

# 2. Modifier les fichiers…

# 3. Vérifier en local (ce que Netlify fera, en plus rapide)
npm test
npm run build        # compile les YAML, vérifie les types, construit le site

# 4. Envoyer sur GitHub
git add -A
git commit -m "Ce que j'ai changé"
git push -u origin ma-modif
```

5. **Ouvrir la PR** sur GitHub (GitHub affiche un bouton *Compare & pull request* après le push).
6. **Attendre la prévisualisation.** Netlify commente la PR avec un lien *Deploy Preview* (environ 1 minute). Clique dessus, connecte-toi à Netlify si on te le demande, puis teste.
7. **Fusionner la PR** (*Merge pull request*). La production se met à jour en 1 à 2 minutes.
8. **Vérifier la production** (section 5).

> Si `npm run build` échoue sur ton PC, il échouera aussi sur Netlify : corrige d'abord.
> Netlify ne lance **pas** les tests : si `npm test` échoue, le site serait quand même publié. C'est à toi de les lancer avant de pousser.

---

## 4. Cas fréquents

**Changer une règle de triage, une question ou un texte**
Les fichiers sont dans `data/` (`regles_triage.yaml`, `symptomes.yaml`, `de/`, `fr/`, `en/`) et `config/`. Tu n'as aucun code à toucher : suis la routine de la section 3. Le build convertit les YAML automatiquement ; une erreur de syntaxe YAML fait échouer `npm run build`.

**Tester en local avant de pousser**

```bash
npm install          # une fois, ou après un changement de package.json
npm run dev          # site + API sur http://localhost:8888
```

Les données locales sont **séparées** de la production : tu peux tout essayer sans risque.
Au premier login local, le mot de passe `admin` s'affiche dans le terminal.

**Ajouter ou changer une variable d'environnement**
Section 2 b), puis *Trigger deploy*. Le code la lit avec `process.env.NOM`.

**Ajouter une dépendance npm**
`npm install nom-du-paquet`, puis committe **aussi** `package-lock.json` : Netlify installe exactement les versions de ce fichier.

---

## 5. Vérifier que la production va bien

1. **Le site** : https://helvetriage2-0.netlify.app s'ouvre et le chat pose sa première question.
2. **L'API** : https://helvetriage2-0.netlify.app/api/sante doit renvoyer
   `{"statut":"ok", …, "llm":false}` (`llm` passe à `true` quand `LLM_API_KEY` est définie).
3. **Une conversation de test** : réponds « Nein » à la première question, l'assistant doit renvoyer vers le 144.
4. **Les journaux** en cas de doute : Netlify → *Logs → Functions → api*.

---

## 6. Revenir en arrière

Si la production est cassée après une fusion :

1. Netlify → **Deploys** → clique sur le dernier déploiement qui marchait → **Publish deploy**. C'est immédiat.
2. Corrige le problème tranquillement sur une branche, puis suis la routine (section 3).
3. Une fois la correction fusionnée, Netlify reprend les déploiements automatiques de `main`. Si ce n'est pas le cas : *Deploys → Start auto publishing*.

Les données (Blobs) ne sont **pas** concernées par un retour en arrière.

---

## 7. Dépannage

| Problème | Cause probable | Que faire |
|---|---|---|
| Le déploiement est en **Failed** | Erreur de type ou YAML invalide | Ouvre le déploiement dans Netlify, lis la fin du journal, puis reproduis avec `npm run build` sur ton PC |
| `/api/...` renvoie une page HTML | La fonction n'a pas été publiée | Vérifie dans le journal de build que la section *Functions bundling* liste `api` ; vérifie `netlify.toml` |
| Connexion `admin` impossible | Variable absente, de moins de 8 caractères, ou compte déjà créé avec un autre mot de passe | `npx tsx scripts/reinitialiser-admin.ts` (après `netlify login` + `netlify link`) : un nouveau mot de passe s'affiche |
| `"llm": false` alors que la clé est définie | Pas de redéploiement depuis l'ajout de la clé | *Trigger deploy* |
| La prévisualisation demande une connexion | Normal : les prévisualisations sont privées | Connecte-toi avec ton compte Netlify |
| « erreur interne » dans le chat | Erreur dans la fonction | *Logs → Functions → api* : le message d'erreur y est |

---

## 8. Aide-mémoire

| Commande | Quand |
|---|---|
| `npm install` | Après un `git pull` qui change `package.json` |
| `npm run dev` | Tester en local (http://localhost:8888) |
| `npm test` | Avant chaque push |
| `npm run typecheck` | Vérifier les types sans construire le site |
| `npm run build` | Avant chaque push : exactement ce que fait Netlify |
| `netlify status` | Voir à quel site le dossier est relié |
| `netlify env:list` | Voir les variables définies sur Netlify |
| `netlify deploy --build` | Prévisualisation manuelle, sans passer par GitHub |
| `netlify deploy --build --prod` | **Secours seulement** : publie ton PC en production sans GitHub. La prochaine fusion sur `main` l'écrasera. |
