# Journal des modifications

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Versions : [SemVer](https://semver.org/lang/fr/).

## [Non publié]
### Corrigé (REPL : fautes de frappe, flèches, capacités)
- **Fautes de frappe sur les mots sociaux** : dans un message de trois mots au plus, un mot d'au moins quatre lettres, inconnu du lexique et proche (une faute, deux à partir de six lettres) d'une salutation, d'un remerciement ou d'un au revoir est corrigé avant toute recherche (`heloo` donne « Bonjour, Espoir. », `mrci`, `bonjuor`, `thankss`). Les mots courts de trois lettres ne sont jamais corrigés (« byte » n'est pas « bye »). Les mots (`social_words`) sont déclarés dans `intents.json`.
- **Mot unique inconnu, très court** (cinq lettres au plus, sans majuscule, jamais rencontré) : Axiome ne cherche plus directement sur le web quand une recherche est possible. Il propose « Tu voulais dire X ? » si un mot connu est proche, sinon demande « Je ne connais pas « x ». Tu veux que je le cherche sur le web ? ». Un « oui » confirme. Les vrais concepts (mots plus longs, noms propres en majuscule) gardent leur comportement.
- **REPL** : historique et édition de ligne (flèches, Ctrl-A/E) par le module `readline` de la bibliothèque standard, seulement quand l'entrée est un terminal et que le module existe. Historique dans le répertoire de données XDG d'Axiome (`axiome/history`), borné à 1000 lignes, désactivable par `AXIOME_NO_HISTORY=1`. Toute séquence d'échappement ANSI restante est retirée avant l'analyse : une flèche n'est plus lue comme du texte (« Ton message semble incomplet » disparaît).
- **Questions sur les capacités** : « est-ce que tu sais coder », « sais-tu coder ? », « can you code? » répondent par la liste des fonctions de la bibliothèque et un exemple de demande ; « tu fais quoi ? », « peux-tu faire des calculs ? », « what are you able to do? » répondent par ce qu'Axiome sait faire et ne sait pas encore faire. Les listes sont déclarées dans `grammar.json` (`capability_can`, `capability_cannot`), pas dans le code.
- Banc `evals/repl_typos_capabilities/` (30 formulations jamais regardées) : 6/30 avant correction, 28/30 à la première mesure après, 30/30 après deux corrections de données (voir `result.txt`). Bancs existants inchangés : 138/138, 62/62, code_requests 26/26 et 19/20.

### Ajouté (demandes de code)
- **Bibliothèque de fonctions vérifiées** (`code/library.py`) : quinze fonctions Python de référence (tri, recherche dichotomique, factorielle, Fibonacci, PGCD, test de primalité, inversion de chaîne, maximum, minimum, somme, palindrome, aplatissement, comptage d'occurrences, suppression des doublons, fusion de deux listes triées), triées par identifiant. Chacune porte ses mots-clés FR/EN, sa signature, sa docstring (catalogues i18n) et une propriété testée sur une famille d'entrées déterministe. Le tri accepte `reverse` et `key`.
- **Intention `WRITE_CODE`** : « je veux une fonction qui trie en python », « écris-moi un tri », « fonction pour calculer le pgcd », « how do I sort a list in python ? ». Elle remplace l'ancienne réponse « je ne sais pas encore écrire de code ». Un langage autre que Python reçoit une réponse honnête ; une tâche inconnue, la liste de ce qu'Axiome sait écrire ; une demande qui désigne deux fonctions, une question de précision ; un script ou une classe, la précision que seules les fonctions sont écrites.
- **Vérification au moment de la réponse** : les propriétés tournent dans le bac à sable (`unshare -n`, limites `resource`) avant l'affichage. La réponse indique « Vérifié : N tests passés dans le bac à sable ». Sans bac à sable, le code est donné avec « Non vérifié » (statut `NON VÉRIFIÉ`) ; si un test échoue, la fonction n'est pas donnée. Le bloc de code ne passe pas par le filtre de style.
- Banc `evals/code_requests/` (26 formulations, 24/26 à la première mesure puis corrigé : banc de travail, 26/26) et banc réservé `evals/code_requests_heldout/` (20 formulations jamais regardées, mesuré une fois : 19/20, échec : « génère une fonction qui retire les éléments en double d'une liste », le mot « double » n'est pas un mot-clé de suppression des doublons).
- Les formes élidées « j'aimerais », « j'ai envie d'… » (apostrophe droite ou typographique) sont reconnues.

### Ajouté (agent, RFC-0008 phase 1)
- Module `axiome.agent` (bibliothèque standard seule) : protocole d'outils (`Tool`, `ToolCall`, `ToolResult` à sortie tronquée, durée exclue des comparaisons), outils `read_file`, `search_files`, `git_diff`, `run_command` (bac à sable existant, liste blanche `python`, `pytest`, `ruff`, `mypy`, `git status/diff/log`) et `prepare_commit`.
- Permissions : lecture seule par défaut ; écriture, commande hors liste et tout git modifiant (`add`, `commit`, `reset`, `checkout`...) demandent une confirmation par callback ; `git push` est refusé même confirmé. Chaque décision est journalisée.
- Journal JSONL en ajout seul, déterministe (numéro de séquence, empreinte de sortie, aucune horloge) et rejouable.
- `prepare_commit` : type et portée déduits des chemins, message en anglais sans `Co-Authored-By` ni pied d'attribution, alertes diff > 400 lignes, fichiers de type secret et changements de natures mêlées ; ne commite jamais seul.
- CLI : `axiome --tools`, `axiome --prepare-commit [--repo CHEMIN] [--commit]` (textes fr/en).
- Banc d'agent `evals/agent/` (12 tâches écrites avant le code, dépôt jouet généré) : `python -m axiome.agent.bench evals/agent`.

### Ajouté (réparation, `--fix`)
- `axiome --fix CHEMIN [--fix-tests CIBLE] [--fix-file FICHIER] [--budget N] [--apply]` : lance les tests du projet dans le bac à sable ; s'ils passent, « rien à réparer » (code 0) ; sinon appelle `generate()` (`workers=default_workers()`, diagnostics de l'échec, budget 16 par défaut) et affiche le diff unifié d'un patch vérifié par les tests avec le nombre d'essais (code 0), ou « aucun correctif trouvé » avec le statut (code 1). Le fichier à éditer vient des emplacements de la trace (`chemin:ligne:`), à défaut des modules importés par les tests en échec, jamais du texte des assertions. Sans `--apply` rien n'est modifié ; avec `--apply` le fichier est ré-haché et l'écriture refusée s'il a changé. Fonctionne sur le dépôt d'Axiome lui-même. Module `axiome.code.fix`. Le bac à sable ignore désormais un `TMPDIR` situé dans l'arbre copié.

### Ajouté (performance, profil de capacité)
- `generate(..., workers=N)` évalue en parallèle (processus, un répertoire de bac à sable distinct par exécution) les candidats d'un même état de la recherche en largeur. Les résultats sont lus dans l'ordre d'émission et la recherche s'arrête au premier candidat accepté dans cet ordre : statut, `attempts` et patch sont identiques à l'exécution séquentielle ; les exécutions spéculatives au-delà du premier succès sont jetées. Défaut `workers=1` : rien ne change. `default_workers()` donne `min(cœurs, RAM libre // 300 Mo, 6)`, au moins 1, depuis `os.cpu_count()` et `MemAvailable`. `run_replay` accepte `workers`.

### Ajouté (squelettes, RFC-0003)
- La génération essaie les squelettes de définition locale quand les diagnostics de l'échec initial les déclenchent. Les insertions viennent après les mutations locales de l'état, partagent le budget unique et ne coûtent rien si aucun squelette ne correspond. Seul le verdict du bac à sable accepte un patch ; aucune assertion n'est transmise au moteur. `_skeleton_children` est extrait pour ne pas alourdir `generate`.
### Ajouté (neural, premier pas)
- **Moteur de tenseurs et d'autodifférentiation en mode inverse** (`axiome.neural.tensor`), en NumPy seul (ADR-0003, RFC-0006). Opérations : `add`, `mul` (avec diffusion), `matmul`, `sum`, `mean`, `reshape`, `transpose`, `relu`, `tanh`, `softmax`, `log_softmax`, `cross_entropy`, `embedding`, `layer_norm`. `backward()` suit un tri topologique stable ; l'initialisation exige une graine explicite (`Generator(PCG64(seed))`).
- NumPy devient l'extra optionnel `axiome[neural]` ; `dependencies` reste vide. Sans NumPy, l'import lève `NeuralError` (texte fr/en). Les formes ou indices invalides lèvent aussi `NeuralError`.
- `backward()` remet à zéro les nœuds intermédiaires (les feuilles accumulent ; `zero_grad()` les réinitialise), `cross_entropy` indexe sans matrice intermédiaire (logits masqués à `-inf` supportés), les tailles nulles lèvent `NeuralError`, `Tensor` copie ses données. L'intégration continue installe l'extra `neural`.
- Tests : gradients vérifiés par différences finies pour chaque opération (tolérance 1e-6), déterminisme à l'octet, entraînement d'un petit MLP sur XOR.

### Modifié (performance, bac à sable)
- Le bac à sable met en cache ses résultats par empreinte SHA-256 (arbre copié, overlay trié, commande, limites, `sys.version`) dans `$TMPDIR/axiome-sandbox-cache` ; désactivable (`cache=False`). Les délais dépassés ne sont jamais stockés (les exécutions dégradées le sont, sous une clé qui dépend de la disponibilité de `unshare`), une entrée corrompue est recalculée. Cinq relances identiques : 6,28 s → 1,33 s.

### Ajouté (évaluation, M7.8)
- Le harnais de rejeu peut lire `depth` et `extra_targets` depuis un manifeste et transmettre ces réglages à la génération. Le corpus livré garde les valeurs par défaut : le score reste **0/3**, y compris avec `depth: 2`, les fichiers `.py` supplémentaires et un budget porté à 16. La composition ne suffit donc pas encore à reproduire de vrais correctifs ; le harnais permet désormais de le mesurer sans présumer du résultat.
- La recherche utilise les identifiants de l'échec des tests pour ordonner ses candidats : une ligne proche du test qui échoue est essayée en premier. Les mutations disponibles et le jugement par exécution restent inchangés ; le rejeu reste à **0/3** aux budgets 4 et 16, ce qui confirme que l'écart vient de l'absence de synthèse de code, pas de l'ordre des candidats.

### Ajouté (outils de code, M7.7)
- **Génération composée (M7.7)** : `depth` compose jusqu'à N éditions sur des lignes distinctes et `extra_targets` étend la recherche à plusieurs fichiers. Chaque composition forme un patch complet soumis aux tests ; la recherche parcourt les états en largeur et partage un seul budget entre les profondeurs.
- Banc de génération porté à 16 tâches, dont deux éditions sur un fichier et deux éditions réparties sur deux fichiers, avec un budget propre à chaque tâche : `pass@1` 16/16, 0 échec silencieux. Le banc par rejeu reste à 0/3 avec son budget de quatre candidats.
- Une erreur de syntaxe dans un fichier cible lève `CodeSyntaxError`, avec chemin et ligne structurés, comme le reste de la couche `code`.

### Ajouté (outils de code, M7.1 à M7.3)
- **Analyse (M7.1)** : huit règles nommées (`import_inutilise`, `nom_non_utilise`, `code_mort`, `appel_inconnu`, `exception_avalee`, `comparaison_a_none`, `complexite_cyclomatique`, `cycle_import`). Chaque constat porte une règle, une position, la ligne citée et les faits qui le soutiennent. Les règles activées et le seuil de complexité se règlent dans `[tool.axiome.code]`.
- **Revue de diff (M7.1)** : le diff est appliqué en mémoire (le dépôt de l'utilisateur n'est jamais modifié), seuls les diagnostics nouveaux sont retenus, puis passés au `Reviewer` existant via `team.code_review`. Commandes `axiome --analyze CHEMIN` et `axiome --review DIFF`.
- **Bac à sable (M7.2)** : copie temporaire, délai mural, limites `resource` (CPU, mémoire, fichier, cœur), sortie plafonnée, environnement vidé (`AXIOME_*` et secrets absents, `PYTHONHASHSEED=0`, `TZ=UTC`). Le réseau est coupé par `unshare -n` quand c'est possible ; sinon le rapport le dit (`degraded_network`).
- **Génération vérifiée (M7.3, étendue en M7.4)** : recherche bornée et déterministe de petits correctifs (littéraux, booléens, comparaisons, `not`, opérateurs binaires, `and`/`or`, négation de condition et de `if` expression), chaque candidat exécuté par les tests du projet. Un patch n'est accepté que si les tests passent réellement ; budget épuisé → « je n'ai pas trouvé », avec le journal des rejets. Banc porté à 14 tâches : `pass@1` 14/14, 0 échec silencieux.
- Tests des quatre nouvelles familles de mutation, dont la négation d'une `if` expression.
- **Banc par rejeu (M7.5, élargi en M7.6)** : rejeu de vrais commits du dépôt, à l'envers. L'arbre du commit correctif est extrait, ses fichiers source sont ramenés à leur version parente, et ses tests doivent échouer avant toute mutation ; sinon la tâche est rejetée comme erreur d'intégrité. Le patch attendu n'est jamais lu. Corpus de trois tâches, dont une multi-fichiers : `pass@1` **0/3**, ce qui situe le travail restant au lieu de le masquer.
- **Bac à sable : la copie prime sur le paquet installé.** Les tests d'un projet importaient `axiome` depuis l'installation éditable (`-e .`) au lieu de l'arbre copié, ce qui faussait toute mesure sur les tests du projet. `PYTHONPATH` désigne désormais la copie, et un test unitaire le vérifie.
- **Bancs de code** (`evals/code/`) : revue étiquetée notée par règle (précision et rappel) et génération avec tests.
- Faits d'analyse ajoutés : `importe_sous`, `appel_simple`, `retourne`, `complexite`, `except_vide`, `compare_a_none`.
- RFC-0002 passée à « Implémenté ».

### Ajouté (outils de code, M7.0)
- Nouvelle couche `code`, en bibliothèque standard seule : lecture déterministe d'un dépôt (`source.py`), extraction du code en faits Datalog (`facts.py`) et index interrogeable (`index.py`).
- Prédicats `defines`, `references`, `imports`, `calls`, `parametre` et `ligne`. Les noms sont qualifiés par le module et par la définition englobante (`pkg.mod.Cls.method`) ; les positions s'écrivent `chemin:ligne` et sont citables.
- Requêtes `?-` sur l'index : `?- defines(Pos, Nom).`, avec réponses triées de façon canonique. Un fichier qui ne se parse pas est signalé avec sa ligne, jamais ignoré.
- RFC-0002 (jalon M7), 33 tests unitaires et de propriétés. Indexation mesurée : 10 000 lignes (60 fichiers, 45 000 faits) en 303 ms.

### Ajouté (mémoire du projet)
- Dossier `memoires/` : vision, état, architecture, journal des décisions, méthode d'évaluation, leçons, journal de session et feuille de route, pour qu'une autre session reprenne le travail avec le raisonnement suivi.

### Ajouté (suivi de la conversation)
- Axiome suit le fil : une relance courte reprend la dernière question sur un autre sujet (« et le tri rapide ? », « et celle de la recherche linéaire ? », « what about heapsort? »).
- Questions sans sujet résolues sur le sujet en cours : « est-il un mammifère ? », « c'est un animal ? », « et sa complexité ? ».
- « Pourquoi ? » seul explique la dernière réponse (chaîne de déduction, prérequis, propriété).
- Corrections : « non, je voulais dire une file », « I meant a queue ».
- « Développe », « plus de détails », « tell me more » : le dernier sujet, avec tout ce qui est vérifié.
- Traduction des mots connus : « et en anglais ? », « comment dit-on baleine en anglais ? », « and in French? ».
- Calcul enchaîné : « et fois 3 ? » repart du dernier résultat.
- « bien et toi ? » : Axiome répond aussi à la question.
- Banc d'évaluation `context` (24 conversations) et banc réservé (20 conversations) : 5/24 au départ, puis 24/24. Le banc réservé a obtenu 19/20 à sa première mesure ; l'échec venait d'un vrai défaut de motif (« je parlais d'une pile »), corrigé depuis.

### Ajouté (Wikidata)
- Lettres de l'alphabet : après « Tu parles de la lettre « L » ? », une confirmation (« oui », « je parle bien de la lettre l ») obtient une vraie réponse : rang dans l'alphabet, voyelle ou consonne, minuscule.
- **Apprentissage depuis Wikidata** (ADR-0008) : classes (`is_a`), noms FR/EN avec le genre grammatical (Wikidata Lexemes) et définition courte. Les métaclasses, les éléments d'homonymie et les noms non traduits sont écartés. La classification du vivant est suivie (taxon parent).
- Questions oui/non sur des concepts inconnus : Axiome les apprend à la demande, puis cherche un chemin de classification (« le lion est-il un mammifère ? » remonte une dizaine de rangs). Un « pourquoi » sur une longue lignée est résumé (« le lion est un Panthera, lui-même classé 5 rangs sous les mammifères »).
- Option `axiome --learn "sujet"` pour apprendre à l'avance. Variable `AXIOME_CONTACT` (facultative) pour le User-Agent demandé par Wikimedia.
- Requêtes HTTP : nouvelle tentative sur 429 ou 503, en respectant `Retry-After`.
- Pluriel des noms composés appris (« naines jaunes », « patrons de conception »).

### Modifié (Wikidata)
- Un fait PLAUSIBLE n'est plus nuancé dans chaque phrase : une seule note de fiabilité couvre la réponse.
- Une définition apprise (page web ou Wikidata) ouvre la réponse, avant les classes.
- Schéma de base v3 : genre et nom propre des mots appris (migration automatique des bases v2).

### Ajouté (évaluation)
- **Bancs d'évaluation** (`evals/`, `python -m axiome.evaluation`) : 105 cas de travail et 42 cas réservés, en français et en anglais, notés par catégorie, avec un rapport des échecs. Score : 61/105 au départ, puis 105/105 ; banc réservé à 38/42 (90 %) à sa première mesure.
- Calcul exact sur des fractions (« combien font 10 / 4 ? » donne 5/2, soit environ 2,5). Les opérations peuvent être écrites en mots (« fois », « divided by »). La division par zéro est signalée. Aucune exécution de code.
- Date et heure tirées de l'horloge (« quel jour sommes-nous ? », « what time is it? »). Pour la météo, Axiome dit qu'il n'y a pas accès.
- Questions oui/non sur une propriété (« le tri fusion est-il stable ? »). Réponse « Je ne sais pas » quand rien ne permet de l'établir.
- Prérequis (« la recherche dichotomique marche-t-elle sur une liste non triée ? » donne « Non. Elle exige une entrée triée. »).
- « Pourquoi » expliqué par la chaîne de déduction (« parce que le chat est un mammifère et les mammifères sont des vertébrés »). Une prémisse fausse est corrigée.
- Comparaison (« différence entre une pile et une file ») et choix d'un patron de conception d'après le besoin décrit.
- « Qui est… » et « pourquoi… » sur un sujet inconnu lancent une recherche.
- Relances sur le sujet en cours (« ses propriétés », « donne-moi un exemple »).
- Petite conversation : « salut, ça va ? », « t'es qui », « tu es une IA ? », « mdr », « hmm », « comment je m'appelle ? », « tu peux m'aider ? ».
- Le bruit clavier (« asdfghjkl ») et les demandes de code reçoivent une réponse honnête au lieu d'une recherche.
- Un fait appris de l'utilisateur est présenté comme tel (« Oui, d'après ce que tu m'as dit : … »). Les noms propres appris s'emploient sans article.

- Axiome retient qu'il vient de demander le prénom : « Espoir » seul est compris comme la réponse. Nouvelles formulations : « mon nom c'est… », « appelle-moi… », « my name's… ».
- « Quelles sont tes limites ? » : réponse honnête sur ce qu'Axiome ne sait pas faire.
- Pages d'homonymie : si la page qui porte le nom de la question est une page d'homonymie (« Le mot espoir peut désigner : »), Axiome dit que le mot a plusieurs sens et demande lequel. Il ne se rabat plus sur une page voisine sans rapport.

### Modifié
- Une question de définition commence par la définition quand Axiome en a une (« Un algorithme, c'est une suite finie d'instructions… »).
- Réponses mises en forme comme une bonne réponse humaine : phrase de tête qui résume (sujet en gras), détails en liste, une seule ligne de fiabilité, sources numérotées et citées [n]. Plus de « (plausible…) » répété dans chaque phrase.
- Wikipédia : lecture de l'introduction complète des articles. La page qui porte le titre de la question fournit la définition ; les autres pages du même site vont dans « Voir aussi ».

### Ajouté
- Messages incomplets (« h », « ? ») et questions coupées (« c'est quoi l ») : Axiome demande une précision au lieu de lancer une recherche.
- Correction des fautes de frappe sur le vocabulaire connu (« chta » → chat), annoncée dans la réponse.
- Petite conversation : « comment vas-tu », « ça va ? », « tu t'appelles comment », « je m'appelle… » (prénom mémorisé), « ok ». Une phrase qui s'adresse à Axiome ne déclenche jamais de recherche.
- Sources : DuckDuckGo (réponses instantanées), OpenAlex (recherche approfondie), Brave Search (`AXIOME_BRAVE_API_KEY`).
- **Conversation en streaming** (ADR-0007) : texte libre dans la CLI, session à événements (`dialogue/`), équipe interne Analyste, Planificateur, Chercheur, Vérificateur, Rédacteur, Relecteur (`team/`).
- **Paquets de langue FR/EN** (`data/lang/`) : lexique relié aux concepts, morphologie (articles, élisions, pluriels, contractions), gabarits de phrases, schémas d'intention. Les mots appris sont mémorisés (schéma de base v2).
- **Niveau adaptatif** débutant, intermédiaire ou expert, par domaine. Le contenu pour débutant est un sous-ensemble du contenu pour expert.
- **Recherche web** : Wikipédia (sans clé), Google Programmable Search et SearXNG (configurables), cache disque, extraction du texte principal, classement BM25, recoupement par organisation, apprentissage hors ligne.
- Réponse « Non » fondée sur les classes disjointes ; enseignement en langue naturelle (« Félix est un chat. »).
- `docs/signes-ia.md` : aucune tournure ni typographie typique des assistants IA, sauf demande explicite. Règle appliquée par le Relecteur et testée.
- Option `--offline` et variables `AXIOME_OFFLINE`, `AXIOME_GOOGLE_API_KEY`, `AXIOME_GOOGLE_CX`, `AXIOME_SEARXNG_URL`, `AXIOME_CACHE_DIR`.

### Retiré
- Dependabot : aucun bot ni agent IA ne doit apparaître comme contributeur. Les dépendances de développement sont mises à jour manuellement par les mainteneurs.

### Modifié
- Tout le code source est désormais en anglais (ADR-0005) : identifiants, commentaires, docstrings, messages d'erreur, vocabulaire de la base (`is_a`, `part_of`, `has_property`…) et mot-clé de négation `not`.
- Commandes CLI en anglais : `:proof`, `:conflicts`, `:rules`, `:help`, `:quit`, options `--memory` et `--command`.
### Ajouté
- Internationalisation : catalogues `locales/en.json` et `locales/fr.json`, option `--lang` et variable `AXIOME_LANG` (français par défaut).
- Test garantissant que les deux catalogues ont les mêmes clés et paramètres, et que chaque clé utilisée dans le code existe.

## [0.1.0] - 2026-11-10
### Ajouté
- **M0** : organisation du projet, CI multi-OS, porte de qualité (ruff, mypy --strict, couverture ≥ 90 %), ADR 0001 à 0004, vision, architecture.
- **M1** : langage logique AXL (Datalog stratifié, contraintes, règles étiquetées) et son analyseur.
- Moteur de saturation semi-naïf avec preuves canoniques, indépendantes de l'ordre d'insertion.
- Statuts épistémiques (règles E1 à E8) et révision des croyances (maillon faible, plafonds « hypothèse » et « monde clos », réfutation des contradictions).
- Base de connaissances SQLite avec provenance, et graine curée (taxonomie, structures de données, algorithmes, patrons de conception, SOLID, grandeurs SI).
- CLI : REPL et mode commande déterministe.
