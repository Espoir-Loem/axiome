# ADR-0011 : Tree-sitter en dépendance optionnelle pour l'analyse multi-langages

- **Statut** : Proposé
- **Date** : 2026-12-03

## Contexte
Les outils de code (M7) lisent uniquement le Python, avec le module `ast` de la bibliothèque standard. Pour comprendre un projet qui mélange plusieurs langages (TypeScript, Rust, Go, HTML/CSS), il faut un analyseur syntaxique par langage. ADR-0003 interdit toute dépendance d'exécution nouvelle sans ADR. Le noyau reste donc à zéro dépendance.

## Décision
Ajouter `tree-sitter` et ses grammaires comme **extra optionnel** (`pip install axiome[code-multilang]`), jamais comme dépendance obligatoire.

- Sans l'extra, Axiome se comporte comme aujourd'hui : Python seul, et il signale qu'un fichier d'un autre langage n'est pas analysé.
- Avec l'extra, un adaptateur transforme l'arbre syntaxique en mêmes faits Datalog (`defines`, `calls`, `imports`) que ceux du module Python. Le reste de la chaîne (index, analyse, revue, génération) ne change pas.
- Les versions de `tree-sitter` et de chaque grammaire sont épinglées exactement, et le test de déterminisme est étendu à ces fichiers.
- `semgrep` et `ast-grep` restent des **outils de développement** hors du dépôt. Ils ne deviennent pas des capacités d'exécution.

## Options écartées
- **Dépendance obligatoire.** Elle casse ADR-0003 et exclut les machines sans compilateur ni roue précompilée.
- **Écrire un parseur maison par langage.** Coût énorme pour une qualité inférieure, hors de portée d'un projet à zéro modèle pré-entraîné.
- **Intégrer semgrep.** Dépendance lourde (centaines de paquets) et règles externes non déterministes d'une version à l'autre.

## Conséquences
- (+) Compréhension de projets multi-langages, étape nécessaire pour se comparer aux assistants généralistes.
- (+) Le noyau et la CI par défaut restent à zéro dépendance.
- (−) Deux chemins de code à tester (avec et sans l'extra) et une job CI supplémentaire.
- (−) Les roues précompilées dépendent de la plateforme : il faut vérifier Linux, macOS et Windows avant d'accepter.
