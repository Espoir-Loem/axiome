# RFC-0006 : Modèle de code appris de zéro, proposé puis vérifié par les tests

- **Statut** : En revue
- **Date** : 2026-12-03
- **Jalon** : M4 / M7.10 (proposé)
- **Dépend de** : RFC-0003 (squelettes), RFC-0004 (entraînement), ADR-0006

## Contexte

Le but du mainteneur est qu'Axiome écrive du code de qualité proche des grands assistants. Le banc par rejeu est à 0/3 : les vrais correctifs demandent d'**ajouter** du code, ce que la recherche par mutations ne fait pas, et un catalogue de squelettes (RFC-0003) ne couvrira qu'une petite part des cas.

Contraintes mesurées le 2026-12-03 : 6 cœurs, 6 Go de RAM (environ 1 Go libre), aucun GPU, NumPy absent du venv. ADR-0006 interdit tout modèle pré-entraîné, pas l'entraînement de zéro.

## Ce qui n'est pas réaliste

Égaler un modèle de pointe est hors de portée : cela demande des milliards de paramètres, des milliers de milliards de jetons et des mois de GPU. Aucune astuce d'ingénierie ne comble cet écart. Le présent texte ne promet pas ce niveau.

## Proposition : proposer, puis vérifier

Un petit modèle (5 à 30 M de paramètres, entraîné de zéro) **propose** des éditions de code ; le bac à sable et les tests **décident**. Le modèle ne produit jamais de réponse non vérifiée : un patch n'est accepté que si les tests passent (comme aujourd'hui).

1. **Données vérifiables, sans modèle externe.** Corpus de code sous licence permissive (bibliothèque standard Python sous licence PSF, dépôts du mainteneur, paquets MIT/BSD choisis un à un et listés avec leur licence). Paires « code cassé → code correct » fabriquées par mutation inverse de code dont les tests passent ; chaque paire est contrôlée par le bac à sable avant d'entrer dans le jeu d'entraînement.
2. **Tâche étroite d'abord.** Classer ou proposer des éditions locales (quelle ligne, quel opérateur, quel identifiant, quelle insertion) plutôt que générer librement du texte. Le modèle remplace l'ordre arbitraire des candidats de `generate.py` par un ordre appris : même vérification, bien moins d'essais.
3. **Auto-amélioration contrôlée.** Chaque patch vérifié par les tests devient une nouvelle paire d'entraînement. Aucune donnée n'est jamais générée par un autre modèle.
4. **Déterminisme.** Graine fixe, pas de GPU non déterministe, poids versionnés et figés par SHA-256, inférence en NumPy (int8). L'entraînement a le droit d'utiliser un outil de développement hors dépendances d'exécution (voir ADR à écrire).

## Mesure (fixée avant tout entraînement)

- Banc réservé neuf, jamais utilisé pour régler ni corriger : tâches de rejeu tirées de dépôts non vus, plus `heldout` de génération.
- Référence : score sans modèle (budget identique) puis avec le modèle ; ablation avec ordre aléatoire de graine fixe.
- Critères : taux de réussite à budget égal, nombre moyen d'essais, temps. Un modèle qui ne bat pas l'ordre actuel est écarté, et le résultat publié tel quel.

## Calcul : décision du mainteneur

| Option | Coût | Limite |
|---|---|---|
| CPU local | 0 | Modèles de 1 à 5 M de paramètres, RAM très juste |
| GPU loué à l'heure | à budgéter | 30 M à quelques centaines de M de paramètres, entraînement reproductible |

Le choix détermine la taille du modèle. L'ADR de dépendances d'entraînement (PyTorch ou JAX, hors exécution) reste à écrire avant tout code.

## Hors périmètre

Génération libre de code long, autres langages (ADR-0011), tout modèle pré-entraîné.

## Questions ouvertes

1. Budget de calcul accepté (CPU seul ou GPU loué) ?
2. Liste des dépôts de corpus et leur licence, à valider un à un.
3. Format du jeu de données versionné (taille, hébergement) : voir RFC-0004.
