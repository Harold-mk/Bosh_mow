# Bosh mow

Une application de bureau personnelle, locale et gratuite pour apprendre ses cours : importez
vos PDF de cours, répondez à des questions écrites par l'IA, révisez-les en répétition
espacée et testez-vous avec des évaluations.

Tout tourne sur votre ordinateur et l'interface est en français. L'application est écrite en
Python (FastAPI, SQLite), React + TypeScript et pywebview, et emballée en programme Windows
avec PyInstaller. La répétition espacée utilise
[FSRS](https://github.com/open-spaced-repetition/py-fsrs) ; les fonctions d'IA utilisent
Claude (par Claude Code) et un modèle local avec Ollama.

> **État :** tout ce que prévoyait la première version est prêt : préparer une matière à
> partir de ses fichiers, l'étudier avec des questions écrites par Claude et révisées en
> répétition espacée, corriger tous les types de réponses, par le code ou par Claude,
> s'entraîner avec des exercices résolus pas à pas, passer des évaluations chronométrées
> corrigées par Claude, les statistiques, le planning, le lecteur et son assistant, et les
> paramètres, avec les questions traduites en français par le modèle local. Depuis sa
> première vraie utilisation, l'assistant converse aussi sur le document lu, et
> l'application existe en programme Windows, `Bosh mow.exe`, avec son icône et ses
> raccourcis.

## Ce que fait l'application

### Préparer une matière

- **Premier lancement :** trois habitudes d'étude, votre temps d'étude par jour (en semaine
  et le week-end) et un plan « si… alors… » qui ancre votre séance quotidienne.
- **Nouvelle matière :** donnez-lui un nom et une date d'examen, puis déposez vos livres
  (PDF) et vos notes (Markdown). Chaque fichier est lu sur votre ordinateur, sans IA : son
  texte, son plan (signets, titres Markdown, ou titres devinés d'après leur taille) et les
  pages faites surtout d'images.
- **La proposition de Claude :** à partir du plan, ou du texte, de vos fichiers, Claude
  propose jusqu'à 5 objectifs (« Être capable de… ») et un découpage en chapitres qui couvre
  toutes les pages. Vous corrigez tout avant l'enregistrement : les objectifs, les titres
  des chapitres, et quels chapitres sont essentiels ou secondaires. Chaque réponse est
  contrôlée selon les règles de sa tâche, et redemandée une fois si elle en enfreint une.
- **Sans Claude :** quand Claude n'est pas disponible (hors ligne, limite de l'abonnement),
  vous écrivez vos objectifs vous-même ; la proposition vient plus tard, au retour de
  Claude.
- **Diapositives :** une fois les chapitres validés, Claude décrit en texte, en
  arrière-plan, les pages faites surtout d'images ou de schémas, pour que les questions à
  venir couvrent tout le cours.
- **Vos matières :** la liste des matières, l'examen le plus proche en premier, et la page
  de chaque matière avec les jours restants avant l'examen, ses objectifs, ses chapitres et
  ses documents.

### Étudier

- **Notions et questions :** une fois les chapitres validés, Claude découpe le premier
  chapitre en notions, les idées à apprendre, chacune avec ses pages. Vous les validez, en
  renommant au besoin un titre, puis Claude écrit en arrière-plan les questions de chaque
  notion. Le chapitre suivant est préparé quand vous commencez le dernier chapitre prêt, ou
  quand vous le demandez. « Signaler » retire une question fausse.
- **La révision du jour :** les questions dues aujourd'hui, toutes matières mêlées, dans une
  séance de 15 minutes en plein écran. Vous dites à quel point vous étiez sûr de chaque
  réponse (« Sûr », « Hésitant », « Au hasard ») : avec sa correction, cela fixe la
  prochaine date de révision avec FSRS. Une question manquée revient plus tard dans la
  séance ; ce qui reste après 15 minutes attend le lendemain.
- **Une nouvelle notion :** après la révision, la notion suivante de la matière la plus en
  retard sur son examen final : une question d'échauffement sur une notion déjà apprise,
  deux questions de prétest, une lecture guidée de ses pages (le texte est masqué au bout de
  10 minutes : vous cherchez les réponses de mémoire), un test de ses cinq questions de
  révision, celle du « pourquoi ? » en dernier, ses exercices, puis une pause de 5 minutes
  avant la notion suivante.
- **Concentration :** une case « Ne pas déranger » et le plein écran avant chaque séance, un
  parking pour les pensées qui passent (touche P), trié à la fin, et « J'ai décroché » quand
  l'esprit s'échappe.
- **Accueil :** la séance du jour, les questions dues aujourd'hui et vos jours réussis, ceux
  où la séance minimum a été faite ; la barre latérale montre les minutes du jour vers ce
  minimum de 15 minutes. Aucun écran ne compte les jours manqués ni les questions en
  retard : l'application prévient seulement avant un deuxième jour manqué de suite, et
  après une absence elle propose la séance minimum seule.
- **Lecteur :** les pages d'origine de vos PDF, avec leur plan, la navigation entre les
  pages et le zoom, ouvert depuis une matière ou un chapitre. Depuis une correction (« Voir
  le cours ») ou la lecture guidée, il s'ouvre à la bonne page par-dessus la séance, qui
  attend dessous.

### Correction

- **Sans IA, tout de suite :** les QCM, les valeurs et les réponses courtes sont corrigés
  par le code. Une valeur est juste dans la tolérance de sa question, écrite avec une
  virgule ou un point, en fraction, ou avec son unité. Une réponse courte est comparée sans
  tenir compte de la casse, des accents ni de la ponctuation, avec une faute de frappe
  tolérée, sauf sur un chiffre et dans une réponse de moins de 4 caractères (« n-1 » n'est
  pas « n-2 »).
- **Les réponses ouvertes, par Claude :** Entrée envoie votre réponse à Claude, qui la
  corrige pendant que vous choisissez votre confiance : chaque critère de la question rempli
  ou non, avec une phrase, puis un commentaire et la réponse modèle. L'application donne le
  verdict : juste quand tous les critères sont remplis. Après 15 secondes d'attente, la
  séance continue, et la correction s'affiche à la fin.
- **« Je pense avoir juste » :** une valeur ou une réponse courte que le code a jugée fausse
  part chez Claude en arrière-plan. Si Claude est d'accord, la réponse devient juste dans
  l'historique, la question est replanifiée, et votre formulation est acceptée désormais.
- **Sans Claude :** un modèle local, Qwen 3.5 4B avec Ollama, corrige les réponses ouvertes
  à sa place, provisoirement. Claude vérifie ces corrections à son retour, et corrige
  l'historique s'il n'est pas d'accord.
- **Fin de séance :** les questions à revoir, les erreurs commises en étant sûr d'abord, et
  les corrections arrivées après que vous avez quitté leur question.

### Exercices

- **Écrits par Claude :** après les questions d'une notion, Claude écrit ses exercices en
  arrière-plan : un exemple résolu, un problème à compléter et trois problèmes à résoudre
  seul, chacun avec une solution pas à pas et des points pour chaque étape. Une notion sans
  rien à pratiquer n'en a pas, avec la raison. La page du chapitre les liste, avec
  « Signaler » et « Réessayer ».
- **Dans une nouvelle notion :** après le test, une étape « Exercice » de 8 minutes : vous
  lisez l'exemple résolu, terminez le problème à compléter, puis résolvez un problème seul.
  Seul le résultat est demandé, sans confiance. Une valeur est corrigée par le code ; un
  raisonnement ou un morceau de code est corrigé par Claude, étape par étape d'après la
  solution (le code est lu, jamais exécuté). C'est juste avec 80 % des points et la
  dernière étape juste ; sinon l'application montre l'étape où vous avez perdu le fil. La
  solution complète suit chaque réponse.
- **Dans les révisions :** les trois problèmes à résoudre seul entrent en répétition
  espacée, et chacun compte 3 minutes des 15 du jour. Tant que vous n'en avez pas résolu
  deux d'une même notion de suite, « Revoir l'exemple résolu » remontre son exemple résolu.

### Évaluations

- **Planifiées pour vous :** une évaluation de chapitre 2 jours après l'étude de sa dernière
  notion, un partiel à mi-chemin du final, l'examen final 7 jours avant la date d'examen,
  et deux contrôles de rappel 30 et 90 jours après. Les dates suivent la date d'examen de la
  matière, modifiable sur sa page : le final et le partiel bougent avec elle tant qu'ils ne
  sont pas commencés. Chaque évaluation est placée au début de la soirée de son jour. La
  page « Évaluations » liste celles à venir et celles passées, avec leur note ; l'accueil
  montre la prochaine.
- **Écrites par Claude :** 2 jours avant, Claude écrit l'évaluation en arrière-plan : des
  questions jamais vues en séance, sur les seules notions déjà étudiées, avec au moins la
  moitié des points sur l'application et l'analyse, et chaque objectif interrogé au moins
  deux fois. Une évaluation de chapitre dure 20 minutes, avec 8 questions et un problème à
  résoudre seul ; le partiel 45 minutes, avec un court cas pratique ; le final 2 heures,
  avec 20 questions et un cas pratique qui vaut environ 40 % du temps ; un contrôle de
  rappel 15 minutes, avec 6 questions. Une évaluation qui n'est pas prête le jour dit est
  annoncée pour le lendemain.
- **La passer :** en plein écran et chronométrée, sans le cours ni aucune correction avant
  la fin. Vous circulez librement entre les questions et donnez votre confiance pour chaque
  réponse. Chaque réponse est enregistrée aussitôt : si vous partez ou fermez l'application,
  le chrono continue et vous reprenez où vous en étiez ; à zéro, la copie est rendue telle
  quelle.
- **Corrigées par Claude :** le code corrige les questions fermées, et Claude seul corrige
  les réponses écrites et les étapes des problèmes (pas de correction provisoire : une note
  n'est donnée qu'une fois). Le résultat montre la note face au seuil de 80 %, les
  objectifs acquis, en cours ou non acquis, le score par chapitre et par niveau, votre
  justesse quand vous étiez sûr, hésitant ou au hasard, une synthèse de Claude, puis la
  correction de chaque question, les erreurs commises en étant sûr d'abord, avec « Voir le
  cours ».
- **La suite :** les questions manquées reviennent dans la révision du lendemain. Un
  chapitre sous 80 % a un rattrapage 3 jours plus tard, avec de nouvelles questions sur les
  notions manquées ; après le final, un rattrapage 4 jours plus tard porte sur les
  objectifs pas encore acquis.
- **Contestation :** pendant 7 jours, une question sans tous ses points peut être contestée
  une fois, avec votre argument. Claude la réexamine point par point ; les points ne peuvent
  qu'être ajoutés, et un rattrapage devenu inutile est annulé.

### Statistiques

- **Mesurées par vos réponses, pas par une impression :** une notion est maîtrisée quand
  chacune de ses questions de révision a reçu au moins une réponse juste 7 jours ou plus
  après la réponse précédente. La maîtrise d'une matière pèse chaque chapitre selon ses
  pages, et un chapitre pas encore découpé en notions ne compte rien de maîtrisé ; le seuil
  est de 80 %.
- **Page Statistiques :** sur les 4 dernières semaines ou depuis le début, votre temps
  d'étude, vos jours réussis, vos réponses justes et vos questions ; le temps d'étude par
  jour, semaine ou mois, partagé entre révisions et nouvelles notions, avec ses chiffres
  dans un tableau ; la maîtrise, les réponses justes et le temps de chaque matière ; votre
  justesse quand vous êtes sûr, hésitant ou au hasard, en une phrase ; et les moments où
  l'esprit s'est échappé.
- **Accueil :** votre régularité sur l'année, votre temps d'étude des 14 derniers jours face
  au minimum de 15 minutes, et la maîtrise de chaque matière.
- **Page d'une matière :** sa maîtrise, sa rétention (les réponses justes aux questions
  reposées 7 jours ou plus après), le temps passé dessus et votre justesse pour chaque
  confiance.
- **Bilan de séance :** à la fin de la révision du jour, et de toute la séance une fois
  terminées les notions qui la suivent : le temps, les questions, les réponses justes, le
  minimum du jour, les questions à revoir, le test de chaque notion étudiée, votre confiance
  et quand les questions reviennent.

### Planning et rappels

- **Vos soirées :** chacune commence à son heure (19 h en semaine et 10 h le week-end par
  défaut) et dure votre temps d'étude de ce jour. Elle contient les évaluations du jour,
  puis la révision du jour (15 minutes), puis des notions de 30 minutes avec une pause de
  5 minutes entre deux, autant qu'il en tient d'entières.
- **Calculé à rebours de vos examens :** chaque notion va à la matière la plus en retard,
  celle qui a le plus de notions restantes par jour avant son examen final ; un chapitre pas
  encore découpé compte environ une notion par 6 pages.
- **Page Planning :** la semaine en grille horaire, avec ce qui a été fait, ce qui a été
  manqué et ce qui est prévu ; un créneau ouvre son détail, et celui du jour lance la
  séance. La fenêtre de réglages change les heures, les temps d'étude et le plan « si…
  alors… », et la grille suit aussitôt. Une soirée manquée ne devient pas une dette : ce qui
  était prévu passe aux jours suivants.
- **Accueil et bilan de séance :** une tuile « Ce soir » avec l'heure du prochain créneau,
  le programme de la soirée, et après une séance la suivante, le lendemain.
- **Rappel :** une fois activé, une notification Windows montre votre plan au début de
  chaque soirée, sauf si la séance minimum est déjà faite ; un clic ouvre l'application.
  Quand l'application est ouverte, elle affiche le rappel elle-même.

### La lecture et l'assistant

- **Lecture libre :** « Lire le cours » ouvre le dernier fichier lu à sa dernière page. Le
  texte d'un PDF se sélectionne ; les notes Markdown s'affichent avec leurs formules, leur
  code et leurs tableaux. Le temps de lecture apparaît dans les statistiques sous
  « Lecture », mais ne compte jamais pour le minimum du jour.
- **Surlignages :** un passage sélectionné peut être surligné ; les surlignages sont gardés
  par l'application, et le fichier lui-même n'est jamais modifié.
- **Fin d'une notion :** en lecture libre, la fin d'une notion déjà étudiée propose
  « Teste-toi » : jusqu'à 3 de ses questions de révision, fermées, auxquelles vous répondez
  comme en révision.
- **Vos propres questions :** « Créer une question » sur un passage, ou depuis la page du
  chapitre. Claude la complète en arrière-plan : la notion à laquelle elle appartient, la
  réponse attendue, les critères, une formulation plus claire au besoin, et si elle dépasse
  le cours. Vous la relisez dans l'onglet « Créées par toi », en gardant votre formulation
  ou celle de Claude, avant qu'elle entre dans vos révisions ; sans Claude, vous la
  complétez vous-même. L'onglet « À réviser » liste les questions du chapitre dues
  aujourd'hui.
- **L'assistant :** « Expliquer » sur un passage ouvre un panneau à côté des pages, où
  Claude l'explique aussitôt à partir de sa page et de sa notion, avec formules et code, les
  pages sur lesquelles il s'appuie et ce qui dépasse le livre. « Pourquoi ? », « Un
  exemple », « Pas à pas », « Montre en code », « Développe » ou votre propre question
  suivent dans le même fil. Chaque réponse se termine par une question pour vérifier que
  vous avez compris, corrigée comme une réponse ouverte ; « Ajouter à ma file » en fait une
  de vos propres questions. Quand Claude n'est pas disponible, le modèle local répond, et le
  dit. L'assistant n'est pas proposé pendant le prétest et le test d'une nouvelle notion.
- **Une conversation sur le document :** le bouton « Assistant » ouvre le panneau sans
  passage. Chaque question posée part avec la page que vous lisez, et Claude répond à partir
  d'elle, des notions et des objectifs de son chapitre ; les actions rapides portent ensuite
  sur sa dernière réponse. « Nouvelle conversation » repart de zéro.

### Paramètres et traduction

- **Des questions en français :** Claude écrit les questions, les exercices et les
  évaluations en anglais ; le modèle local les traduit en français en arrière-plan, en
  gardant tels quels le code, les formules, les nombres et les termes du glossaire de la
  matière, et chaque traduction est vérifiée avant d'être gardée. Elles s'affichent en
  français partout où elles apparaissent, avec « Voir l'original » pour lire l'anglais ; une
  question pas encore traduite reste en anglais. Les questions générées avant sont traduites
  aussi, les plus proches de leur révision d'abord.
- **Page Paramètres :** l'état de chaque IA sans dépenser d'appel (le modèle local tel
  qu'Ollama le liste, Claude tel que son dernier appel le dit) et les tâches encore en
  attente ; qui fait quoi ; des interrupteurs pour la traduction, le plein écran des
  séances, le rappel et un son discret à la fin d'un chrono de séance ; les heures, reprises
  par le planning ; le thème clair (un thème sombre viendra plus tard) ; la version.
- **Vos données :** le dossier des données, ouvert dans l'explorateur de fichiers en un
  clic. La base est copiée une fois par jour au démarrage de l'application, et chaque fois
  que vous le demandez ; les dix dernières copies sont gardées.

## Comment ça marche

- Une seule application Python : un serveur FastAPI local, sur 127.0.0.1 seulement, et une
  fenêtre pywebview qui affiche l'interface React.
- Vos données restent sur votre ordinateur, dans `%LOCALAPPDATA%\BoshMow` : la base SQLite
  et ses copies, une copie intacte de chaque fichier importé, et un journal des appels aux
  IA.
- Claude est appelé par `claude -p` avec votre abonnement Claude, jamais avec une clé d'API.
  Il tourne sans aucun outil, réglage ni serveur MCP : il ne voit que ce que l'application
  lui envoie. Les tâches de Claude tournent en arrière-plan, une à la fois, et attendent
  quand Claude n'est pas disponible. Un appel trop long est retenté une fois, puis sa tâche
  est signalée en échec.
- Les traductions ont leur propre file en arrière-plan, sur le modèle local : elles
  n'attendent jamais Claude et ne retardent pas ses tâches. Chaque texte anglais est traduit
  une seule fois et gardé, pour toutes les questions qui le contiennent.
- Un chapitre est préparé en appels courts : d'abord ses notions, puis, une fois qu'elles
  sont validées, les questions de chaque notion, puis ses exercices, un appel chacun.
- Une évaluation est écrite en appels courts elle aussi : un par chapitre, avec les
  questions déjà vues pour qu'aucune ne revienne, puis un pour le cas pratique.
  L'application fixe combien de questions reçoit chaque chapitre, puis vérifie les niveaux
  et les objectifs couverts.
- Une réponse ouverte est corrigée dans son propre fil dès qu'elle est envoyée, jamais
  derrière une tâche de fond. Quand Claude ne peut pas répondre, le modèle local la corrige
  par l'API locale d'Ollama, avec le même prompt et les mêmes contrôles.
- Quand un verdict change après coup (une contestation acceptée, une correction provisoire
  infirmée), la question est replanifiée en rejouant toutes ses réponses avec FSRS.
- Les statistiques et le planning sont calculés à chaque affichage à partir de l'historique
  de vos réponses et de vos séances : aucun chiffre ni aucun plan n'est stocké en dehors de
  cet historique.
- Le rappel est fait de deux tâches planifiées de Windows, créées et supprimées par
  l'application ; elles lancent l'application avec `--reminder` (le programme construit
  lui-même, ou Python sans console depuis les sources), qui affiche la notification par
  PowerShell, sans aucune bibliothèque en plus.
- Chaque tâche d'IA a un prompt versionné dans [`prompts/`](prompts), un schéma de sortie
  Pydantic et des contrôles automatiques. Les tests n'appellent jamais d'IA : ils en
  utilisent une fausse.
- Le lecteur ne dessine que les pages PDF proches de l'écran, pour qu'un long livre reste
  léger, et ne charge les moteurs de rendu du Markdown et des formules qu'au premier
  besoin.
- L'assistant répond dans son propre fil, comme une réponse ouverte, avec les derniers
  échanges de sa conversation, sur un passage ou sur le document, jamais derrière une tâche
  de fond ; chaque échange est gardé avec sa page et sa notion.
- Le programme construit emporte Python, les bibliothèques, l'interface construite, les
  prompts et les migrations ; il les trouve là où PyInstaller les décompresse, et appelle
  Claude Code sans ouvrir de console.
- Une copie de la base passe par l'API de sauvegarde de SQLite, pour être complète même
  pendant que l'application écrit.

## Prérequis

- Windows 10 ou 11 avec le runtime Microsoft Edge WebView2 (préinstallé sur Windows 11).
- Python 3.12 ou plus récent et Node.js 22.22 ou plus récent, pour lancer l'application
  depuis les sources ou la construire ; le programme construit n'a besoin ni de l'un ni de
  l'autre.
- [Claude Code](https://claude.com/claude-code), connecté avec un abonnement Claude, pour
  les fonctions d'IA.
- En option : [Ollama](https://ollama.com) avec le modèle `qwen3.5:4b`, qui traduit les
  questions en français, et corrige les réponses ouvertes et explique les passages quand
  Claude n'est pas disponible.

## Démarrer

```powershell
# 1. Environnement Python
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. Construire l'interface
cd frontend
npm install
npm run build
cd ..

# 3. Lancer l'application
python -m bosh_mow
```

Pour l'ouvrir comme n'importe quelle application de bureau, depuis le menu Démarrer ou la
barre des tâches, construisez-la en programme Windows (ci-dessous).

## Construire le programme Windows

L'application se construit en programme Windows avec [PyInstaller](https://pyinstaller.org),
installé avec les dépendances de développement :

```powershell
cd frontend ; npm run build ; cd ..
pyinstaller bosh_mow.spec --noconfirm
```

On obtient `dist\Bosh mow\`, environ 140 Mo : `Bosh mow.exe` et, à côté, le dossier
`_internal` dont il a besoin. Le programme tourne sans Python ni Node.js, dans sa propre
fenêtre et avec sa propre icône dans la barre des tâches ; WebView2, Claude Code et Ollama
restent ceux de l'ordinateur. Il utilise les mêmes données que l'application lancée depuis
les sources, dans `%LOCALAPPDATA%\BoshMow` ; quand le rappel est activé, Windows lance la
dernière ouverte des deux, le programme ou les sources. Sans console, le programme
n'affiche aucune erreur : pour les lire, lancez l'application depuis les sources.

`.\shortcuts.ps1` ajoute ensuite « Bosh mow » au menu Démarrer et au Bureau. Épinglé à la
barre des tâches, le raccourci ne fait qu'une icône avec la fenêtre ouverte ; une nouvelle
construction les laisse valables.

## Développement

Lancez le serveur de développement Vite et l'application dans deux terminaux :

```powershell
cd frontend ; npm run dev     # terminal 1 : l'interface, rechargée à chaud
python -m bosh_mow --dev      # terminal 2 : la fenêtre, pointée sur le serveur Vite
```

Tests et style du code :

```powershell
pytest
ruff check . ; ruff format .
```

## Licence

[MIT](LICENSE) © Harold Mokam

Les fichiers PDF sont lus avec [PyMuPDF](https://pymupdf.readthedocs.io), sous licence GNU
AGPL-3.0 (ou sous une licence commerciale d'Artifex). Le lecteur dessine les pages PDF avec
[PDF.js](https://mozilla.github.io/pdf.js/), sous licence Apache 2.0. Le Markdown est
affiché avec [marked](https://marked.js.org) et les formules avec
[KaTeX](https://katex.org), tous deux sous licence MIT.
