"""
Contenu pédagogique de démonstration (rédigé comme le ferait un enseignant).

Ressources : liens vers des documentations publiques réelles.
Quiz : questions factuelles, une seule bonne réponse (marquée True).
Échéances : en jours à partir de l'exécution du seed (recalculées à chaque
exécution pour rester dans le futur).
Aucune activité étudiante n'est créée ici.
"""

# code module -> contenu
CONTENT = {
    "INF101": {
        "resources": [
            ("Fonctions et modularité", "Documentation Python — définir des fonctions", "link",
             "https://docs.python.org/fr/3/tutorial/controlflow.html#defining-functions"),
            ("Listes, tuples et dictionnaires", "Documentation Python — structures de données", "link",
             "https://docs.python.org/fr/3/tutorial/datastructures.html"),
            ("Fichiers et gestion des exceptions", "Documentation Python — erreurs et exceptions", "link",
             "https://docs.python.org/fr/3/tutorial/errors.html"),
        ],
        "quizzes": [
            ("CC Python n°2 — Collections", "Listes, tuples et dictionnaires", 12, [
                ("Quelle méthode ajoute un élément à la fin d’une liste ?",
                 [("append()", True), ("add()", False), ("push()", False)]),
                ("Comment lire la valeur associée à la clé \"nom\" du dictionnaire d ?",
                 [("d[\"nom\"]", True), ("d.nom", False), ("d(\"nom\")", False)]),
                ("Lequel de ces types est immuable ?",
                 [("tuple", True), ("list", False), ("dict", False)]),
            ]),
        ],
        "series": [
            ("TP — Fonctions", "Fonctions et modularité", 6,
             "Écrivez chaque fonction avec sa docstring et un exemple d’appel.",
             [("Parité", "Écrire une fonction est_pair(n) qui renvoie True si n est pair."),
              ("Moyenne", "Écrire une fonction moyenne(valeurs) qui renvoie la moyenne d’une liste non vide.")]),
        ],
    },
    "ALG101": {
        "resources": [
            ("Algorithmes de tri", "VisuAlgo — visualiser les algorithmes de tri", "link",
             "https://visualgo.net/fr/sorting"),
        ],
        "quizzes": [
            ("QCM — Tris et complexité", "Algorithmes de tri", 4, [
                ("Quelle est la complexité du tri par insertion dans le pire cas ?",
                 [("O(n²)", True), ("O(n log n)", False), ("O(n)", False)]),
                ("La recherche dichotomique nécessite…",
                 [("un tableau trié", True), ("une liste chaînée", False), ("un tableau de taille paire", False)]),
                ("Une fonction récursive doit toujours comporter…",
                 [("un cas de base", True), ("une boucle for", False), ("deux paramètres", False)]),
            ]),
        ],
        "series": [
            ("TP — Tri par sélection", "Algorithmes de tri", 10,
             "Rédigez l’algorithme en pseudo-code puis analysez sa complexité.",
             [("Pseudo-code", "Écrire le tri par sélection d’un tableau de n entiers."),
              ("Complexité", "Compter le nombre de comparaisons effectuées dans le pire cas.")]),
        ],
    },
    "INF120": {
        "resources": [
            ("Jointures et fonctions d'agrégat", "Documentation SQLite — clause JOIN", "link",
             "https://www.sqlite.org/syntax/join-clause.html"),
        ],
        "quizzes": [
            ("QCM SQL — SELECT", "SQL : sélection, filtres et tris", 9, [
                ("Quel mot-clé filtre les lignes d’une requête ?",
                 [("WHERE", True), ("ORDER BY", False), ("GROUP BY", False)]),
                ("Quelle fonction d’agrégat compte les lignes ?",
                 [("COUNT", True), ("SUM", False), ("MAX", False)]),
                ("Comment trier par ordre décroissant ?",
                 [("ORDER BY colonne DESC", True), ("SORT colonne DOWN", False), ("ORDER colonne REVERSE", False)]),
            ]),
        ],
    },
    "MAT150": {
        "resources": [
            ("Matrices et opérations", "Wikipédia — Matrice (mathématiques)", "link",
             "https://fr.wikipedia.org/wiki/Matrice_(math%C3%A9matiques)"),
        ],
        "quizzes": [
            ("Interrogation — Matrices", "Matrices et opérations", 16, [
                ("Le produit AB est défini lorsque…",
                 [("le nombre de colonnes de A égale le nombre de lignes de B", True),
                  ("A et B sont carrées", False), ("A et B ont la même taille", False)]),
                ("Quel est le déterminant de la matrice identité ?",
                 [("1", True), ("0", False), ("n", False)]),
                ("Une matrice carrée est inversible si et seulement si…",
                 [("son déterminant est non nul", True), ("elle est symétrique", False), ("elle est diagonale", False)]),
            ]),
        ],
    },
    "INF210": {
        "resources": [
            ("Arbres binaires de recherche", "Wikipédia — Arbre binaire de recherche", "link",
             "https://fr.wikipedia.org/wiki/Arbre_binaire_de_recherche"),
        ],
        "quizzes": [
            ("QCM — Structures linéaires et arbres", "Listes chaînées, piles et files", 5, [
                ("Une pile suit la discipline…",
                 [("LIFO (dernier entré, premier sorti)", True), ("FIFO (premier entré, premier sorti)", False),
                  ("par priorité", False)]),
                ("Une file suit la discipline…",
                 [("FIFO", True), ("LIFO", False), ("aléatoire", False)]),
                ("Coût moyen d’une recherche dans un arbre binaire de recherche équilibré ?",
                 [("O(log n)", True), ("O(n)", False), ("O(1)", False)]),
            ]),
        ],
    },
    "INF220": {
        "resources": [
            ("Classes et objets", "Tutoriel Java (Oracle) — classes et objets", "link",
             "https://docs.oracle.com/javase/tutorial/java/javaOO/"),
        ],
        "quizzes": [
            ("QCM — Programmation orientée objet", "Héritage et polymorphisme", 11, [
                ("Quel mot-clé Java déclare l’héritage d’une classe ?",
                 [("extends", True), ("implements", False), ("inherits", False)]),
                ("Quel modificateur limite l’accès d’un attribut à sa propre classe ?",
                 [("private", True), ("public", False), ("static", False)]),
                ("Une classe Java réalise une interface avec…",
                 [("implements", True), ("extends", False), ("uses", False)]),
            ]),
        ],
    },
    "IA320": {
        "resources": [
            ("Évaluation et validation croisée", "scikit-learn — validation croisée", "link",
             "https://scikit-learn.org/stable/modules/cross_validation.html"),
        ],
        "quizzes": [
            ("QCM — Apprentissage supervisé", "Évaluation et validation croisée", 3, [
                ("Le sur-apprentissage se reconnaît à…",
                 [("de bons résultats en entraînement mais mauvais en test", True),
                  ("de mauvais résultats en entraînement et en test", False),
                  ("un temps d’entraînement trop long", False)]),
                ("Quelle métrique convient à un problème de régression ?",
                 [("l’erreur quadratique moyenne", True), ("la précision", False), ("le rappel", False)]),
                ("L’algorithme k-means relève de l’apprentissage…",
                 [("non supervisé", True), ("supervisé", False), ("par renforcement", False)]),
            ]),
        ],
        "series": [
            ("TP — Régression linéaire", "Régression", 8,
             "Rendez un notebook commenté et vos conclusions.",
             [("Préparation", "Charger un jeu de données, séparer entraînement et test."),
              ("Modèle", "Entraîner une régression linéaire et rapporter l’erreur quadratique moyenne en test.")]),
        ],
    },
    "IA330": {
        "requires": ["IA320"],
        "resources": [
            ("Perceptron et réseaux multicouches", "Deep Learning (Goodfellow, Bengio, Courville)", "link",
             "https://www.deeplearningbook.org/"),
        ],
        "quizzes": [
            ("QCM — Réseaux de neurones", "Rétropropagation et optimisation", 18, [
                ("Quelle fonction d’activation renvoie max(0, x) ?",
                 [("ReLU", True), ("sigmoïde", False), ("tangente hyperbolique", False)]),
                ("La rétropropagation sert à calculer…",
                 [("les gradients de la perte par rapport aux poids", True),
                  ("le nombre de couches optimal", False), ("la taille du jeu de test", False)]),
                ("Quelle couche est caractéristique d’un CNN ?",
                 [("la convolution", True), ("la couche récurrente", False), ("la couche de dropout", False)]),
            ]),
        ],
    },
    "FIN410": {
        "resources": [
            ("Blockchain et mécanismes de consensus", "Bitcoin : un système de paiement pair-à-pair (Nakamoto)", "pdf",
             "https://bitcoin.org/bitcoin.pdf"),
        ],
        "quizzes": [
            ("QCM — Blockchain", "Blockchain et mécanismes de consensus", 7, [
                ("Quel mécanisme de consensus Bitcoin utilise-t-il ?",
                 [("la preuve de travail", True), ("la preuve d’enjeu", False), ("un vote des banques", False)]),
                ("Dans quel langage écrit-on le plus souvent un smart contract Ethereum ?",
                 [("Solidity", True), ("COBOL", False), ("Fortran", False)]),
                ("Quelle propriété une blockchain apporte-t-elle à l’historique des transactions ?",
                 [("il est difficile à modifier a posteriori", True), ("il est totalement anonyme", False),
                  ("il est gratuit à consulter et à écrire", False)]),
            ]),
        ],
    },
    "DAS420": {"requires": ["DAS410"]},
    "EM110": {
        "resources": [
            ("Contraintes et déformations", "Wikipédia — Module de Young", "link",
             "https://fr.wikipedia.org/wiki/Module_de_Young"),
        ],
        "quizzes": [
            ("QCM — Contraintes et déformations", "Contraintes et déformations", 14, [
                ("Dans quelle unité exprime-t-on une contrainte ?",
                 [("le pascal (souvent en MPa)", True), ("le newton", False), ("le joule", False)]),
                ("La loi de Hooke en traction s’écrit…",
                 [("σ = E · ε", True), ("σ = E / ε", False), ("σ = ε / E", False)]),
                ("Ordre de grandeur du module d’Young de l’acier ?",
                 [("environ 210 GPa", True), ("environ 2 GPa", False), ("environ 2 000 GPa", False)]),
            ]),
        ],
    },
    "GC110": {
        "resources": [
            ("Béton", "Wikipédia — Béton", "link", "https://fr.wikipedia.org/wiki/B%C3%A9ton"),
        ],
        "quizzes": [
            ("QCM — Matériaux de construction", "Béton", 10, [
                ("Quels sont les constituants de base du béton ?",
                 [("ciment, granulats et eau", True), ("sable et chaux uniquement", False), ("acier et ciment", False)]),
                ("Le béton résiste surtout…",
                 [("en compression", True), ("en traction", False), ("en torsion", False)]),
                ("Dans le béton armé, les armatures en acier reprennent principalement…",
                 [("les efforts de traction", True), ("les efforts de compression", False), ("le poids propre", False)]),
            ]),
        ],
    },
}
