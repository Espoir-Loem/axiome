# Entraînement

Axiome n'a pas de réseau de neurones : il ne s'entraîne pas par descente de gradient
(ADR-0006). Ce qui s'entraîne ici est sa **mémoire de connaissances** : des classes, des
faits et des mots, avec leur provenance. La discipline est celle d'un laboratoire :
données versionnées, banc de test gelé avant l'entraînement, mesure avant/après, porte de
livraison, fiche modèle. Le plan et ses limites : [RFC-0004](../docs/rfc/0004-entrainement-et-memoire-versionnee.md) ;
la décision de garder la mémoire dans le dépôt : [ADR-0010](../docs/adr/0010-memoire-versionnee-dans-le-depot.md).

```text
training/
  curriculum/
    recipe.json       version, date d'entraînement fixée, profondeur de remontée
    topics.jsonl      un sujet par ligne : qid Wikidata, étiquettes fr/en attendues, noms, classes visées
    teaching.jsonl    énoncés rejoués comme source « axiome:curriculum » (vide en 0.1.0)
  corpus/
    wikidata.jsonl.gz réponses de Wikidata (CC0) réduites à ce que lit le code
```

La mémoire produite est dans [`src/axiome/data/memory/`](../src/axiome/data/memory/) ; sa
fiche est dans [`docs/model-cards/`](../docs/model-cards/).

## Commandes

```bash
make train          # régénère la mémoire depuis le curriculum et le corpus, sans réseau
make memory-check   # échoue si la mémoire livrée n'est pas ce que produit l'entraînement
make record         # complète le corpus depuis Wikidata (réseau, lent, poli), puis régénère

python -m axiome.training candidates "requin/fr/shark"   # trouver le bon identifiant, à la lecture
python -m axiome.training export-taught --db ~/.local/share/axiome/axiome.db
```

## Ajouter un sujet

1. `candidates` liste les éléments Wikidata d'un nom (le nom seul est ambigu : « requin »
   trouve d'abord un nom de famille). Choisir l'identifiant **en lisant**.
2. Ajouter une ligne à `topics.jsonl` avec ses étiquettes françaises et anglaises exactes :
   si l'élément ne les porte pas, l'entraînement s'arrête au lieu de choisir un autre sens.
3. `make record`, puis relire le diff de `src/axiome/data/memory/*.jsonl`.
4. `make check` : la porte de livraison (`suites` et `heldout` inchangés avec la mémoire)
   et le test d'obsolescence en font partie.

Ne jamais modifier un banc dont le dossier contient un fichier `FREEZE` : l'entraînement
refuse de s'exécuter si l'empreinte ne correspond plus.

## Ce que l'entraînement ne prend jamais

La base personnelle d'un utilisateur (prénom, recherches, extraits de pages) ne sort pas.
`export-taught` n'affiche que les faits `est un` qu'une personne a enseignés, à relire ;
c'est le mainteneur qui en copie dans `teaching.jsonl`, un énoncé à la fois.
