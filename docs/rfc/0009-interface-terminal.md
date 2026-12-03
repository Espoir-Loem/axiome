# RFC-0009 : Interface de terminal (TUI) d'Axiome pour le travail de développement

- **Statut** : Proposée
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

## Disposition

```
┌ axiome ─ projet: axiome ─ branche: develop ─ mode: lecture seule ─ interprète: règles locales ─ hors ligne ┐
│ Conversation                                       │ Plan                                                   │
│                                                    │  1. [✓] lancer les tests de test_total.py              │
│ toi    la somme d'une liste de nombres             │  2. [✓] proposer une fonction (bibliothèque)           │
│ axiome Je propose `sum_list`. VÉRIFIÉ              │  3. [▶] vérifier dans le bac à sable                   │
│        216 tests passés, 1,4 s, empreinte 9f3a…    │  4. [ ] écrire le fichier         demande ⏎ pour valider │
│                                                    │ Outils                                                 │
│ toi    écris-la dans total.py                      │  shell (bac à sable)   lecture seule        3 appels   │
│ axiome Je dois écrire total.py. Valider ? [o/n]    │  fichiers              écriture demandée    0 appel    │
├────────────────────────────────────────────────────┴────────────────────────────────────────────────────────┤
│ Modification proposée : total.py                                                         [VÉRIFIÉ 216/216]  │
│ + def sum_list(items):                                                                                       │
│ +     total = 0                                                                                              │
│ +     for item in items: total += item                                                                       │
│ +     return total                                                                                           │
├──────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ > _                                                  ⏎ envoyer · Tab panneau · F1 aide · Ctrl+R historique  │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Conversation** : les tours, avec le statut de chaque réponse et les sources numérotées.
- **Plan** : les tâches de la RFC-0008, avec leur état. Le plan est affiché avant l'exécution et chaque étape à effet (écriture, réseau, commande hors liste blanche) attend une confirmation.
- **Outils** : le journal des appels, les permissions et le mode actuel.
- **Modifications** : un diff avec son badge de vérification. `a` applique (re-vérifie l'empreinte du fichier avant d'écrire), `r` rejette, `e` demande une autre proposition. `git push` n'a aucune touche : il reste refusé.
- **Barre d'état** : projet, branche, mode, interprète, réseau, mémoire utilisée par le bac à sable.
- **Étroit** (moins de 100 colonnes) : les panneaux deviennent des onglets (`Tab`).

## Interactions

- Commandes en `:` conservées (`:help`, `:fix`, `:gate`), plus `/plan`, `/diff`, `/journal`, `/annuler`.
- **Correction de contexte** : « je voulais dire X » rejoue la tâche concernée ; le journal montre la correction.
- **Annuler** : revient à l'état d'avant la dernière action, via le journal (aucun fichier modifié sans validation, donc l'annulation est un retour du bac à sable ou d'un patch non appliqué).
- **Historique** de saisie persistant, flèches haut et bas, recherche inversée.
- Langue de l'interface : français et anglais, comme les messages actuels.

## Choix techniques

- **Aucune dépendance** : `curses` de la bibliothèque standard sur Linux et macOS. **Sous Windows**, `curses` est absent : repli sur le REPL actuel, avec les mêmes statuts, sans panneaux. Les bibliothèques d'interface (Textual, Rich, prompt_toolkit) sont écartées par ADR-0003 ; une adoption demanderait un ADR.
- **Séparer le rendu de l'état.** Un état de session immuable, une fonction pure `rendre(état, largeur, hauteur) -> lignes`, et une fine couche `curses` qui dessine ces lignes et lit les touches. Le rendu se teste sans terminal, par instantanés textuels déterministes.
- **Pas de flux de texte.** Axiome répond d'un bloc ; l'interface n'imite pas l'écriture progressive d'un LLM. Un affichage progressif ne sert que pour les sorties longues d'outils (tests).
- **Accessibilité** : jamais de couleur seule (les statuts ont un libellé), contraste suffisant sur fond clair et sombre, option `NO_COLOR`, mode sans panneaux pour les lecteurs d'écran.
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
5. **Interprète** : indicateur d'état et activation explicite (dépend de ADR-0013).

## Questions ouvertes

- Faut-il un mode **non interactif** avec les mêmes panneaux en texte brut pour l'intégration continue et les scripts ? Proposition : oui, sortie JSON ligne par ligne.
- Faut-il accepter une bibliothèque d'interface par ADR pour Windows ? Proposition : non pour l'instant, le repli suffit.
- Souris : à ne pas gérer en première version.
