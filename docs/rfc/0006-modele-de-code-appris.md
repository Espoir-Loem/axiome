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
4. **Déterminisme.** Graine fixe, pas de GPU non déterministe, poids versionnés et figés par SHA-256, inférence en NumPy (int8). L'entraînement et l'inférence utilisent **NumPy seul** et le moteur de tenseurs et d'autodifférentiation maison (ADR-0003, extra `axiome[neural]`) : ni PyTorch ni JAX.

## Mesure (fixée avant tout entraînement)

- Banc réservé neuf, jamais utilisé pour régler ni corriger : tâches de rejeu tirées de dépôts non vus, plus `heldout` de génération.
- Référence : score sans modèle (budget identique) puis avec le modèle ; ablation avec ordre aléatoire de graine fixe.
- Critères : taux de réussite à budget égal, nombre moyen d'essais, temps. Un modèle qui ne bat pas l'ordre actuel est écarté, et le résultat publié tel quel.

## Calcul : local d'abord, adaptation automatique (décision du mainteneur, 2026-12-03)

Axiome doit tourner sur la machine du mainteneur, sans GPU loué, et s'adapter seul à la puissance disponible. Conséquences :

- **Profil de capacité** : au démarrage, mesure déterministe de la RAM libre et du nombre de cœurs (lecture de `/proc`, pas de benchmark aléatoire). Le profil choisit la taille du modèle chargé (int8), la largeur du parallélisme et le budget de recherche. Un profil identique donne un comportement identique.
- **Échelle de modèles** : de 1 à quelques M de paramètres sur une petite machine, davantage si la RAM le permet. Le même code, les mêmes tests, des poids de tailles différentes.
- **Calcul exact d'abord** : le cœur du projet reste le calcul et le raisonnement mathématique (M5). Le modèle appris ne sert qu'à ordonner des candidats que le vérificateur exact tranche.
- **Entraînement local** : en NumPy, par petits lots, sur le jeu de données vérifié ; la RAM libre mesurée (environ 1 Go) borne la taille. Aucune dépense externe.

## Hors périmètre

Génération libre de code long, autres langages (ADR-0011), tout modèle pré-entraîné.

## Questions ouvertes

1. Seuils exacts du profil de capacité (RAM, cœurs) et tailles de modèle associées.
2. Liste des dépôts de corpus et leur licence, à valider un à un.
3. Format du jeu de données versionné (taille, hébergement) : voir RFC-0004.
