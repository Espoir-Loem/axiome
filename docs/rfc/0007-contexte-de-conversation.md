# RFC-0007 : Contexte de conversation du premier au N-ième tour

- **Statut** : Acceptée (2026-12-03, par le mainteneur)
- **Date** : 2026-12-03
- **Jalon** : M3.x (proposé)
- **Dépend de** : ADR-0007 (assistant conversationnel), RFC-0003 (code)

## Contexte

Un assistant généraliste garde tout l'échange dans sa fenêtre de contexte : il résout « lequel », « le deuxième », « comme avant », reprend une consigne donnée trois tours plus tôt, raffine un résultat (« en décroissant », « ajoute des tests »), pose une question quand la demande est ambiguë et résume l'échange.

Mesure du 2026-12-03 (hors ligne) : après « qu'est-ce qu'un quicksort ? » puis « et le tri fusion ? » (réussis), « lequel est le plus rapide ? » donne « Je n'ai pas compris la demande », « pourquoi ? » donne « Pourquoi quoi ? » et « et avant ça ? » n'est pas compris. Le contexte actuel couvre les formes prévues et la seule dernière question.

## Proposition : un état de dialogue explicite et déterministe

Pas de fenêtre opaque : un **état structuré**, inspectable, mis à jour à chaque tour.

1. **Pile de sujets** (entités citées, avec leur classe et le tour d'apparition) : résout « lequel », « le premier/le dernier », « celui-là », « avant ça », « ce dont on parlait ».
2. **Dernière production** (réponse, code, calcul) avec son identifiant : cible des raffinements (« fais-la décroissante », « ajoute des tests », « explique la ligne 3 », « plus court »).
3. **Consignes persistantes** (niveau, langue, « réponds court », prénom) avec leur durée de vie ; une consigne peut être levée par l'utilisateur.
4. **Questions en attente** posées par Axiome et réponses courtes qui s'y rattachent.
5. **Résumé** déterministe de l'échange (« on a parlé de X, Y, Z ; tu as demandé… »), sur demande.
6. **Ambiguïté** : quand plusieurs référents sont possibles, Axiome pose une question précise au lieu de deviner.

Tout est réversible et rejouable : l'état est une fonction du texte des tours (même conversation → même état → mêmes réponses).

## Mesure (écrite avant le code)

Banc réservé de conversations à plusieurs tours (3 à 12), rédigées à l'avance, avec pour chaque tour l'attente (référent résolu, raffinement appliqué, question de précision). Mesure unique avant correction, publiée telle quelle ; les cas qui servent à corriger quittent le banc réservé. Les échecs ci-dessus ouvrent le banc.

## Limites assumées

Pas de compréhension du langage libre : les références sont résolues par règles et par l'état. Un tour hors des formes prévues reçoit une réponse honnête, jamais une invention.

## Questions ouvertes

1. Durée de vie par défaut des consignes persistantes.
2. Taille maximale de la pile de sujets (par défaut 12).
3. Conservation de l'état entre sessions (base `--db`) : par défaut non.
