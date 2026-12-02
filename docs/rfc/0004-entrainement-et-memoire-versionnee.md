# RFC-0004 : Entraînement reproductible et mémoire versionnée

- **Statut** : En revue (demandée par le mainteneur le 2026-11-20 ; non acceptée)
- **Date** : 2026-11-20
- **Jalon** : à fixer par le mainteneur (aucun jalon de la feuille de route ne couvre encore l'entraînement de la mémoire)
- **Dépend de** : ADR-0006, ADR-0008, RFC-0001
- **Décision liée** : ADR-0010 (la mémoire livrée vit dans le dépôt, statut Proposé)

## Contexte

Axiome apprend déjà de deux façons : de ce qu'on lui dit en conversation, et de
Wikidata, à la demande (`Librarian`, ADR-0008). Tout cela s'écrit dans la base SQLite
**personnelle** de chaque utilisateur. Trois choses manquent :

- rien de ce qui est appris n'est versionné ni reproductible : deux installations
  n'ont pas la même mémoire, et un dépôt neuf démarre vide ;
- rien n'est évalué avant d'être livré : une connaissance apprise peut en masquer une
  autre (« pile » devenu une batterie au lieu de la structure de données) sans qu'aucun
  test ne l'attrape ;
- la mémoire d'Axiome ne peut pas vivre dans ce dépôt public tant qu'on ne distingue
  pas ce qui est **général** (les classes du vivant, les noms de métiers) de ce qui est
  **personnel** (le prénom, les recherches, les extraits de pages).

Le mainteneur demande un entraînement dans la discipline d'un laboratoire d'IA, et que
la mémoire d'Axiome soit dans ce dépôt.

## Ce que « entraîner » veut dire ici

**Il n'y a pas de descente de gradient.** Axiome n'a pas de réseau de neurones ;
ADR-0006 interdit tout modèle pré-entraîné et `models/` reste réservé aux futurs poids
(M2+). Ce qui s'entraîne ici est une **base de connaissances symbolique** : des faits,
des mots et des classes, avec leur provenance et leur statut épistémique.

Ce qui est repris d'un laboratoire, parce que c'est ce qui rend un entraînement
crédible, c'est la discipline, pas la technique :

| Pratique | Réalisation dans Axiome |
|---|---|
| Données d'entraînement versionnées | `training/curriculum/` (sujets épinglés par identifiant Wikidata) et `training/corpus/` (réponses enregistrées) |
| Jeu de test gelé avant l'entraînement | `evals/heldout3/FREEZE` : l'entraînement refuse de s'exécuter si l'empreinte du banc a changé |
| Reproductibilité | même commit, même mémoire, à l'octet : horloge fixe, corpus rejoué, tri partout |
| Évaluation avant/après | le même banc, mesuré sans puis avec la mémoire, publié tel quel |
| Porte de livraison | `suites` (138) et `heldout` (62) inchangés avec la mémoire chargée |
| Fiche modèle | `docs/model-cards/axiome-memory.md` : données, licences, taille, scores, limites |
| Artefact vérifié | `manifest.json` : empreinte SHA-256 par fichier, vérifiée avant tout chargement |

Ce que cette discipline **ne** garantit **pas** : que le comportement généralise à des
questions que personne n'a prévues. Voir « Mesure et honnêteté ».

## Objectif

1. Un **curriculum** déclaratif : une liste de sujets, chacun épinglé par son
   identifiant Wikidata et par les étiquettes attendues en français et en anglais.
2. Une **exécution déterministe** qui produit la mémoire à partir du curriculum et d'un
   corpus de réponses Wikidata enregistrées (CC0), sans réseau.
3. Une **mémoire livrée** dans `src/axiome/data/memory/`, vérifiée et chargée au
   démarrage du REPL, jamais par les bancs ni les tests (qui restent sans mémoire).
4. Un **entraînement à partir de ce qu'on a enseigné** : ce qu'un utilisateur dit à
   Axiome peut être relu (`export-taught`) puis ajouté au curriculum par le mainteneur,
   jamais copié automatiquement.

Contraintes héritées : stdlib seule (ADR-0003), aucun modèle pré-entraîné (ADR-0006),
déterminisme (ADR-0002), aucune dépendance d'exécution nouvelle.

## Non-objectifs

- Pas de réseau de neurones, pas de pondération apprise, pas d'embeddings.
- Pas d'apprentissage en ligne qui modifierait la mémoire livrée : elle est en lecture
  seule et chargée en **ajout** dans la base de l'utilisateur.
- Pas d'export de la base personnelle : prénom, historique de recherche et extraits de
  pages (Wikipédia est sous CC BY-SA) n'entrent jamais dans la mémoire livrée.
- Pas de promotion automatique de ce qu'un utilisateur enseigne : une affirmation
  d'utilisateur est une source LOW (statut NON VÉRIFIÉ) ; la relire reste un acte humain.

## Architecture

```text
training/
  curriculum/
    recipe.json       version, date d'entraînement fixée, profondeur de remontée
    topics.jsonl      un sujet par ligne : qid, étiquettes fr/en, noms ajoutés, classes visées
    teaching.jsonl    énoncés rejoués comme l'enseignant « axiome:curriculum » (vide en 0.1.0)
  corpus/
    wikidata.jsonl.gz réponses enregistrées, triées, octets reproductibles

src/axiome/training/
  curriculum.py   lecture stricte, empreinte du contenu
  corpus.py       corpus, rejeu (échoue sur une page absente), enregistrement patient
  run.py          une exécution d'entraînement, garde-fous, rapport
  taught.py       ce qu'un utilisateur a enseigné, à relire (base ouverte en lecture seule)
  candidates.py   candidats Wikidata pour choisir un identifiant à la lecture
  __main__.py     python -m axiome.training {train, check, candidates, export-taught}

src/axiome/knowledge/memory.py   export, écriture, vérification, chargement
src/axiome/data/memory/          manifest.json, sources/facts/words/meta.jsonl
```

### Une exécution

1. Le banc gelé est vérifié (`FREEZE`) : s'il a changé, l'entraînement s'arrête.
2. Un noyau en mémoire est créé avec une horloge fixe (`trained_at` de la recette).
3. Pour chaque sujet : l'élément doit porter les étiquettes attendues (sinon l'exécution
   **s'arrête**, elle ne choisit pas un autre sens du mot) ; ses classes sont apprises
   jusqu'à la profondeur de la recette ; les classes visées sont reliées par un chemin
   de sous-classes ; les noms supplémentaires du curriculum sont ajoutés.
4. Les énoncés de `teaching.jsonl` sont rejoués par une session dont la source est
   `axiome:curriculum` (fiabilité LOW, comme tout énoncé d'utilisateur).
5. L'export ne garde que les sources et les clés de métadonnées de la **liste blanche**
   (`wikidata:`, `axiome:curriculum`) et rejette toute ligne qui ressemble à une donnée
   personnelle (adresse électronique, suite d'au moins neuf chiffres).
6. **Porte de collision** : un mot appris dont la forme repliée désigne déjà un autre
   concept du lexique écrit à la main est abandonné, et listé dans le rapport.
7. Les fichiers sont écrits triés, avec `manifest.json` (empreintes, comptes de lignes,
   provenance : empreintes du curriculum, du corpus et des bancs gelés ; licences).

### Chargement

`Kernel.open` (REPL et ligne de commande) charge la mémoire livrée ; `Kernel.in_memory`
et le constructeur ne la chargent pas : les tests et les bancs mesurent le code seul,
sauf demande explicite (`python -m axiome.evaluation evals <banc> --memory shipped`).
Le chargement vérifie d'abord le manifeste, n'écrit qu'**en ajout**, n'écrase jamais une
valeur existante, et est idempotent (clé `memory_sha256`). `AXIOME_MEMORY=off` le
désactive ; `AXIOME_MEMORY_DIR` pointe vers une autre mémoire.

## Mesure et honnêteté

- `heldout3` est mesuré **sans mémoire** (21/49) avant tout entraînement, puis avec. Les
  deux chiffres sont publiés, qu'ils montent ou non, et le banc n'est jamais utilisé pour
  corriger quoi que ce soit.
- **Limite connue, à ne pas cacher** : le curriculum a été écrit par l'auteur du banc, qui
  en connaissait les sujets. Le gain sur les catégories `seen-*` mesure donc la
  **couverture** des sujets visés, pas la généralisation. Les catégories `seen-negative`
  et `unseen-honesty` sont les garde-fous : ajouter des connaissances ne doit ni produire
  un « oui » faux ni faire répondre « non » à ce que la base ne sait pas.
- Un banc réellement aveugle demande des questions que le mainteneur écrit **après** le
  gel, à sa manière (`heldout3-user`). Il est demandé, pas inventé.
- La porte de livraison est un test : si `suites` ou `heldout` bougent avec la mémoire
  chargée, la livraison est refusée.

## Vérification

| Propriété | Test prévu |
|---|---|
| Un curriculum cassé est refusé, son empreinte suit son contenu | `unit/test_training_corpus.py` |
| Corpus trié, octets reproductibles, rejeu qui échoue sur une page absente | `unit/test_training_corpus.py` |
| Une réponse réduite donne la même mémoire qu'une réponse complète | `unit/test_training.py` |
| Deux exécutions donnent la même mémoire, à l'octet | `unit/test_training.py` |
| Étiquettes inattendues : l'exécution s'arrête | `unit/test_training.py` |
| Un mot appris ne masque pas un mot écrit à la main | `unit/test_training.py` |
| Un banc modifié après son gel arrête l'entraînement | `unit/test_training.py` |
| Les énoncés rejoués ont la source `axiome:curriculum`, jamais `user` | `unit/test_training.py` |
| `export-taught` ne sort que ce qu'un utilisateur a enseigné | `unit/test_training_review.py` |
| La mémoire livrée est celle que produit l'entraînement (obsolescence) | `integration/test_memory_release.py` |
| `suites` 138/138 et `heldout` 62/62 inchangés avec la mémoire | `integration/test_memory_release.py` |
| Aucune donnée personnelle dans la mémoire livrée | `unit/test_memory.py`, `integration/test_memory_release.py` |

## Livraison

Branches empilées, un sujet chacune, des PR de moins de 400 lignes hors données et tests.

| Étape | Branche | Contenu |
|---|---|---|
| 1 | `test/heldout3-bench` | banc gelé et mesure sans mémoire (21/49) |
| 2 | `feat/memory-artifact` | format, export à liste blanche, vérification, chargement |
| 3 | `feat/training-corpus` | curriculum, corpus réduit à ce que lit le code, noms ajoutés |
| 4 | `feat/training-run` | exécution, garde-fous, commandes `train` et `check`, option `--memory` des bancs |
| 5 | `feat/training-review-tools` | `candidates` et `export-taught` |
| 6 | `feat/memory-v0.1` | la mémoire, la fiche modèle, la porte de livraison, les scores avant/après |

## Options écartées

- **Copier la base personnelle.** Elle contient le prénom, l'historique de recherche et
  des extraits de Wikipédia (CC BY-SA) ; elle n'est pas reproductible.
- **Un dépôt séparé ou Git LFS.** La mémoire tient en quelques centaines de ko de texte
  lisible et diffable ; le mainteneur la veut dans ce dépôt.
- **Charger la mémoire dans le constructeur du noyau.** Cela déplacerait les scores de
  tous les bancs sans qu'on le voie.
- **Interroger Wikidata à chaque entraînement.** Pas reproductible, et le service peut
  changer ou limiter le débit : le corpus enregistré règle les deux.
- **Choisir les sujets par leur nom.** « requin » trouve d'abord un nom de famille :
  chaque sujet est épinglé par identifiant et vérifié par ses étiquettes.

## Questions ouvertes

1. Combien de sujets pour une v0.1 ? Proposition : une trentaine, assez pour mesurer,
   assez petite pour être relue ligne à ligne.
2. Faut-il que `export-taught` produise aussi l'énoncé inverse (réfutation) quand un
   utilisateur a corrigé Axiome ? Position proposée : non dans un premier temps.
3. La taille du corpus enregistré (réponses brutes) justifie-t-elle de ne garder que les
   champs utilisés ? Position proposée : seulement avec un test d'équivalence de la
   mémoire produite.
