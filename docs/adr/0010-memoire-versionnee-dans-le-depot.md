# ADR-0010 : la mémoire livrée d'Axiome vit dans le dépôt

- **Statut** : Proposé
- **Date** : 2026-11-20

## Contexte
Ce qu'Axiome apprend (de Wikidata, de ce qu'on lui dit) s'écrit dans une base SQLite
personnelle. Un dépôt neuf démarre donc sans mémoire, et deux installations n'ont pas
la même. Le mainteneur veut que la mémoire d'Axiome soit dans ce dépôt.

Or la base personnelle ne peut pas y entrer : elle contient le prénom de l'utilisateur,
l'historique de ses recherches et des extraits de pages web, dont Wikipédia (CC BY-SA,
qu'on ne redistribue pas sous une autre licence). Le dépôt est public.

## Décision
1. **La mémoire livrée est un artefact distinct de la base personnelle.** Elle est
   dans `src/axiome/data/memory/` : `sources.jsonl`, `facts.jsonl`, `words.jsonl`,
   `meta.jsonl`, triés, et `manifest.json` (schéma, empreinte SHA-256 et nombre de
   lignes par fichier, empreinte globale, date d'entraînement fixée, provenance,
   licences).
2. **Liste blanche à l'export.** Seules les sources `wikidata:*` et `axiome:curriculum`
   et les clés de métadonnées `wikidata:`, `wikidata_concept:` et `gender:` sortent. Une
   ligne qui ressemble à une donnée personnelle (adresse électronique, suite d'au moins
   neuf chiffres) fait échouer l'export.
3. **Licences.** Les données de Wikidata sont CC0 ; le curriculum est sous la licence du
   dépôt (Apache-2.0). Aucun texte de page web n'entre dans la mémoire.
4. **Chargement vérifié, en ajout.** Le manifeste est vérifié avant tout chargement ; une
   empreinte qui ne correspond pas arrête le démarrage. Le chargement n'écrit qu'en
   ajout, n'écrase jamais une valeur existante, et ne s'applique qu'une fois par version
   (clé `memory_sha256`).
5. **Seul le point d'entrée utilisateur la charge.** `Kernel.open` (REPL, ligne de
   commande) la charge ; `Kernel.in_memory` et le constructeur, non. Les tests et les
   bancs mesurent donc le code seul. `AXIOME_MEMORY=off` la désactive,
   `AXIOME_MEMORY_DIR` en désigne une autre.
6. **Elle n'est produite que par l'entraînement** (`python -m axiome.training`, RFC-0004),
   à partir d'un curriculum et d'un corpus de réponses Wikidata enregistrées. Un test
   d'obsolescence échoue si la mémoire livrée diffère de ce que produit l'entraînement.
7. **Aucune dépendance d'exécution nouvelle** : `sqlite3`, `gzip`, `hashlib`, `json`.

## Options écartées
- **Copier la base personnelle.** Données personnelles, texte sous CC BY-SA, non
  reproductible.
- **Un dépôt séparé ou Git LFS.** La mémoire est du texte lisible et diffable, de
  quelques centaines de ko ; le mainteneur la veut ici.
- **Charger dans le constructeur du noyau.** Les scores de tous les bancs changeraient
  sans qu'on le voie.
- **Exporter sans liste blanche, puis filtrer.** Un filtre qui oublie une source laisse
  fuir ; une liste blanche qui oublie une source la laisse dehors.
- **Télécharger Wikidata à chaque démarrage.** Réseau obligatoire, résultat variable.

## Conséquences
- Un nouveau sujet = un changement du curriculum, du corpus enregistré et de la mémoire,
  relisible ligne à ligne dans la revue.
- Au premier démarrage après une mise à jour, le REPL ajoute les lignes de la mémoire
  livrée dans la base personnelle de l'utilisateur. Rien de ce qu'il a déjà appris n'est
  modifié.
- Ce que la mémoire sait est ce que le curriculum nomme : elle ne se généralise pas
  d'elle-même. Le mainteneur choisit les sujets.
- À surveiller : la taille du corpus enregistré, et les collisions entre mots appris et
  mots écrits à la main (la porte de collision les liste dans le rapport).
