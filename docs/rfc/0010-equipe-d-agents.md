# RFC-0010 : Équipe d'agents spécialisés avec superviseur pour le développement

- **Statut** : Proposée
- **Date** : 2026-12-03
- **Jalon** : M8 (proposé)
- **Dépend de** : RFC-0008 (agent, permissions, journal), RFC-0007 (contexte), ADR-0013 (interprète), ADR-0009 (une branche par sujet)

## Contexte

Le mainteneur veut qu'Axiome travaille comme une équipe : des agents spécialisés, chacun le meilleur de son domaine, pouvant eux-mêmes déléguer à des sous-agents ; une branche par fonctionnalité ; du travail de qualité (TDD, SOLID) et de recherche ; une économie de jetons ; des scripts pour les tâches répétitives ; un superviseur qui vérifie en continu et renvoie du travail ; et un agent polyvalent qui tient tous les rôles pour les petites tâches.

Axiome a déjà une équipe de **raisonnement** (`team/` : analyste, planificateur, vérificateur, chercheur, rédacteur, relecteur), mais pas d'équipe de **développement**. RFC-0008 fournit l'exécutant (tâches, outils, permissions, journal). Cette RFC organise plusieurs exécutants.

## Ce que « meilleur de son domaine » veut dire

Les agents d'Axiome sont des **modules déterministes avec une liste de contrôle explicite**, pas des modèles de langage. Un agent est « le meilleur » s'il est **le plus vérifiable** dans son domaine : il ne sort que ce qu'il peut justifier par une règle, un test ou une source. Quand une étape demande de la compréhension libre ou de l'écriture non standard, elle passe par l'interprète optionnel (ADR-0013), et le résultat reste soumis aux tests. On ne prétend pas que ces agents égalent un grand modèle de langage.

## Les rôles

| Agent | Responsabilité | Sort |
|---|---|---|
| **Superviseur** | découpe, délègue, vérifie chaque livrable, renvoie le travail, décide de fusionner ou non | le plan, les verdicts, le journal |
| **Architecte** | décompose une demande en tâches à critères vérifiables ; propose la structure (SOLID) | un plan de tâches, un ADR ou une RFC si le sujet est structurant |
| **Chercheur** | trouve les sources, les exemples, l'état de l'art, avec statut et source | une note sourcée |
| **Testeur** (TDD) | écrit les tests **avant** le code, à partir des critères ; refuse un code sans test | des tests rouges |
| **Constructeur** | écrit le plus petit code qui fait passer les tests rouges (squelettes, bibliothèque, mutation) | un patch |
| **Relecteur** | revue déterministe du diff : style, complexité, SOLID, sécurité, mesures | une liste de constats |
| **Sécurité** | `make gate` : semgrep, pip-audit, secrets, droits | un verdict |
| **Scripteur** | repère une tâche répétitive et écrit un script (outil) pour l'automatiser, avec ses tests | un script versionné |
| **Documentaliste** | met à jour documentation, CHANGELOG, mémoires | un patch de documentation |
| **Polyvalent** | tient seul tous les rôles pour une tâche courte ; passe en mode équipe dès qu'un critère de taille est dépassé | selon la tâche |

Un agent peut avoir des **sous-agents** (par exemple le Constructeur lance un sous-agent par candidat de mutation, déjà fait avec le parallélisme déterministe). Profondeur maximale de délégation : 2, bornée par le profil de capacité de la machine.

## Une branche par fonctionnalité

- Chaque tâche de fonctionnalité obtient **sa branche et son dossier de travail isolé** (`git worktree`), nommés d'après la tâche (`feat/…`, `fix/…`). Deux agents n'écrivent jamais dans le même dossier.
- Les agents d'une même fonctionnalité travaillent **séquentiellement** sur cette branche (tests, code, revue). Plusieurs fonctionnalités avancent **en parallèle**, dans la limite du nombre de dossiers que la mémoire permet.
- Le Superviseur vérifie la taille de chaque branche contre la règle des 400 lignes, et scinde la tâche si elle est dépassée.
- **Aucun agent ne pousse ni ne fusionne.** Le Superviseur prépare le commit et la description de PR ; l'utilisateur pousse. Les permissions de la RFC-0008 s'appliquent à tous, `git push` reste toujours refusé.

## Boucle de travail

```
Superviseur → Architecte : plan de tâches avec critères
 pour chaque tâche (une branche) :
   Chercheur  → note sourcée                        (si nécessaire)
   Testeur    → tests rouges                        [Superviseur vérifie : rouges pour la bonne raison]
   Constructeur → code minimal                      [Superviseur vérifie : tests verts, aucun test modifié]
   Relecteur  → constats                            [Superviseur : corriger ou justifier chaque constat]
   Sécurité   → gate                                [Superviseur : vert ou renvoi]
   Documentaliste → docs et mémoires
 Superviseur → commit préparé, résumé honnête, PR proposée à l'utilisateur
```

**Vérification en temps réel** : le Superviseur contrôle chaque livrable **à son dépôt**, pas à la fin : les tests tournent dans le bac à sable (cache par empreinte, donc instantanés si rien n'a changé), le diff est comparé à la tâche, la taille et le périmètre sont mesurés. Un livrable refusé revient à son auteur avec le motif exact ; **trois renvois au plus** par tâche, puis la tâche est signalée à l'utilisateur avec ce qui a été essayé.

**Garde-fous du TDD** : le Constructeur ne peut pas modifier un test écrit par le Testeur ; le Superviseur refuse un test supprimé, désactivé ou affaibli (assertion retirée, valeur attendue changée).

## Économie de jetons et de calcul

Les « jetons » ne comptent que lorsqu'un interprète externe est actif. Règles :
- **Chaque agent reçoit un budget** (appels à l'interprète, secondes de bac à sable, octets de contexte), fixé par le Superviseur selon la tâche ; un dépassement arrête l'agent et prévient le Superviseur.
- **L'interprète n'est appelé que pour ce qui l'exige** : comprendre une consigne libre, proposer une édition non standard. Les contrôles, les mesures, la revue et les tests sont déterministes et sans appel externe.
- **Les contextes sont minimaux** : un agent ne reçoit que les fichiers de sa tâche (index du code, `--analyze`), jamais le dépôt entier.
- **Le Scripteur** remplace une action répétée trois fois par un script testé, enregistré dans `scripts/` ; ensuite, l'action coûte zéro appel.
- **Les résultats sont mis en cache** par empreinte (bac à sable, directives de l'interprète, recherches) : refaire la même demande ne coûte rien.

## Qualité et recherche

- TDD imposé par la boucle ci-dessus ; SOLID contrôlé par le Relecteur (règles nommées : responsabilité unique mesurée par complexité et cohésion, dépendances par abstraction, pas de classe divine, interfaces étroites).
- Le Chercheur n'invente rien : une affirmation sans source est marquée `NON VÉRIFIÉ` et ne justifie aucune décision.
- Toute décision structurante produit un ADR ; tout module majeur, une RFC.

## Mode polyvalent

Une tâche courte (un fichier, moins de 50 lignes, critères évidents) est traitée par **un seul agent polyvalent** qui enchaîne les rôles dans le même ordre (tests, code, relecture, gate) sans délégation, avec le même Superviseur en contrôle. Le seuil est mesuré : s'il est dépassé en cours de route, la tâche passe en mode équipe.

## Limites assumées

- Sur une machine à mémoire limitée, la parallélisation se réduit d'elle-même (profil de capacité) ; l'équipe peut fonctionner presque séquentiellement.
- Les agents déterministes n'écrivent pas de code nouveau long : sans interprète, le Constructeur est limité à la bibliothèque, aux squelettes et aux mutations.
- Une équipe n'améliore pas la compréhension d'une consigne ; c'est le rôle de l'interprète.

## Mesure

Écrite avant le code, chiffres publiés tels quels :
1. **Banc de tâches de développement** (30, dont des tâches impossibles qu'Axiome doit refuser) : taux de tâches terminées avec tests verts et gate vert, et taux de refus honnête des tâches hors de portée.
2. **Vérification** : un livrable volontairement défectueux (test supprimé, assertion affaiblie, patch hors périmètre, secret ajouté) doit être refusé dans 100 % des cas du banc.
3. **Isolation** : deux fonctionnalités en parallèle ne modifient jamais le même fichier ni la même branche.
4. **Économie** : nombre d'appels à l'interprète et temps par tâche, avec et sans cache, avec et sans scripts.
5. **Déterminisme** : même demande, mêmes tâches, mêmes patchs, hors interprète.

## Phases

1. **Protocole** : tâche, livrable, verdict, renvoi, budget ; journal commun (étend la RFC-0008).
2. **Superviseur** et contrôles de livrables (tests, périmètre, taille, tests affaiblis).
3. **Testeur et Constructeur** sur la boucle TDD, avec la bibliothèque et les squelettes.
4. **Relecteur, Sécurité, Documentaliste** branchés sur l'existant (`review`, `make gate`).
5. **Branches et dossiers de travail** par fonctionnalité, mode parallèle borné.
6. **Scripteur** et mode polyvalent.
7. **Branchement de l'interprète** (ADR-0013) pour les étapes de compréhension et de proposition.

## Questions ouvertes

- Faut-il que le Superviseur puisse **préparer** une PR (titre, description, découpage) automatiquement ? Proposition : oui, sans jamais la créer.
- Quelle profondeur de sous-agents est utile avant que la coordination ne coûte plus que le gain ? À mesurer.
- Les agents peuvent-ils partager un cache de recherche entre fonctionnalités ? Proposition : oui, en lecture seule, indexé par empreinte.
