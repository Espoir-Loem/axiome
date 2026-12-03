# RFC-0008 : Axiome agent, décomposition, outils et MCP

- **Statut** : Acceptée (2026-12-03, par le mainteneur, phase 1 d'abord)
- **Date** : 2026-12-03
- **Jalon** : M8 (proposé)
- **Dépend de** : RFC-0003 (squelettes), RFC-0006 (modèle de code), RFC-0007 (contexte), ADR-0006 (zéro modèle pré-entraîné)

## Contexte

Le mainteneur veut qu'Axiome mène une tâche jusqu'au bout : comprendre ce qu'il faut chercher et faire, lancer des commandes, chercher, corriger et retenir, préparer des commits, ouvrir un navigateur, déboguer, optimiser, décomposer un problème complexe, juger un code, comprendre « je voulais dire X », utiliser les outils de développement, MCP et agents, et analyser images, sons, PDF, vidéos, sites et applications.

Aujourd'hui Axiome répond à une question à la fois (RFC-0007 corrige le contexte), répare un test (`--fix`) et vérifie un patch par les tests. Il n'a ni boucle d'action, ni protocole d'outils.

## Ce qui est réaliste sans modèle de langage

La **couche d'orchestration** est symbolique et vérifiable : Axiome n'a pas besoin de « deviner » pour planifier si le but, les outils et les conditions de réussite sont explicites.

1. **Tâche et but.** Une tâche = but + critères de réussite vérifiables (tests verts, commande de sortie 0, fichier présent, page contenant X). Pas de critère vérifiable → Axiome le demande.
2. **Décomposition (planification hiérarchique).** Bibliothèque de méthodes de résolution écrites à la main (HTN) : corriger un test, ajouter une fonction, déboguer une exception, optimiser un goulot mesuré, préparer un commit, enquêter sur une page web. Une méthode se décompose en sous-tâches, chacune avec son **propre mini-contexte** (état de dialogue de RFC-0007, résumé en fin de sous-tâche) : un problème complexe devient plusieurs petits contextes.
3. **Protocole d'outils.** Interface unique (nom, schéma d'entrée, effet, permission) pour : shell dans le bac à sable, lecture/recherche de fichiers, `git` (préparer un commit, jamais pousser), recherche web, navigateur, profileur. Chaque appel est journalisé et rejouable.
4. **Permissions.** Lecture seule par défaut ; écriture, réseau, commande hors liste blanche et tout `git push` demandent une confirmation explicite de l'utilisateur. Aucune action destructive sans prévisualisation.
5. **Client MCP.** JSON-RPC sur stdio, en bibliothèque standard : Axiome peut appeler des serveurs MCP existants (navigateur Playwright, bases, documents). Il n'est pas obligé d'en être un.
6. **Navigateur.** Via un serveur MCP Playwright externe : ouvrir une URL, lire le texte/DOM, capturer une page, extraire des faits avec source, sans interpréter les pixels.
7. **Juger un code.** Revue déterministe existante (analyse, revue de diff) enrichie de règles nommées, de mesures (complexité, couverture, performances) et de preuves par les tests.
8. **Correction du contexte.** « Je voulais dire X » : l'état de dialogue remplace le référent précédent et rejoue la tâche concernée, la correction étant journalisée.
9. **Économie.** Les outils de mesure et scripts remplacent la lecture de fichiers entiers : index du code, `--analyze`, profils ; décomposer évite de tout charger.

## Ce qui n'est pas réaliste sans modèle appris

Comprendre une **image**, un **son** ou une **vidéo**, lire un PDF scanné ou une capture d'écran demande des modèles appris (reconnaissance de caractères, reconnaissance de parole, vision). Entraîner cela de zéro dépasse la machine cible (6 cœurs, environ 1 Go de RAM libre). Texte natif d'un PDF, métadonnées d'image, sous-titres de vidéo et DOM de page restent faisables sans modèle.

**Décision requise du mainteneur** (ADR à écrire) : pour la perception, accepter des **outils externes optionnels** appelés comme n'importe quel outil (par exemple OCR, reconnaissance vocale locale), hors du noyau et hors dépendances d'exécution, avec leur licence listée, ou rester sans perception. Aucun modèle n'est embarqué dans Axiome.

## Hors périmètre

Raisonnement libre de type grand modèle de langage, génération de code hors bibliothèque et modèle appris (RFC-0006), tout accès réseau implicite.

## Phases et mesure

Mesure d'abord : un banc de tâches d'agent (écrit avant le code, réservé), dans un dépôt jouet : « corrige ce test », « prépare le commit », « trouve pourquoi cette page échoue », « optimise cette fonction mesurée ». Critère : tâche réussie quand ses critères vérifiables passent, nombre d'actions, temps.

1. Tâche, outils, permissions, journal ; shell et git dans le bac à sable (préparer un commit, sans push).
2. Planificateur hiérarchique et sous-contextes ; méthodes : corriger, déboguer, optimiser.
3. Client MCP ; navigateur Playwright.
4. Correction du contexte (« je voulais dire X ») et résumés.
5. Perception par outils externes, selon la décision ci-dessus.

## Questions ouvertes

1. Perception : **décidé par le mainteneur le 2026-12-03 : outils externes optionnels**, hors du noyau, appelés comme n'importe quel outil (ADR-0012 à accepter avant tout code).
2. Liste blanche initiale de commandes shell.
3. Serveurs MCP à valider un par un (licence, permissions).
