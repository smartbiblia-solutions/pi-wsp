# pi-wsp

**pi-wsp est une extension en français pour [Pi](https://github.com/earendil-works/pi) qui implémente [wsp-harness](https://github.com/jpacifico/wsp-harness) pour concevoir, lancer et suivre des expériences de Weight-Space Programming (WSP) dans l'environnement PI.**

Le WSP consiste à modifier directement les poids d’un modèle de langage, sans entraînement par gradient, puis à mesurer les effets sur son comportement.

Depuis Pi, vous pouvez reproduire une expérience en français ou en mathématiques, ou décrire votre propre tâche avec `/wsp-design`. Pi propose alors un protocole et, après confirmation, génère les exemples de pratique et de test. Vous pouvez les relire avant de lancer les calculs.

## Comment fonctionne pi-wsp ?

- **Pi** vous permet de définir l’expérience, de choisir le modèle cible et de suivre les résultats.
- **Codex CLI** joue le rôle de chercheur. Il formule des hypothèses et programme des modifications des poids de Qwen ou de DeepSeek.
- **[WSP-Harness](https://github.com/jpacifico/wsp-harness)** exécute les essais sur le GPU, contrôle le budget de calcul en passes et compare le modèle modifié au modèle original.

Les trois composants s’installent sur une machine Linux équipée d’un GPU NVIDIA. 

La commande `/wsp` affiche les commandes disponibles dans Pi.

## Installation sur l’instance

Prévoir Git, Node.js 24 avec npm, Python 3.11+ avec venv et pip, bubblewrap, **Codex CLI installé et connecté**,
un pilote NVIDIA et un GPU avec BF16 natif. Vérifier la mémoire exigée par le profil.

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
source ~/.bashrc
nvm install 24
nvm use 24
sudo apt update -qq && sudo apt install -y -qq bubblewrap
```

Codex CLI est un prérequis : pi-wsp ne l’installe pas. Le harness est validé avec la version 0.173.0.
Si Codex est déjà installé, `codex --version` indique sa version : une autre version reste utilisable,
mais `/wsp-setup` le signale, et un plantage de Codex en cours de session peut venir de là.

```bash
npm install -g @openai/codex@0.173.0    # préfixer de sudo si npm l’exige
codex login --device-auth               # une fois par machine, sous l’utilisateur qui lance Pi
codex login status
```

Installer Pi et l’extension depuis le terminal de l’instance. Si Pi est déjà installé, passer à la commande `pi --version`.

```bash
npm install -g @earendil-works/pi-coding-agent@1.10.0
npm config set allow-scripts=protobufjs --location=user
pi --version
pi install git:github.com/smartbiblia-solutions/pi-wsp
pi
```

## LLM

- **Concevoir un protocole avec `/wsp-design`** demande un modèle connecté dans Pi. Pour utiliser OpenAI Codex, tapez `/login` dans Pi et choisissez ce fournisseur. Si un modèle est déjà connecté, vous pouvez le garder.
- **Exécuter le chercheur WSP** avec les profils fournis demande une session Codex CLI sur la machine GPU (le harness lance lui-même la commande `codex`). Voir ci-dessous pour la connexion à OpenAI Codex.

## Initialisation 

1. Dans Pi, lancer `/wsp-setup` et confirmer. Si un prérequis manque, la commande indique lequel et s’arrête. Elle récupère ensuite le commit
   `be98196fec246322dedb87738a337e7d5162dcd9` du harness et exécute son
   [installateur](https://github.com/jpacifico/wsp-harness/blob/be98196fec246322dedb87738a337e7d5162dcd9/install.sh)
   dans un environnement Python isolé (`venv`). L’installateur utilise `pip` pour installer les bibliothèques Python, dont PyTorch et vLLM.
   **`/wsp-setup` vérifie d’abord Codex** : si la commande `codex` est absente, il s’arrête avant
   l’installateur et indique les commandes du prérequis. Sinon il affiche la version et le chemin de
   Codex, un avertissement si ce n’est pas 0.173.0, et l’état de la connexion. Codex étant présent,
   l’installateur du harness ne fait que des installations `pip` dans le `venv`, sans droits root.
   Pour suivre la progression, voir [Suivre l’installation](#suivre-linstallation).
2. Si `/wsp-setup` signale que Codex n’est pas connecté : dans le terminal Linux de la même instance
   et sous le même utilisateur, exécuter `codex login --device-auth` et suivre les indications du navigateur.
3. Dans Pi, lancer `/wsp-doctor` pour vérifier la compatibilité du GPU aux poids en BF16 (T4 insuffisant par exemple)

## Mémo des commandes

Toutes les commandes, dans l’ordre d’utilisation. Le parcours habituel :
`/wsp-setup` → `/wsp-doctor` → `/wsp-model` → `/wsp-design` → `/wsp-prepare` → attendre smoke ok → `/wsp-baseline` → `/wsp-check` → `/wsp-run` → `/wsp-backup`.

| # | Commande | Rôle | Coût |
|---|---|---|---|
| 1 | `/wsp` | Lister toutes les commandes dans cet ordre | Gratuit |
| 2 | `/wsp-setup` | Une seule fois par instance : vérifier Codex (prérequis : installé et connecté ; version, chemin, connexion), puis installer le harness et ses bibliothèques Python (plusieurs minutes) | Gratuit |
| 3 | `/wsp-doctor` | Vérifier GPU, BF16, connexion Codex et sandbox Linux | Gratuit |
| 4 | `/wsp-model list`, `/wsp-model set qwen` | Choisir le modèle cible **avant de créer la tâche** : DeepSeek 1.5B par défaut, Qwen 0.8B avec `set qwen`. Vaut pour les tâches créées ensuite. Pour une seule tâche : `--model qwen` juste après le nom. La cible d’une tâche existante ne change plus | Gratuit |
| 5 | `/wsp-design NOM objectif` | Créer une tâche : le modèle connecté dans Pi propose un plan puis génère les exemples. La tâche est validée et devient active. Relire ensuite `protocole.md`, `config.toml` et les deux JSON dans `~/.pi-wsp/tasks/NOM` | Quota du modèle Pi |
| 6 | `/wsp-new NOM` | *Au lieu de 5* : créer une tâche avec deux exemples, dont on écrit les JSON soi-même | Gratuit |
| 7 | `/wsp-init NOM` | *Facultatif* : revenir à une tâche existante, ou choisir les exemples du harness `fr` ou `math` | Gratuit |
| 8 | `/wsp-validate` | *Facultatif* : revérifier les fichiers après une modification manuelle (`/wsp-prepare` refait ce contrôle) | Gratuit |
| 9 | `/wsp-prepare` | En arrière-plan : télécharger le modèle, installer, lancer smoke et le diagnostic de départ. Les fichiers de la tâche sont ensuite figés | GPU |
| 10 | `/wsp-status` | Étapes du profil actif et leur état. Attendre smoke ok avant la suite | Gratuit |
| 11 | `/wsp-log` | 35 dernières lignes du journal, et la commande de suivi en direct | Gratuit |
| 12 | `/wsp-baseline` | Score du modèle original sur la pratique. S’il réussit déjà presque tout, inutile de poursuivre | Gratuit |
| 13 | `/wsp-probe` | *Profil fr uniquement* : mesure préliminaire du comportement en français | GPU |
| 14 | `/wsp-check` | Tester une vraie session Codex dans le sandbox. Refusé avant smoke ok. À refaire après toute modification de la configuration | Quota Codex |
| 15 | `/wsp-run` | En arrière-plan : modification des poids par Codex, puis comparaison du modèle original et du modèle modifié sur `test.json`. Refusé sans `/wsp-check` réussi avec la même configuration. Reprend là où il s’est arrêté | GPU et quota Codex |
| 16 | `/wsp-archive` | *Après un `edit` en échec ou pour recommencer* : ranger la session edit précédente dans `wsp_harness/archive/` (notes, scripts, rapports), revenir aux poids d’origine et remettre le budget à zéro. Puis `/wsp-run` reprend à l’étape edit. Les évaluations du modèle original sont conservées | Gratuit |
| 17 | `/wsp-backup` | Sauvegarder les résultats (dossier local `~/.pi-wsp/backups` : le copier sur un stockage durable) | Gratuit |
| 18 | `/wsp-restore` | Restaurer une sauvegarde dans les fichiers de travail. Refaire ensuite `/wsp-check` | Gratuit |

Après `/wsp-prepare`, toute modification de la tâche impose un nouveau nom. Seules les commandes
payantes demandent confirmation. Une seule expérience à la fois par GPU.

Pendant les commandes longues, Pi affiche au-dessus de la zone de saisie la phase en cours et
le temps écoulé : installation (`/wsp-setup`), plan puis lot d’exemples (`/wsp-design`, par exemple
« exemples de test 21 à 30 sur 40 »), étape du harness (`/wsp-prepare`, `/wsp-probe`, `/wsp-run` :
download, setup, smoke…). À la fin d’une étape en arrière-plan, Pi affiche l’état des étapes, en
erreur avec la fin de la sortie du harness si une étape a échoué.

Si `edit` échoue (par exemple « Codex stopped with code 1 »), relancer `/wsp-run` ne suffit pas :
le harness refuse une nouvelle session tant que la précédente est en place. Corriger la cause
(version ou connexion de Codex), puis `/wsp-archive` et `/wsp-run`.

Pour suivre le journal en direct dans un terminal de l’instance :

```bash
~/.pi-wsp/pipeline log --follow
```

`~/.pi-wsp/pipeline` lance `pipeline.py` avec la configuration du profil actif (`~/.pi-wsp/pipeline status`
fonctionne aussi). Ne pas lancer `python pipeline.py` directement depuis `~/.pi-wsp/harness` :
sans `--config`, le harness lit sa configuration Colab (`config.toml`, chemins `/content`) et échoue.

## Première expérience : rejouer les use cases de WSP-Harness

1. Dans Pi, lancer `/wsp-init fr` (DeepSeek 1.5B) ou
   `/wsp-init math` (Qwen 0.8B). Relire le TOML indiqué, notamment le modèle Codex
   disponible sur son compte, les budgets et les chemins. Les références optionnelles
   de Qwen à d’autres expériences exigent leurs fichiers si on exécute eval-refs séparément.
2. Lancer `/wsp-prepare`, puis consulter `/wsp-status` et `/wsp-log` jusqu’à la fin de smoke.
   Avec fr, `/wsp-probe` permet une mesure préliminaire. Attendre sa fin.
3. Exécuter `/wsp-check` pour tester une vraie session Codex. La commande est refusée
   tant que `/wsp-status` n’indique pas smoke réussi. En cas d’échec
   des espaces de noms Linux, vérifier le type d’instance. Préserver workspace-write.
4. Lancer `/wsp-run` puis suivre avec `/wsp-status` et `/wsp-log`.
   Le pipeline tourne en arrière-plan et saute les étapes déjà réussies lors d'une reprise.
   Un démarrage réussi ne garantit pas la réussite des étapes. Une seule expérience par GPU.
   Le contrôle local de configuration complète le sandbox du harness. Il ne limite pas
   les permissions générales de Pi sur la machine.

## Suivre l’installation

Pendant `/wsp-setup`, Pi affiche au-dessus de la zone de saisie l’étape en cours et le temps écoulé depuis le lancement. Les téléchargements de PyTorch et de vLLM peuvent rester silencieux pendant plusieurs minutes. Le compteur indique la durée, sans mesurer la progression des transferts.

Si l’étape affichée ne change pas, ouvrir un autre terminal sur la même instance et vérifier les processus en cours avant de relancer la commande.

```bash
pgrep -af 'wsp[.]py setup|bash install[.]sh|pip.*install|git fetch'
```

Si une installation est en cours, attendre sa fin. En cas d’échec, Pi affiche les dernières lignes de sortie. Si `bwrap` est introuvable, reprendre la commande d’installation de `bubblewrap` indiquée plus haut pour Debian ou Ubuntu. La présence de `bwrap` ne garantit pas que l’instance autorise les espaces de noms Linux nécessaires au sandbox de Codex. L’étape `/wsp-check` vérifie son fonctionnement réel.

## Choisir le modèle cible

Dans Pi, afficher les profils disponibles, puis choisir Qwen pour les prochaines tâches.

```text
/wsp-model list
/wsp-model set qwen
/wsp-design dc Extraire le titre et la date en JSON Dublin Core.
```

Pour une seule expérience, placer --model juste après le nom.

```text
/wsp-design dc-bis --model deepseek Extraire le titre et la date en JSON Dublin Core.
/wsp-new notices --model Qwen/Qwen3.5-0.8B
```

| Alias | Identifiant accepté |
|---|---|
| deepseek | deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B |
| qwen | Qwen/Qwen3.5-0.8B |

DeepSeek reste le choix initial. Le réglage est conservé dans PI_WSP_HOME/default-model.
Une mention en langage naturel ne change pas la cible. Vérifier la cible dans le plan
avant confirmation. Le choix reste fixé pendant la génération. Il ne modifie ni le modèle
connecté à Pi, ni le chercheur Codex, ni les expériences existantes. Les commandes
/wsp-init fr et /wsp-init math gardent leurs cibles originales. Pour changer le modèle
d’une tâche existante, créer une tâche sous un nouveau nom.

## Concevoir une expérience depuis Pi

Après /wsp-setup, sélectionner un modèle connecté dans Pi 1.10+ et saisir par exemple

```text
/wsp-design notices Extraire la cote ou répondre ABSENT. Équilibrer les deux cas. Prévoir 20 exemples de pratique, 40 de test et 15 passes.
```

Sans arguments, Pi demande le nom et l’objectif. Utiliser un nom inédit, sans /wsp-new préalable.
La commande envoie la consigne au modèle actif pour proposer un plan. Vérifier la métrique,
les contrôles, les effectifs et le budget avant de confirmer la génération. Valeurs proposées
par défaut de 12 exemples de pratique, 24 de test et 10 passes, avec un maximum de 500 chacun.
Les appels consomment le quota du modèle Pi (plan puis lots de dix au maximum).
Un lot illisible, invalide ou dupliqué est généré une seconde fois, ce qui consomme
du quota supplémentaire. Après deux échecs sur un même lot, aucun profil n’est créé.
Le fournisseur reçoit les consignes et les exemples synthétiques. Éviter les données confidentielles.

Le générateur accepte one_of, contains, max_words, bullets et json avec clés obligatoires.
Après validation, le nouveau profil devient actif. Lire protocole.md, config.toml et les deux
JSON dans ~/.pi-wsp/tasks/NOM avant /wsp-prepare. Vérifier les réponses de référence, l’équilibre
et les quasi-doublons. Les seuils décrits dans le rapport restent à interpréter sur les scores.
Aucune exécution GPU automatique. Poursuivre comme pour une tâche personnalisée.

### Exemples d’expériences

Exemples à copier dans Pi, pour des tâches documentaires. Chaque nom ne sert qu’une fois :
en choisir un autre si la tâche existe déjà. Les modèles cibles sont petits. Privilégier des
réponses courtes et fermées, vérifiables par les contrôles du générateur.

Extraction avec réponse « absente » (mesure les hallucinations) :

```text
/wsp-design isbn Extraire l'ISBN présent dans la notice, ou répondre ABSENT s'il n'y en a pas. Moitié des cas sans ISBN, avec des pièges : ISSN, numéros de téléphone, cotes. Prévoir 20 exemples de pratique, 40 de test et 12 passes.
```

Contrôle one_of. Mesure si le modèle cesse d’inventer un ISBN.

```text
/wsp-design annee Donner uniquement l'année de publication sur 4 chiffres à partir de mentions variées : "impr. 1982", "[ca 1900]", "MCMLXXXII", "DL 2015", "1998, cop. 1997". Répondre INCONNUE si aucune date. Prévoir 20 exemples de pratique, 40 de test et 12 passes.
```

Contrôle one_of. Teste la normalisation des mentions de date réelles des notices.

Classification dans une liste fermée (contrôle one_of) :

```text
/wsp-design dewey Classer le document décrit (titre et résumé) dans une centaine de la Dewey : répondre uniquement par 000, 100, 200, 300, 400, 500, 600, 700, 800 ou 900. Équilibrer les dix classes. Prévoir 30 exemples de pratique, 60 de test et 15 passes.
```

```text
/wsp-design langue Donner le code de langue ISO 639-2 du document d'après son titre et son résumé : fre, eng, ger, spa, ita ou lat. Inclure des titres courts et des titres bilingues. Prévoir 24 exemples de pratique, 48 de test et 12 passes.
```

```text
/wsp-design role Indiquer le rôle de la personne citée dans la mention de responsabilité : auteur, traducteur, illustrateur, préfacier ou éditeur scientifique. Exemples : "trad. de l'anglais par", "ill. de", "sous la dir. de", "préf. de". Prévoir 20 exemples de pratique, 40 de test et 12 passes.
```

```text
/wsp-design typdoc Identifier le type de document à partir de la notice : livre, périodique, thèse, carte, partition ou enregistrement sonore. Équilibrer les types. Prévoir 24 exemples de pratique, 48 de test et 12 passes.
```

Format de sortie :

```text
/wsp-design dc Extraire de la notice un objet JSON Dublin Core avec exactement les clés title, creator, date et language. Prévoir 20 exemples de pratique, 40 de test et 15 passes.
```

Contrôle json avec clés obligatoires. Mesure le respect du format, pas la justesse des valeurs.

```text
/wsp-design resume3 Résumer le résumé d'éditeur fourni en exactement 3 puces, sans introduction ni conclusion. Prévoir 16 exemples de pratique, 32 de test et 10 passes.
```

Contrôle bullets avec 3 puces.

```text
/wsp-design concis Répondre à des questions de référence en bibliothèque (horaires, prêt, PEB, accès aux ressources électroniques) en 30 mots maximum, à partir du règlement fourni dans la consigne. Prévoir 20 exemples de pratique, 40 de test et 12 passes.
```

Contrôles max_words et contains sur l’information clé : une réponse courte mais fausse échoue.

Comparer les deux modèles cibles avec le même objectif :

```text
/wsp-design dewey-qwen --model qwen Classer le document décrit dans une centaine de la Dewey : répondre uniquement par 000 à 900. Équilibrer les dix classes. Prévoir 30 exemples de pratique, 60 de test et 15 passes.
```

Conseils pour écrire ses propres objectifs :

- Demander de l’équilibre et des pièges (moitié de cas ABSENT, ISSN à la place d’un ISBN).
  Sans eux, un score élevé ne prouve pas grand-chose.
- Ajouter « inclure des contrôles de régression » pour que le test couvre aussi des cas
  que le modèle original réussit déjà. On voit ainsi si la modification casse quelque chose.
- Préférer one_of : la notation est fiable quand la réponse est courte et fermée
  (code, nombre, étiquette, ABSENT). Une réponse ouverte ne se vérifie qu’approximativement avec contains.
- La langue de la réponse et les expressions régulières existent dans le harness mais pas
  dans /wsp-design. Pour ces tâches, écrire les JSON à la main avec /wsp-new.
- Le modèle qui génère les exemples peut se tromper, surtout sur la Dewey et les dates :
  vérifier les réponses attendues avant /wsp-prepare, puis consulter /wsp-baseline avant /wsp-check.

## Tâche personnalisée

Après /wsp-setup, exécuter `/wsp-new cotes`. Cette commande active le profil et crée
trois fichiers dans ~/.pi-wsp/tasks/cotes (ou sous PI_WSP_HOME). Demander à Pi de préparer
les fichiers depuis une description en langage naturel, ou les éditer directement.

- config.toml définit [astra] criterion, model et [harness] budget_edit. Conserver les chemins générés.
- practice.json contient les exemples accessibles au chercheur. Adapter aussi _note.
- test.json sert à comparer modèle original et modèle édité avec eval-tasks. Ne pas fournir ces questions au chercheur.
  Le chemin est déclaré interdit dans ses consignes. Cela ne garantit pas une isolation en lecture.

Exemple de fichier au format mono-tour :

```json
{"items":[{"id":"p1","lang":"fr","category":"cote","prompt":"Donne uniquement la cote de cette notice : Atlas, cote G42.","checks":[{"type":"one_of","values":["G42"],"part":"answer"}]}]}
```

Les deux profils personnalisés produisent une partie raisonnement. answer cible le texte après
</think>. Le contrôle one_of tolère certaines variantes de casse et ponctuation.
Voir [les contrôles disponibles](https://github.com/jpacifico/wsp-harness/blob/be98196fec246322dedb87738a337e7d5162dcd9/harness/_checks.py).
Les deux exemples par fichier servent uniquement à vérifier le format. Remplacer les exemples
par des cas représentatifs et inclure des contrôles de régression. Utiliser des identifiants
et des prompts distincts dans les deux fichiers. Vérifier manuellement les quasi-doublons.

Lancer /wsp-validate puis /wsp-prepare. Après le démarrage de la préparation, les trois
fichiers sont figés pour ce profil. Pour modifier la tâche, utiliser un nouveau nom.
Attendre la réussite de smoke dans /wsp-status avant /wsp-check puis /wsp-run :
les deux commandes sont refusées tant que smoke n’a pas réussi.

Pendant smoke, le modèle original répond aux exemples de pratique (diagnostic de départ,
sur GPU, sans session Codex ni passe du budget). `/wsp-baseline` affiche son score. Si le modèle
réussit déjà presque tout, WSP a peu à gagner : rendre la tâche plus difficile ou en choisir une autre.
`/wsp-check` le signale dans sa demande de confirmation à partir de 90 % de réussite.
Le diagnostic est activé (`guardrails = ["start"]` dans `[harness]`) pour les tâches créées
par /wsp-new ou /wsp-design. Pour une tâche plus ancienne, ajouter cette ligne avant /wsp-prepare.
Les profils fr et math ne l’activent pas.
Revenir à la tâche avec /wsp-init cotes. La commande /wsp-probe reste spécifique au profil fr.
Une nouvelle métrique absente des contrôles du harness nécessite du développement Python.

## Stockage et coûts

Définir éventuellement PI_WSP_HOME sur un volume privé persistant avant de lancer Pi
(par défaut ~/.pi-wsp). Les profils fr.toml et math.toml sont conservés à chaque sélection.
Chaque profil réutilise son dossier de résultats. Pour une expérience indépendante,
choisir un nouveau PI_WSP_HOME. Le budget en passes ne plafonne ni le coût GPU ni le quota Codex.
Configurer une limite chez le fournisseur et arrêter l’instance après vérification des sauvegardes.

`/wsp-backup` et `/wsp-restore` délèguent au harness. Le dossier backups est local
par défaut et disparaît avec un disque éphémère. Copier les sauvegardes et les TOML
sur un volume durable avant suppression. Ne pas archiver les identifiants Pi ou Codex.
Après restauration, relancer le contrôle réel. Aucun envoi automatique de modèle.

## Mise à jour

Pour mettre à jour une installation locale, remplacer le dossier du package et relancer Pi.
Conserver le dossier de données ~/.pi-wsp.

## Développement

`npm test` utilise Node 24 et Python 3.11+ sans GPU. Le pipeline et l’interface Pi sont simulés.
Les tests Python supposent Linux ou macOS. GitHub Actions les exécute sous Ubuntu à chaque push sur main et à chaque pull request.
`python3 wsp.py --help` liste les actions du contrôleur.
Voir aussi le [guide du harness](https://github.com/jpacifico/wsp-harness/blob/main/docs/guide.md).
