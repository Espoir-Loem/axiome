# Banc de conversations : mesure initiale (avant RFC-0007)

Commit mesuré : `9a9af52` (bancs et harnais en place, aucun état de dialogue).
Mode : hors ligne, sans recherche (`researcher=None`, comme `--offline`), heure fixée.

```
PYTHONPATH=src python -m axiome.evaluation evals dialogue_work
PYTHONPATH=src python -m axiome.evaluation evals dialogue_heldout
```

| Banc | Conversations réussies | Tours réussis |
|---|---|---|
| `dialogue_work` (25 conversations, 112 tours) | 0/25 (0 %) | 43/112 (38 %) |
| `dialogue_heldout` (25 conversations, 110 tours) | 0/25 (0 %) | 51/110 (46 %) |

Une conversation ne compte que si tous ses tours passent. Les tours déjà réussis sont les
questions simples d'ouverture ; aucun tour qui dépend d'un référent, d'une consigne ou de
l'état n'est compris.

Bancs existants au même commit : `suites` 138/138, `heldout` 62/62. Les bancs `heldout2` et
`heldout3` n'existent pas sur cette branche et n'ont pas pu être exécutés.

Limite : les deux bancs ont été écrits par le même builder que celui qui implémente les
corrections. Le banc réservé n'a pas été consulté pendant les corrections.

## Mesure finale (après RFC-0007)

Commit mesuré : `c84be9d`. Mêmes commandes, mode hors ligne.

| Banc | Conversations réussies | Tours réussis | Avant |
|---|---|---|---|
| `dialogue_work` | 25/25 (100 %) | 112/112 | 0/25 (43/112 tours) |
| `dialogue_heldout` (mesuré **une seule fois**, chiffre publié tel quel) | **22/25 (88 %)** | **106/110 (96 %)** | 0/25 (51/110 tours) |

Bancs existants : `suites` 138/138, `heldout` 62/62 (aucune régression).

Le banc réservé n'a pas été ouvert pendant les corrections. Deux de ses attentes sont des
erreurs d'écriture repérées avant la mesure, non corrigées pour ne pas toucher au banc : `dlg-h-10`
attend un ordre « décroissant » qui est l'ordre d'affichage inversé, alors que le tri
alphabétique décroissant donne chien, chat, baleine ; `dlg-h-15` fait désigner par « l'autre »
le sujet déjà nommé par la réponse précédente, alors que « l'autre » est le second. Elles échouent très probablement pour cette raison (non vérifié : le rapport détaillé du banc réservé n'a pas été lu), ce que
les catégories `refine` 2/3 et `referents` 7/9 laissent penser. Le troisième échec n'a pas été examiné : le banc réservé est
consommé et un nouveau banc devra être écrit pour la suite. Les deux bancs ont été écrits par
le builder qui a aussi implémenté les corrections.
