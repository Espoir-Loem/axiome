# RFC-0009 : Interface de terminal (TUI) d'Axiome pour le travail de développement

- **Statut** : Proposée (disposition révisée le 2026-12-03)
- **Date** : 2026-12-03
- **Jalon** : M8 (proposé)
- **Dépend de** : RFC-0007 (contexte), RFC-0008 (agent, permissions), ADR-0013 (interprète), ADR-0003 (aucune dépendance d'exécution)

## Contexte

Le mainteneur veut une interface de travail du type de celle des assistants de code actuels, « en mieux ». Axiome n'a aujourd'hui qu'un REPL ligne à ligne (`axiome>`), sans plan visible, sans vue des modifications, sans validation des actions. Une interface ne rend pas Axiome plus capable : elle rend visibles ses vraies différences, qui sont la vérification, le déterminisme et l'honnêteté sur ses limites.

## Ce que « en mieux » veut dire ici

On ne promet pas de dépasser un grand modèle de langage sur la compréhension ou l'écriture de code. On vise ce qu'un assistant probabiliste ne peut pas montrer :

1. **Chaque affirmation porte son statut** (PROUVÉ, VÉRIFIÉ, PLAUSIBLE, NON VÉRIFIÉ) et sa source, visibles sans commande.
2. **Chaque patch porte son verdict** : tests passés dans le bac à sable, nombre, durée, empreinte du résultat. Un patch non vérifié est marqué comme tel et ne peut pas être appliqué par erreur.
3. **Le plan est lisible et modifiable** avant l'action : étapes, outils prévus, permissions demandées.
4. **Rejouable** : la session est un journal ; la rejouer donne les mêmes sorties (hors interprète externe, dont les directives sont en cache).
5. **Honnête** : « je ne sais pas » et « je ne comprends pas cette phrase » sont des états affichés, jamais une réponse inventée ou un résultat web sans rapport.
6. **Fonctionne hors ligne** et indique à tout moment ce qui est actif : interprète, réseau, mode de permission.

## Disposition (révisée le 2026-12-03 sur demande du mainteneur)

Le mainteneur veut une interface **de même modèle d'interaction que Claude Code, hors couleur**. La première version de cette RFC proposait trois panneaux ; elle est remplacée par un **flux unique**, qui est le modèle des assistants de code en terminal.

Ce qu'on reprend : le **modèle d'interaction**, c'est-à-dire la disposition et les gestes. Ce qu'on ne reprend pas : le nom, le logo ou l'art ASCII de marque, les textes d'interface d'un autre produit, ses icônes ou sa palette. Axiome a son propre nom, ses propres libellés et son propre thème.

```
 axiome · projet axiome · develop · mode : lecture seule

 > la somme d'une liste de nombres

 ● Je propose `sum_list`.                                         VÉRIFIÉ
   ⎿ pytest : 216 tests passés dans le bac à sable, 1,4 s

 ● Écrire total.py ?
   ┌ total.py ─────────────────────────────────────────────────┐
   │ + def sum_list(items):                                     │
   │ +     total = 0                                            │
   │ +     for item in items: total += item                     │
   │ +     return total                                         │
   └────────────────────────────────────────────────────────────┘
   1. Oui    2. Oui, et ne plus demander pour ce fichier    3. Non

╭────────────────────────────────────────────────────────────────╮
│ > _                                                            │
╰────────────────────────────────────────────────────────────────╯
  ? raccourcis · / commandes · @ fichier · ! shell · lecture seule
```

- **Un flux qui défile** : les tours de l'utilisateur et d'Axiome, avec les appels d'outils en blocs repliables et leur résultat en retrait.
- **Zone de saisie encadrée en bas**, sur plusieurs lignes (retour à la ligne sur Maj+Entrée), avec ligne d'aide sous la zone.
- **Appel d'outil à effet** : un bloc de confirmation numéroté (oui, oui et ne plus demander, non), avec le diff avant l'écriture. `git push` n'a jamais de choix « oui ».
- **Liste de tâches** affichée pendant l'exécution (le plan de la RFC-0008), avec l'état de chaque étape.
- **Diff** coloré (ajouts et suppressions) avec le **badge de vérification** d'Axiome sur chaque proposition.
- **Menu de commandes** en tapant `/` (liste ci-dessous), complétion des fichiers avec `@`, passage direct au shell du bac à sable avec `!`.
- **Modes de permission** parcourus au clavier (Maj+Tab) : lecture seule, avec confirmation, plan seul. Le mode actif est écrit dans la ligne d'aide.
- **Échap** interrompt l'action en cours ; **deux fois Échap** ouvre le retour en arrière sur un tour précédent, par le journal.
- **Ctrl+R** : recherche dans l'historique de saisie ; flèches haut et bas : historique.
- **Entête** d'une ligne (projet, branche, mode) et **ligne d'état** (interprète actif, hors ligne, mémoire du bac à sable).

Ce qu'Axiome ajoute à ce modèle, et qui le rend différent : le **statut** de chaque réponse (PROUVÉ, VÉRIFIÉ, PLAUSIBLE, NON VÉRIFIÉ), le **badge de vérification** sur chaque patch, la mention « je ne comprends pas cette phrase » à la place d'une réponse inventée, et le **journal rejouable**.

## Commandes, mentions et raccourcis

Même geste que les assistants de code : taper `/` ouvre un menu filtrable au fil de la frappe ; `@` ouvre la complétion de chemins du dépôt ; `!` envoie une commande au shell du bac à sable. Chaque commande a un nom en français et un alias en anglais, et est listée par `/aide`.

| Commande | Effet |
|---|---|
| `/connect` | Connecte un interprète externe (ADR-0013) : choix du fournisseur (API de Claude par `ANTHROPIC_API_KEY`, autres API, modèle local, interface web pilotée). La clé n'est lue que dans l'environnement, jamais écrite ni journalisée ; l'activation est explicite et réversible. |
| `/déconnecter` (`/disconnect`) | Revient aux règles locales. |
| `/model` (`/modèle`) | Choisit le modèle du fournisseur connecté ; sans interprète, affiche « règles locales » et le niveau de confiance. |
| `/interprète` | État de l'interprète : fournisseur, cache, nombre d'envois du journal (sans texte). |
| `/mode` | Mode de permission (lecture seule, confirmation, plan seul). |
| `/plan`, `/diff`, `/journal`, `/annuler` | Plan courant, diff en attente, journal rejouable, retour en arrière. |
| `/agents` | Équipe d'agents active et budgets (RFC-0010). |
| `/contexte` | Ce qu'Axiome « voit » : fichiers mentionnés, mémoire, taille. |
| `/compacter` | Résume l'historique pour libérer de la place, avec les décisions conservées. |
| `/effacer` (`/clear`) | Nouvelle conversation, même projet. |
| `/thème` | Choix du thème (fichier de palette). |
| `/aide`, `/quitter` | Aide et sortie. |

- **`@chemin`** : joint un fichier ou un dossier du dépôt à la demande ; complétion par préfixe, ordre déterministe, chemins hors du dépôt refusés (même règle que `_read_targets`). `@chemin:12-40` désigne des lignes.
- **`@symbole`** : désigne une fonction ou une classe connue du graphe de code.
- **`#`** en début de ligne : note durable ajoutée à la mémoire du projet (visible, modifiable, effaçable).
- **Raccourcis** : Maj+Tab (mode), Échap (interrompre), Échap Échap (retour en arrière), Ctrl+R (historique), Ctrl+L (redessiner), Ctrl+C (annuler la saisie, deux fois pour quitter), Maj+Entrée (nouvelle ligne).
- **Commandes définies par l'utilisateur** : un fichier par commande dans `.axiome/commandes/`, nom du fichier = nom de la commande, texte = consigne ; jamais d'exécution implicite.

Le menu, la complétion `@` et l'analyse des commandes sont des fonctions pures testées sans terminal (phase 1) ; `/connect` dépend de l'adaptateur de la phase 5.

## Thème et couleur

Seule la couleur diffère de l'assistant dont on reprend le modèle. Le thème est un **fichier de palette** (`~/.config/axiome/theme.toml` ou JSON) avec des rôles nommés : texte, texte atténué, accent, succès, avertissement, erreur, ajout, suppression, bordure, fond du bloc d'outil. Thème par défaut **neutre bleu-vert**, thèmes clair et sombre, `NO_COLOR` respecté, et jamais la couleur seule pour porter un sens (les statuts ont un libellé). Les couleurs sont vérifiées pour un contraste suffisant sur fond clair et sombre.

## Choix techniques

- **Aucune dépendance** : `curses` de la bibliothèque standard sur Linux et macOS. **Sous Windows**, `curses` est absent : repli sur le REPL actuel, avec les mêmes statuts, sans zone encadrée ni menus. Les bibliothèques d'interface (Textual, Rich, prompt_toolkit) sont écartées par ADR-0003 ; une adoption demanderait un ADR.
- **Séparer le rendu de l'état.** Un état de session immuable, une fonction pure `rendre(état, largeur, hauteur) -> lignes`, et une fine couche `curses` qui dessine ces lignes et lit les touches. Le rendu se teste sans terminal, par instantanés textuels déterministes.
- **Pas de flux de texte.** Axiome répond d'un bloc ; l'interface n'imite pas l'écriture progressive d'un LLM. Un affichage progressif ne sert que pour les sorties longues d'outils (tests).
- **Accessibilité** : jamais de couleur seule (les statuts ont un libellé), contraste suffisant sur fond clair et sombre, option `NO_COLOR`, mode texte simple pour les lecteurs d'écran.
- **Latence** : rendu en moins de 50 ms sur une session de 1 000 tours (mesuré), sinon fenêtre glissante.

## Mesure

Écrite avant le code, publiée telle quelle :

1. **Rendu** : instantanés de 15 situations (plan, diff vérifié, diff non vérifié, demande de permission, erreur, hors ligne, étroit, long historique), identiques d'une exécution à l'autre.
2. **Sécurité des actions** : aucune écriture ni commande à effet sans confirmation, mesuré sur un banc de 30 tâches scriptées ; zéro exception admise.
3. **Utilisabilité** : parcours scriptés dans un pseudo-terminal (saisie, flèches, annulation, redimensionnement), vérifiés de bout en bout.
4. **Performance** : temps de rendu par tour et mémoire, avec seuils.

Aucune mesure ne prétend comparer Axiome à un assistant à grand modèle de langage.

## Phases

1. **Rendu pur et instantanés** : état, `rendre`, banc de rendu. Sans `curses`.
2. **Couche `curses`** : touches, redimensionnement, repli Windows.
3. **Branchement agent** : plan, outils, confirmations, journal (dépend de RFC-0008 phase 1).
4. **Diff et application** : badge de vérification, application avec empreinte, annulation.
5. **Interprète** : indicateur d'état, `/connect`, `/model` et activation explicite (dépend de ADR-0013).
6. **Commandes et mentions** : menu `/`, complétion `@`, `#`, commandes utilisateur (analyse pure, testée dès la phase 1).

## Questions ouvertes

- Faut-il un mode **non interactif** avec le même flux en texte brut pour l'intégration continue et les scripts ? Proposition : oui, sortie JSON ligne par ligne.
- Faut-il accepter une bibliothèque d'interface par ADR pour Windows ? Proposition : non pour l'instant, le repli suffit.
- Souris : à ne pas gérer en première version.
- Faut-il une commande `/thème` pour changer de palette à chaud ? Proposition : oui, en phase 2.
