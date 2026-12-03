# ADR-0013 : Interprète de consignes optionnel

- **Statut** : Proposé
- **Date** : 2026-12-03

## Contexte
Les intentions d'Axiome sont des motifs écrits à la main : toute formulation hors liste échoue, et une autre langue aussi. Le mainteneur attend que les consignes soient comprises quelle que soit la formulation, comme le fait un LLM. Un petit modèle appris de zéro (ADR-0006, ADR-0003) améliorera les formulations proches de ce qu'Axiome sait faire, sans lever cette limite. Le mainteneur a décidé le 2026-12-03 d'étudier un interprète externe optionnel.

## Décision
- Une interface unique **`Interpreter`** transforme une phrase libre en **directive structurée** : intention, paramètres, langue détectée, confiance. Rien d'autre ne sort de l'interprète.
- Implémentations, toutes facultatives sauf la première :
  1. **règles locales** : le comportement actuel, déterministe, toujours disponible ;
  2. **API d'un fournisseur** (clé de l'utilisateur) ;
  3. **programme externe en ligne de commande** (par exemple un agent de code local ou un modèle local), appelé comme outil de la RFC-0008.
- **Axiome exécute et vérifie, l'interprète ne fait que traduire.** La directive est validée contre un schéma fermé ; toute intention inconnue est refusée. Le code et les réponses restent produits par la bibliothèque vérifiée, la recherche par mutation et le bac à sable ; un résultat proposé par un LLM n'est gardé que si les tests l'acceptent.
- **Aucune dépendance d'exécution ajoutée** : les clients utilisent la bibliothèque standard ou un programme externe installé par l'utilisateur.
- **Rien n'est envoyé sans accord explicite** de l'utilisateur à l'activation. Par défaut, seule l'implémentation locale est active. Le texte envoyé est limité à la phrase de l'utilisateur ; du code ou des fichiers ne sont envoyés que sur demande expresse, et chaque envoi est journalisé (fournisseur, empreinte, taille).
- **Déterminisme** : la directive obtenue est mise en cache par empreinte de la phrase, de la langue et de la version de l'interprète. Le même énoncé donne donc la même directive ensuite. Les sorties de l'interprète portent le statut `NON VÉRIFIÉ` tant que la vérification d'Axiome n'a pas conclu.
- **Repli** : sans interprète ou en cas d'échec, Axiome retombe sur les règles locales et le dit.

## Options écartées
- **Étendre les listes de motifs.** Ne généralise pas ; chaque ajout est un bricolage mesuré sur ses propres exemples.
- **Un LLM qui décide de tout.** Perd la vérification, le déterminisme et le fonctionnement hors ligne.
- **Embarquer un modèle pré-entraîné.** Contraire à ADR-0006.
- **Aucun interprète.** Laisse la compréhension plafonnée par les règles.

## Conséquences
- (+) Toute langue et toute formulation deviennent possibles quand un interprète est configuré.
- (+) La fiabilité reste celle d'Axiome : la directive est contrainte par un schéma et les actions sont vérifiées.
- (−) Les envois sortent de la machine avec une API : confidentialité et coût à la charge de l'utilisateur, d'où l'activation explicite.
- (−) L'interprétation d'un LLM varie d'une version à l'autre : cache et version enregistrés.
- (−) Un interprète en ligne de commande lancé de façon automatique peut être limité par les conditions du fournisseur : à vérifier avant d'écrire l'adaptateur.

## Mesure
Un banc de formulations réservées, dans plusieurs langues, écrit avant le code : taux d'intentions correctes pour les règles locales seules, puis avec chaque interprète. Les chiffres sont publiés tels quels, y compris les échecs.
