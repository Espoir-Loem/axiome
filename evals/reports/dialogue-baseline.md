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
