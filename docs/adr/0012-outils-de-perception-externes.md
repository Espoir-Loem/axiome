# ADR-0012 : Outils de perception externes et optionnels

- **Statut** : Proposé
- **Date** : 2026-12-03

## Contexte
ADR-0006 interdit tout modèle pré-entraîné dans Axiome. Comprendre une image, un son ou une vidéo demande pourtant des modèles appris que la machine cible ne peut pas entraîner de zéro. Le mainteneur a décidé le 2026-12-03 que de tels outils peuvent être appelés comme outils externes optionnels (RFC-0008).

## Décision
- Axiome n'embarque **aucun modèle** et n'ajoute **aucune dépendance d'exécution** : la perception passe par des programmes externes que l'utilisateur installe lui-même (par exemple OCR, reconnaissance vocale locale, extraction de PDF), appelés par le protocole d'outils de la RFC-0008.
- Chaque outil est déclaré avec son nom, sa licence, ses permissions et son mode d'échec. Sans l'outil, Axiome le dit et continue sans perception.
- La sortie d'un outil de perception est une **observation** de statut `NON VÉRIFIÉ` ou `PLAUSIBLE` avec sa source ; elle n'entre jamais dans la base de faits comme fait prouvé sans recoupement.
- ADR-0006 reste vrai pour le noyau : tout ce qu'Axiome raisonne et génère vient de zéro.
- Aucun outil n'est appelé sans confirmation de l'utilisateur la première fois (permissions de la RFC-0008).

## Options écartées
- **Embarquer des modèles de reconnaissance.** Contraire à ADR-0006 et à la frugalité.
- **Entraîner des modèles de vision et de parole de zéro.** Hors de portée de la machine cible.
- **Aucune perception.** Écarté par le mainteneur.

## Conséquences
- (+) Images, sons et PDF scannés deviennent lisibles sans toucher au noyau.
- (−) La qualité dépend de l'outil installé, et ses résultats ne sont pas déterministes d'une version à l'autre : ils sont donc journalisés avec la version de l'outil.
- (−) Une licence à vérifier par outil, liste tenue dans la documentation.
