"""Rapport technique + document « Partie IA » (python-docx)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from docgen import Doc, fmt, pm  # noqa: E402

RAP = os.path.dirname(HERE)
FIG = os.path.join(RAP, 'figures')
R = json.load(open(os.path.join(RAP, 'results.json')))
A = R['scenarios']['A_office_baseline']
B = R['scenarios']['B_office_degrade']

TITLE = 'Réseau Wi-Fi intelligent'
SUB = 'Optimisation de la couverture et des performances par l\'intelligence artificielle'
COVER_LINES = [('Module', 'Mini-projet réseaux — Présentation des mini-projets (5/8)'),
               ('Encadrante', 'Prof. Dr Maria ZEMZAMI'),
               ('Établissement', 'ENSAM — Année universitaire 2026/2027'),
               ('Réalisé par', '[Nom Prénom 1], [Nom Prénom 2]'),
               ('Dépôt', 'wifi-intelligent-mininet (branche fix/wifi-ssids-dmz-uplink)')]


def f(path):
    return os.path.join(FIG, path)


def pct(v):
    return '%.1f %%' % v


# =================================================================== IA ====
def chapter_ai(d, standalone=False):
    """Chapitre IA détaillé (aussi publié seul dans Partie_IA.docx)."""
    d.h1('Partie intelligence artificielle', new_page=not standalone)
    d.p('Ce chapitre répond aux objectifs « collecter des mesures », « identifier ou prédire les zones de '
        'mauvaise qualité », « proposer une stratégie de choix de canal ou de répartition des utilisateurs » '
        'et « évaluer l\'amélioration obtenue ». Il est autonome : il décrit le problème, les données, le '
        'prétraitement, le choix du modèle, l\'implémentation, les résultats chiffrés et leurs limites.')
    d.figure(f('pipeline_ia.png'), 'Chaîne de traitement de la partie IA (src/ai/planner.py).', 16)

    d.h2('Formulation du problème')
    d.p('L\'IA intervient à trois niveaux, chacun avec une formulation différente :')
    d.table(['Niveau', 'Question posée', 'Formulation', 'Module'], [
        ['Diagnostic', 'Un point du bâtiment reçoit-il un service suffisant ?',
         'Classification binaire supervisée : `poor` = 1 si débit TCP < 10 Mbit/s ou aucun signal',
         '`planner.py`, `forest.py`, `main.py`'],
        ['Planification', 'Où placer les AP et quels canaux leur donner ?',
         'Optimisation combinatoire : recherche locale guidée par le modèle ; coloration de graphe',
         '`optimise_layout`, `plan_channels`'],
        ['Exploitation', 'À quel AP chaque station doit-elle être associée ?',
         'Affectation gloutonne avec score signal − pénalité de charge et hystérésis',
         '`intelligent_wifi.py` (`plan`)'],
    ], 'Les trois rôles de l\'IA dans le projet', [2.4, 4.6, 6.0, 3.6])
    d.p('Le seuil de 10 Mbit/s (`TARGET_MBPS`) correspond à un usage bureautique avec visioconférence HD ; '
        'le seuil de couverture -67 dBm (`GOOD_RSSI`) est la valeur couramment retenue pour la voix et la vidéo '
        'sur Wi-Fi d\'entreprise. Les deux sont des constantes modifiables en tête de `planner.py`.')

    # ----------------------------------------------------------- données ----
    d.h2('Collecte et génération des données')
    d.p('Le projet dispose de deux sources de données qui produisent **les mêmes colonnes**, ce qui permet '
        'd\'entraîner un modèle hors ligne puis de le confronter à des mesures réelles d\'émulation.')
    d.table(['Source', 'Comment', 'Étiquette', 'Avantages', 'Limites'], [
        ['Hors ligne (« model »)', 'Grille de 1 m sur le plan, hors murs ; signal par modèle log-distance + murs',
         'Débit déduit du SINR + shadowing log-normal (σ = 3 dB)', 'Rapide (≈1 100 points en secondes), '
         'reproductible (graine), aucun droit root', 'Données synthétiques : le modèle apprend la physique '
         'simulée'],
        ['Live (« live »)', '`dataset --live ID KEY` déplace une station point par point via l\'API du simulateur',
         'Débit TCP iperf et association réellement mesurés', 'Pile Linux réelle : hostapd, wpa_supplicant, '
         'wmediumd', 'Lent (2 s de stabilisation par point), nécessite une simulation en cours'],
        ['Mesures « Measure all »', 'Outil du visualiseur : une ligne CSV par station', 'Débit, ping, perte, '
         'RSSI rapporté et modélisé', 'Reflète les clients en charge', 'Peu de lignes par exécution'],
    ], 'Sources de données et méthode de collecte', [2.6, 4.2, 3.4, 3.4, 3.0], size=9)
    d.h3('Modèle radio utilisé pour générer les données')
    d.p('Le signal reçu reproduit le modèle `logDistance` de Mininet-WiFi, complété par l\'atténuation des murs '
        'calculée par `custom_gui.wall_loss` (un mur traversé compte une fois, avec sa perte propre selon le '
        'matériau) :')
    d.code('RSSI(d) = Pt + 2·G − [ PL(1 m) + 10·n·log10(d) ] − Σ pertes_murs\n'
           'PL(1 m) = 20·log10(4π·f / c)            (≈ 40,05 dB à 2 412 MHz)\n'
           'n = 3,2 (exposant intérieur du plan),  G = 5 dBi,  Pt = 10 à 15 dBm\n'
           'SINR = RSSI_meilleur − 10·log10(10^(bruit/10) + Σ 10^(cocanal/10)),  bruit = −91 dBm\n'
           'Débit = Débit_PHY(SINR) × 0,6   (efficacité MAC/TCP)\n'
           'Vérité terrain : RSSI + N(0, 3 dB) (shadowing) → poor = [Débit < 10 Mbit/s]')
    d.table(['SINR minimal (dB)', '25', '22', '18', '14', '11', '8', '6', '4'],
            [['Débit PHY (Mbit/s)', '65', '54', '36', '24', '18', '12', '9', '6'],
             ['Débit utile ×0,6', '39', '32,4', '21,6', '14,4', '10,8', '7,2', '5,4', '3,6']],
            'Table SINR → débit utilisée (802.11 a/g/n, un flux spatial)', [3.6] + [1.6] * 8, align='lccccccccc')
    d.h3('Description du jeu de données')
    d.p('Chaque ligne décrit un point (x, y, z = 1 m) : sept caractéristiques, l\'AP le mieux reçu, le débit '
        'modélisé, l\'étiquette et la source. Le jeu est écrit en CSV (`src/top/data/ai/dataset.csv`) par '
        '`planner.py dataset`.')
    da, db = A['dataset'], B['dataset']
    d.table(['', 'Scénario A — bureau de référence', 'Scénario B — bureau dégradé'], [
        ['Points d\'apprentissage (grille 1 m)', str(da['train_rows']), str(db['train_rows'])],
        ['dont « mauvais service »', '%d (%.1f %%)' % (da['train_poor'], 100 * da['train_poor'] / da['train_rows']),
         '%d (%.1f %%)' % (db['train_poor'], 100 * db['train_poor'] / db['train_rows'])],
        ['Points de test (aléatoires, tenus à l\'écart)', str(da['test_rows']), str(db['test_rows'])],
        ['dont « mauvais service »', str(da['test_poor']), str(db['test_poor'])],
        ['Débit modélisé moyen', '%.1f Mbit/s' % da['throughput_mean'], '%.1f Mbit/s' % db['throughput_mean']],
        ['RSSI du meilleur AP (min / moy / max)', '%.0f / %.0f / %.0f dBm' % tuple(
            da['feature_ranges']['best_rssi_dbm'][i] for i in (0, 2, 1)), '%.0f / %.0f / %.0f dBm' % tuple(
            db['feature_ranges']['best_rssi_dbm'][i] for i in (0, 2, 1))],
    ], 'Statistiques des jeux de données générés (graine 0)', [6.0, 5.3, 5.3], align='lcc')
    d.callout('Deux scénarios complémentaires', [
        '**A — office_baseline.json** (fichier suivi du dépôt) : bureau de 43 × 25 m, 8 murs en béton '
        '(8 à 12 dB), 4 AP 802.11g aux canaux 1/6/11/1, 14–15 dBm. Réseau déjà correct : classe minoritaire rare '
        '(≈5 %).',
        '**B — bureau dégradé** (dérivé de A par `experiments.py`) : mêmes murs, mais les 4 AP regroupés dans les '
        'bureaux ouest, tous sur le canal 1 et à 10 dBm. Il représente un déploiement « naïf » et sert à '
        'mesurer ce que l\'IA corrige.'])

    # ------------------------------------------------------ prétraitement ----
    d.h2('Prétraitement et ingénierie des caractéristiques')
    d.p('Les caractéristiques sont calculées par `features_at` à partir de la topologie, pas à partir de '
        'coordonnées brutes : le modèle reste ainsi transférable à un autre plan de bâtiment.')
    d.table(['Caractéristique', 'Définition', 'Justification'], [
        ['`best_rssi_dbm`', 'RSSI du meilleur AP', 'Indicateur principal de couverture'],
        ['`second_rssi_dbm`', 'RSSI du 2ᵉ meilleur AP', 'Redondance et possibilité d\'itinérance'],
        ['`best_wall_db`', 'Atténuation des murs vers le meilleur AP', 'Explique les pertes non liées à la distance'],
        ['`best_distance_m`', 'Distance au meilleur AP', 'Effet distance, utile quand la puissance varie'],
        ['`audible_aps`', 'Nombre d\'AP reçus ≥ −82 dBm', 'Densité, contention du canal'],
        ['`cochannel_dbm`', 'Somme (dBm) des AP du même canal reçus ≥ −82 dBm', 'Interférence co-canal : cause '
         'de mauvais service même avec un bon RSSI'],
        ['`best_5ghz`', '1 si le meilleur AP est en 5 GHz', 'Prépare l\'extension bi-bande'],
    ], 'Les sept caractéristiques (FEATURES)', [3.6, 6.0, 7.0])
    d.bullets([
        ('Nettoyage :', 'les points situés à l\'intérieur d\'un mur sont retirés (`free_points`) ; dans '
         '`main.py`, les lignes CSV non finies ou au statut inconnu sont ignorées et comptées.'),
        ('Valeurs absentes :', 'pas d\'AP audible → RSSI −120 dBm et cocanal −200 dBm (sentinelles « très '
         'faible ») plutôt qu\'une valeur manquante, ce que les arbres traitent sans imputation.'),
        ('Mise à l\'échelle :', 'inutile pour les arbres ; appliquée (`StandardScaler`) seulement aux modèles '
         'de comparaison sensibles à l\'échelle (régression logistique, k-NN).'),
        ('Découpage :', 'apprentissage sur la grille régulière, test sur 400 positions **aléatoires** avec une '
         'autre graine de bruit : on évalue la généralisation à des positions et des tirages jamais vus.'),
        ('Mesures réelles :', '`main.py` utilise une validation **Leave-One-Group-Out** par exécution '
         '(`run_id`) pour éviter que des lignes d\'un même run soient à la fois en apprentissage et en test.'),
        ('Déséquilibre :', 'en A la classe « mauvais » ne représente que ≈5 % : on rapporte F1, rappel, '
         'exactitude équilibrée et AUC, jamais l\'exactitude seule ; une variante pondérée est testée.'),
    ])

    # --------------------------------------------------------- modèle ----
    d.h2('Choix du modèle')
    d.p('Le modèle retenu est une **forêt aléatoire** (Breiman, 2001). Le tableau ci-dessous résume les '
        'candidats considérés et la raison du choix.')
    d.table(['Modèle', 'Atouts', 'Faiblesses dans ce contexte', 'Décision'], [
        ['Seuil RSSI (−72 dBm)', 'Simple, explicable', 'Ignore interférence et murs', 'Référence de base'],
        ['Arbre de décision', 'Lisible, rapide', 'Instable, frontière en escalier', 'Utilisé sur mesures réelles '
         '(`main.py`, peu de lignes)'],
        ['Régression logistique', 'Probabilités calibrées', 'Frontière linéaire', 'Comparaison'],
        ['k-NN', 'Aucune hypothèse de forme', 'Sensible à l\'échelle, lent en prédiction', 'Comparaison'],
        ['Gradient boosting', 'Souvent le plus précis', 'Plus de réglages, sérialisation plus lourde',
         'Comparaison'],
        ['!Random forest', 'Non linéaire, robuste au bruit, peu de réglages, importance des variables, '
         'probabilité P(mauvais)', 'Moins lisible qu\'un arbre', '**Retenu** (planificateur)'],
        ['Réseaux de neurones / RL', 'Très expressifs', 'Besoin de beaucoup de données, opaques', 'Perspective'],
    ], 'Candidats et justification du choix', [3.4, 4.6, 4.8, 3.8], size=9)
    d.table(['Hyperparamètre', 'Valeur', 'Raison'], [
        ['Nombre d\'arbres', '25', 'Gain marginal au-delà ; modèle JSON léger (chargé dans le visualiseur)'],
        ['Profondeur maximale', '8', 'Limite le sur-apprentissage sur la grille'],
        ['Feuille minimale', '3', 'Lisse le bruit de shadowing'],
        ['Variables par nœud', '√7 ≈ 3', 'Décorrélation des arbres (valeur standard)'],
        ['Critère', 'Gini', 'Standard CART'],
        ['Graine', '0', 'Reproductibilité'],
    ], 'Hyperparamètres de la forêt (planner.train)', [4.0, 2.2, 10.4])

    d.h2('Implémentation')
    d.bullets([
        ('`forest.py` :', 'forêt aléatoire écrite en Python pur (CART, Gini, bootstrap, sous-échantillonnage '
         'des variables) pour fonctionner là où scikit-learn n\'est pas installé.'),
        ('`fit_sklearn` :', 'si scikit-learn est présent, l\'entraînement utilise `RandomForestClassifier`, puis '
         'les arbres sont **convertis en JSON**. Un modèle est donc une donnée : son chargement ne peut pas '
         'exécuter de code, contrairement à `pickle`.'),
        ('`planner.py` :', 'sous-commandes `report`, `dataset`, `train`, `heatmap`, `layout`, `channels`, '
         '`zones` ; sorties dans `src/top/data/ai/`. Une heatmap peut être poussée en direct dans le '
         'visualiseur (`--push ID KEY`).'),
        ('`main.py` :', 'classifieur sur les CSV de mesures réelles (arbre de profondeur 3, validation par run, '
         'matrice de confusion, export `joblib`).'),
        ('`intelligent_wifi.py` :', 'add-on connecté qui applique les décisions dans la simulation en cours.'),
    ])
    d.code('python3 src/ai/planner.py report  src/top/resources/office_baseline.json\n'
           'python3 src/ai/planner.py heatmap topo.json --push <ID> <KEY>   # affichage live\n'
           'python3 src/ai/planner.py channels topo.json --apply <ID> <KEY> --auto 3\n'
           'python3 src/ai/main.py src/top/data/results/<mesures>.csv\n'
           'python3 docs/rapport/experiments.py                            # résultats de ce rapport')

    # --------------------------------------------------------- résultats ----
    d.h2('Résultats expérimentaux : détection des zones de mauvaise qualité')
    d.p('Protocole : pour chaque graine (0 à 4), apprentissage sur la grille, test sur 400 positions '
        'aléatoires avec un bruit indépendant ; on rapporte moyenne ± écart-type. Le seuil RSSI sert de '
        'référence.')
    order = list(B['models'])
    for label, S in (('A — bureau de référence', A), ('B — bureau dégradé', B)):
        rows = []
        for m in order:
            v = S['models'][m]
            name = ('!' + m) if m == 'Random forest (projet)' else m
            rows.append([name, pm(v['accuracy'], 3), pm(v['precision'], 2), pm(v['recall'], 2),
                         pm(v['f1'], 3), pm(v['balanced_accuracy'], 2), pm(v['auc'], 3)])
        d.table(['Modèle', 'Exactitude', 'Précision', 'Rappel', 'F1', 'Exact. équil.', 'AUC'], rows,
                'Classification « mauvais service », scénario %s (5 graines)' % label,
                [4.2, 2.1, 2.0, 2.0, 2.1, 2.0, 2.1], size=8.5, align='lcccccc')
    d.figure(f('B_office_degrade_models.png'), 'F1 par modèle, scénario B (barres : écart-type sur 5 graines).', 15)
    rfA, rfB = A['models']['Random forest (projet)'], B['models']['Random forest (projet)']
    bA, bB = A['models']['Seuil RSSI < -72 dBm (référence)'], B['models']['Seuil RSSI < -72 dBm (référence)']
    d.h3('Lecture des résultats')
    d.bullets([
        ('Le seuil RSSI échoue :', 'en A il ne détecte **aucun** point mauvais (F1 = %.2f) car tous les points '
         'ont un RSSI supérieur à −72 dBm : les mauvais points y sont dus à l\'**interférence co-canal** entre '
         'ap1 et ap4 (canal 1), invisible pour un simple seuil. En B son F1 n\'est que %.2f.'
         % (bA['f1'][0], bB['f1'][0])),
        ('Les modèles appris font beaucoup mieux :', 'la forêt atteint F1 = %.2f en A et %.2f en B, AUC = %.3f '
         'et %.3f.' % (rfA['f1'][0], rfB['f1'][0], rfA['auc'][0], rfB['auc'][0])),
        ('Les modèles appris sont proches entre eux :', 'les écarts de F1 (≈0,01 à 0,05) sont de l\'ordre de '
         'l\'écart-type. Le problème est peu dimensionnel et la frontière assez régulière ; le choix de la forêt '
         'se justifie donc surtout par sa robustesse, ses probabilités et son export JSON, pas par un gain '
         'de score.'),
        ('Compromis précision / rappel :', 'la forêt pondérée (`class_weight=balanced`) monte le rappel en A '
         '(%.2f contre %.2f) au prix de la précision. Pour un outil de diagnostic, rater une zone morte coûte '
         'plus qu\'une fausse alerte : la pondération ou un seuil de probabilité < 0,5 est recommandé.'
         % (A['models']['Random forest pondérée']['recall'][0], rfA['recall'][0])),
    ])
    d.figure(f('importance.png'), 'Importance des variables (forêt, scénario B).', 15.5)
    imp = B['importance']
    top = sorted(imp, key=lambda k: -imp[k]['perm_f1'])
    d.p('La distance et le RSSI du meilleur AP dominent, suivis de l\'interférence co-canal et du second AP. '
        'L\'importance par permutation (plus fiable que Gini) classe : %s. `best_5ghz` est nulle car les '
        'scénarios sont uniquement en 2,4 GHz (mode g) ; `audible_aps` est redondante avec les RSSI.'
        % ', '.join('`%s`' % k for k in top[:4]))
    d.h3('Robustesse au bruit de mesure')
    sh = B['shadow']
    d.table(['σ shadowing (dB)'] + ['%g' % float(k) for k in sh],
            [['F1 random forest'] + [fmt(v['rf_f1'], 2) for v in sh.values()],
             ['F1 seuil RSSI'] + [fmt(v['rssi_f1'], 2) for v in sh.values()],
             ['Points mauvais (%)'] + ['%.0f' % v['poor_pct'] for v in sh.values()]],
            'Sensibilité au shadowing log-normal (scénario B, 3 graines)', [4.6] + [2.4] * 5, align='lccccc')
    d.figure(f('shadow.png'), 'F1 en fonction du bruit de shadowing.', 12.5)
    d.p('Quand le bruit augmente, une partie de l\'étiquette devient imprévisible à partir des '
        'caractéristiques : le F1 de la forêt baisse de %.2f (σ = 0) à %.2f (σ = 8 dB) mais reste '
        'toujours largement au-dessus du seuil RSSI. À σ = 0, le score proche de 1 confirme que la forêt '
        'reconstitue la physique du modèle ; les scores à σ = 3 dB sont donc la mesure réaliste.'
        % (sh['0.0']['rf_f1'], sh['8.0']['rf_f1']))
    d.h3('Carte des zones de mauvaise qualité')
    d.figure(f('B_office_degrade_ppoor.png'), 'Probabilité prédite de mauvais service, scénario B : les bureaux '
             'est, derrière les murs en béton, sont identifiés comme zones mortes.', 13)
    d.p('Cette carte est produite par `planner.py heatmap --model` et peut être affichée en direct dans le '
        'visualiseur 3D. Elle répond directement à l\'objectif « identifier ou prédire les zones de mauvaise '
        'qualité ».')

    # ---------------------------------------------------- optimisation ----
    d.h2('Optimisation du placement des points d\'accès')
    d.p('`optimise_layout` est une **recherche locale (hill climbing)** guidée par le modèle :')
    d.numbered([
        'Objectif : moyenne de P(mauvais service) prédite par la forêt sur une grille de 2 m.',
        'À chaque tour, les AP sont pris dans un ordre aléatoire ; chacun essaie 8 déplacements (±pas en x, y '
        'et en diagonale), refusés hors du bâtiment ou dans un mur.',
        'Un déplacement est gardé s\'il diminue l\'objectif ; s\'il n\'y a aucune amélioration, le pas est '
        'divisé par 2 (4 m → 2 m → 1 m → 0,5 m), puis l\'algorithme s\'arrête (12 tours maximum).',
        'L\'évaluation finale se fait sur les 400 positions aléatoires tenues à l\'écart (pas sur la grille '
        'd\'optimisation).',
    ])
    d.p('Justification : l\'espace de recherche (positions continues de 4 AP) est petit ; la recherche locale '
        'est simple, déterministe avec une graine, et converge en ≈50 s. Un recuit simulé ou un algorithme '
        'génétique éviterait mieux les optimums locaux, au prix de plus d\'évaluations (voir perspectives).')
    d.figure(f('B_office_degrade_layout.png'), 'Couverture RSSI avant / après optimisation du placement, '
             'scénario B (pointillés : contour −67 dBm).', 16.5)

    d.h2('Stratégie de choix de canal')
    d.p('`plan_channels` construit le **graphe de conflits** (deux AP sont voisins s\'ils s\'entendent à '
        '≥ −82 dBm), puis applique une **coloration gloutonne** : les AP les plus contraints d\'abord, '
        'canaux 1/6/11 en 2,4 GHz, puis 5 GHz si l\'AP le permet (mode n/ac), sinon le canal le moins utilisé '
        'par les voisins. À l\'exécution, `decide_switch` complète ce plan :')
    d.table(['Condition mesurée sur l\'AP', 'Action', 'Paramètre'], [
        ['Canal différent du plan', 'Changer de canal (ou de bande)', 'Plan de `plan_channels`'],
        ['Occupation du canal ≥ 70 %', '2,4 GHz → passer en 5 GHz ; sinon canal suivant de la bande',
         '`busy_pct` (mesure `airtime`)'],
        ['Bruit ≥ −80 dBm', 'Même action', 'mesure `noise`'],
        ['Sinon', 'Aucune action (stabilité)', '—'],
    ], 'Règles de commutation automatique (decide_switch / auto_switch)', [5.2, 6.4, 5.0])
    d.p('L\'add-on « Fix channels » applique la même idée en direct : les AP dont les portées se recouvrent '
        'reçoivent des canaux différents, le plus contraint d\'abord, en gardant le canal actuel à égalité '
        '(moins de redémarrages de hostapd).')

    d.h2('Répartition des utilisateurs entre points d\'accès')
    d.p('La fonction `plan` de `intelligent_wifi.py` affecte les stations une par une, **la moins bien servie '
        'd\'abord**, à l\'AP qui maximise :')
    d.code('score(AP) = RSSI_estimé(AP, station) + décalage_calibration − λ · max(0, charge(AP) + 1 − CAPACITÉ)\n'
           'CAPACITÉ = 3 clients,  λ = 3 dB/client (Optimize) ou 8 dB/client (Balance load)\n'
           'Déplacement accepté seulement si gain ≥ 6 dB (hystérésis) ou si l\'AP actuel est hors de portée')
    d.p('Le décalage de calibration est la différence entre le RSSI mesuré et le RSSI estimé sur l\'AP '
        'courant : l\'estimation log-distance est ainsi corrigée par la mesure réelle. La capacité de 3 '
        'clients se justifie par le calcul de capacité du chapitre 3 (≈32 Mbit/s utiles en 802.11g, soit '
        '3 clients à 10 Mbit/s). L\'hystérésis évite les oscillations (« ping-pong ») entre AP.')
    bal = A['balancing']
    rows = []
    for k, v in bal.items():
        rows.append([k, ' / '.join(str(v['load'][a]) for a in sorted(v['load'])), str(v['max_load']),
                     fmt(v['jain'], 2), '%.1f' % v['mean_rssi'], '%.1f' % v['min_rssi'],
                     '%.1f' % v['mean_tput'], '%.1f' % v['min_tput']])
    d.table(['Stratégie', 'Clients ap1/ap2/ap3/ap4', 'Charge max', 'Équité de Jain', 'RSSI moy. (dBm)',
             'RSSI min (dBm)', 'Débit moy. (Mbit/s)', 'Débit min (Mbit/s)'], rows,
            'Répartition de 14 stations (10 groupées en salle ouverte) — scénario A', [4.0, 2.6, 1.5, 1.6, 1.7, 1.7,
                                                                                       1.8, 1.7], size=8.5,
            align='lccccccc')
    d.figure(f('balancing.png'), 'Charge par AP selon la stratégie d\'association.', 14)
    s0 = bal['Signal le plus fort (sans charge)']
    s2 = bal['Balance load (8 dB/client)']
    d.p('Le comportement par défaut d\'une station (signal le plus fort) entasse 10 clients sur ap1 : le '
        'débit minimal tombe à %.1f Mbit/s et l\'indice de Jain à %.2f. Avec « Balance load », la charge '
        'maximale passe de %d à %d clients, l\'équité à %.2f et le débit minimal double (%.1f Mbit/s), pour '
        'une perte de RSSI moyenne de %.1f dB seulement — tous les clients restant au-dessus de −67 dBm. '
        '(Débit par client = débit utile du lien / nombre de clients de l\'AP, partage de temps d\'antenne '
        'idéalisé.)' % (s0['min_tput'], s0['jain'], s0['max_load'], s2['max_load'], s2['jain'], s2['min_tput'],
                        s0['mean_rssi'] - s2['mean_rssi']))

    # ------------------------------------------------------ évaluation ----
    d.h2('Évaluation de l\'amélioration obtenue')
    d.p('Étude d\'ablation : on applique séparément puis ensemble le placement optimisé et le plan de '
        'canaux, et on mesure sur les 400 positions de test.')
    for label, S in (('A', A), ('B', B)):
        rows = []
        for k, v in S['ablation'].items():
            rows.append([k, pct(v['coverage_pct']), '%.1f' % v['mean_rssi_dbm'], pct(v['poor_rate_pct']),
                         str(v['cochannel_pairs']), '%.1f' % v['mean_tput'], '%.1f' % v['p10_tput']])
        rows[-1][0] = '!' + rows[-1][0]
        d.table(['Configuration', 'Couverture ≥ −67 dBm', 'RSSI moyen (dBm)', 'Taux mauvais service',
                 'Paires co-canal', 'Débit moyen (Mbit/s)', 'Débit P10 (Mbit/s)'], rows,
                'Amélioration mesurée — scénario %s' % label, [4.4, 2.2, 2.0, 2.2, 1.8, 2.0, 2.0], size=8.5,
                align='lcccccc')
    b0, b3 = B['ablation']['Disposition actuelle'], B['ablation']['Placement + plan de canaux']
    d.callout('À retenir', [
        'Scénario B : le taux de mauvais service passe de **%.1f %% à %.1f %%**, la couverture ≥ −67 dBm de '
        '**%.1f %% à %.1f %%** et le débit moyen modélisé de **%.1f à %.1f Mbit/s**.'
        % (b0['poor_rate_pct'], b3['poor_rate_pct'], b0['coverage_pct'], b3['coverage_pct'], b0['mean_tput'],
           b3['mean_tput']),
        'Les deux leviers sont **complémentaires** : le placement règle la couverture (63 → 92 %) mais pas '
        'l\'interférence ; le plan de canaux règle l\'interférence (69 → 21 %) mais pas les zones mortes. Seule '
        'leur combinaison atteint < 5 %.',
        'Scénario A : déjà bien couvert ; le gain vient de l\'éloignement de ap1 et ap4 (même canal 1), qui '
        'supprime la seule paire co-canal. Avec 4 AP qui s\'entendent tous et seulement 3 canaux en 2,4 GHz, '
        'le plan de canaux seul ne peut pas l\'éviter : il faudrait passer un AP en 5 GHz (802.11n/ac).'])

    d.h2('Discussion critique et limites')
    d.table(['Limite', 'Conséquence', 'Piste d\'amélioration'], [
        ['Données synthétiques : l\'étiquette dérive du même modèle radio que les variables',
         'Scores optimistes ; le modèle apprend la physique simulée', 'Ré-entraîner sur des données `--live` '
         'et sur les CSV « Measure all » (`main.py`)'],
        ['Hors ligne, la charge n\'est pas une variable de la forêt', 'La prédiction ignore la congestion',
         'Ajouter clients par AP et occupation (`airtime`) comme variables'],
        ['Recherche locale', 'Optimum local possible', 'Recuit simulé, redémarrages multiples, algorithme génétique'],
        ['Le placement ne tient pas compte des prises/câbles', 'Position parfois impraticable', 'Zones interdites '
         'ou candidates dans le plan'],
        ['Débit par client idéalisé (partage équitable)', 'Ne modélise pas les collisions CSMA/CA', 'Mesure iperf '
         'simultanée dans l\'émulateur'],
        ['2,4 GHz uniquement (mode g)', '3 canaux : conflits inévitables', 'Bi-bande 5 GHz, 802.11n/ac'],
        ['Mininet-WiFi : `wmediumd` et l\'interférence désactivés dans le fichier de base', 'L\'émulation '
         'n\'impose pas la perte co-canal', 'Activer `wmediumd` et `interference` pour la validation live'],
    ], 'Limites identifiées et pistes', [5.6, 4.8, 6.2], size=9)
    d.p('Malgré ces limites, la démarche est saine : comparaison systématique avec une référence simple, '
        'évaluation sur des positions tenues à l\'écart, plusieurs graines, étude d\'ablation, et code qui '
        'reproduit chaque chiffre (`docs/rapport/experiments.py`, résultats dans `results.json`).')
    d.h3('Protocole de validation en émulation (démonstration)')
    d.numbered([
        'Lancer `sudo python3 src/top/launcher.py`, choisir la topologie, **Check network**, puis **Simulate**.',
        'Relever l\'identifiant et la clé dans la barre d\'état du visualiseur.',
        'Mesure initiale : Outils › **Measure all** (CSV dans `src/top/data/results/`).',
        'Appliquer le plan : `planner.py channels topo.json --apply ID KEY`, puis lancer '
        '`intelligent_wifi.py ID KEY` et cliquer **Balance load**.',
        'Nouvelle mesure **Measure all** ; comparer débit, perte et RSSI avant / après ; entraîner `main.py` '
        'sur l\'ensemble des CSV.',
    ])


# ============================================================== report ====
def build_report():
    d = Doc(TITLE, 'Réseau Wi-Fi intelligent — Rapport technique')
    d.cover('Rapport technique · Mini-projet', TITLE, SUB, COVER_LINES, 'Décembre 2026')

    d.h1('Résumé', numbered=False, new_page=False)
    d.p('Ce rapport présente la conception, l\'émulation et l\'optimisation par intelligence artificielle d\'un '
        'réseau Wi-Fi d\'entreprise. Le réseau est dessiné dans un éditeur graphique, exécuté dans Mininet-WiFi '
        'avec une vraie pile Linux (hostapd, wpa_supplicant, FreeRADIUS, DHCP, Open vSwitch), segmenté en VLAN '
        'par profil d\'utilisateur et sécurisé (WPA3-Enterprise, ACL, DMZ, PAT). Une chaîne d\'IA génère des '
        'données radio, entraîne une forêt aléatoire qui prédit les zones de mauvais service, optimise le '
        'placement des points d\'accès, planifie les canaux et répartit les utilisateurs. Sur un scénario '
        'dégradé, le taux de mauvais service passe de %.0f %% à %.0f %% et la couverture à −67 dBm de %.0f %% à '
        '%.0f %% ; le classifieur atteint un F1 de %.2f contre %.2f pour un simple seuil de RSSI.'
        % (B['ablation']['Disposition actuelle']['poor_rate_pct'],
           B['ablation']['Placement + plan de canaux']['poor_rate_pct'],
           B['ablation']['Disposition actuelle']['coverage_pct'],
           B['ablation']['Placement + plan de canaux']['coverage_pct'],
           B['models']['Random forest (projet)']['f1'][0],
           B['models']['Seuil RSSI < -72 dBm (référence)']['f1'][0]), align='justify')
    d.p('**Mots-clés :** Wi-Fi 802.11, Mininet-WiFi, segmentation VLAN, WPA3, RADIUS, random forest, '
        'planification radio, allocation de canaux, équilibrage de charge.')
    d.h1('Abstract', numbered=False, new_page=False)
    d.p('This report presents the design, emulation and AI-driven optimisation of an enterprise Wi-Fi network. '
        'The network is drawn in a graphical editor, run in Mininet-WiFi on a real Linux stack, segmented into '
        'VLANs and secured with WPA3-Enterprise, ACLs, a DMZ and PAT. An AI pipeline predicts poor-service '
        'areas with a random forest, optimises access-point placement, plans channels and balances users '
        'across access points; the gains are measured on held-out positions.', italic=True, align='justify')
    d.page_break()
    d.toc()

    d.h1('Liste des abréviations', numbered=False, new_page=False)
    d.table(['Sigle', 'Signification', 'Sigle', 'Signification'], [
        ['AP', 'Point d\'accès (Access Point)', 'PAT / NAT', 'Traduction de ports / d\'adresses'],
        ['SSID', 'Nom de réseau Wi-Fi', 'ACL', 'Liste de contrôle d\'accès'],
        ['BSSID', 'Adresse MAC d\'un SSID sur un AP', 'DMZ', 'Zone démilitarisée'],
        ['RSSI', 'Puissance du signal reçu (dBm)', 'OVS', 'Open vSwitch'],
        ['SINR', 'Rapport signal / (interférence + bruit)', 'SDN', 'Réseau défini par logiciel'],
        ['WPA2/3', 'Wi-Fi Protected Access 2/3', 'RF', 'Random forest (forêt aléatoire)'],
        ['PSK / SAE', 'Clé pré-partagée / Simultaneous Authentication of Equals', 'F1', 'Moyenne harmonique '
         'précision / rappel'],
        ['EAP / PEAP', 'Extensible Authentication Protocol / Protected EAP', 'AUC', 'Aire sous la courbe ROC'],
        ['RADIUS', 'Serveur d\'authentification 802.1X', 'API', 'Interface de programmation'],
        ['VLAN', 'Réseau local virtuel (802.1Q)', 'JSON-RPC', 'Appel de procédure distante en JSON'],
    ], None, [2.2, 6.1, 2.2, 6.1], size=9)

    # ------------------------------------------------------------ 1 ----
    d.h1('Introduction générale')
    d.h2('Contexte')
    d.p('Le Wi-Fi est devenu l\'accès principal au réseau d\'entreprise : postes portables, téléphones, '
        'visioconférence, objets connectés. Un mauvais déploiement se traduit par des zones mortes, des '
        'points d\'accès saturés et de l\'interférence entre canaux, alors que les outils de planification '
        'professionnels sont coûteux. Le projet explore comment l\'intelligence artificielle peut assister '
        'l\'ingénieur réseau dans la conception et l\'exploitation d\'un tel réseau.', align='justify')
    d.h2('Problématique')
    d.callout('Problématique', '**Comment l\'IA peut-elle aider à optimiser la couverture, la capacité et les '
              'performances d\'un réseau Wi-Fi d\'entreprise ?**')
    d.h2('Objectifs et correspondance avec le rapport')
    d.table(['#', 'Objectif du sujet', 'Réalisation', 'Section'], [
        ['1', 'Analyser les besoins de couverture et de capacité', 'Zones, profils, calcul du nombre d\'AP', '3'],
        ['2', 'Concevoir un réseau avec segmentation des utilisateurs', '3 SSID → 5 VLAN, routeur, DMZ', '4.1–4.2'],
        ['3', 'Prendre en compte sécurité, authentification, performance', 'WPA3-Ent + RADIUS, ACL, PAT, plan RF',
         '4.3–4.4'],
        ['4', 'Collecter RSSI, débit, nombre d\'utilisateurs, qualité', 'API de mesures, Measure all, dataset',
         '5.4, 6.2'],
        ['5', 'Identifier / prédire les zones de mauvaise qualité', 'Forêt aléatoire + heatmap', '6.6'],
        ['6', 'Stratégie de choix de canal / répartition', 'Coloration de graphe, équilibrage de charge', '6.8–6.9'],
        ['7', 'Évaluer l\'amélioration obtenue', 'Ablation avant / après sur points de test', '6.10, 7'],
    ], 'Objectifs du sujet et sections correspondantes', [0.8, 6.0, 6.4, 1.8], align='llll')
    d.h2('Démarche et organisation du document')
    d.p('La démarche suit le cycle d\'un projet d\'ingénierie : état de l\'art (chapitre 2), analyse des '
        'besoins (3), conception (4), mise en œuvre dans l\'émulateur (5), partie IA (6), comparaison et '
        'discussion (7), conclusion (8). Les annexes listent les livrables, les commandes de reproduction et la '
        'bibliographie. Un second document, le **Guide du code et de l\'architecture**, explique le logiciel '
        'module par module.', align='justify')

    # ------------------------------------------------------------ 2 ----
    d.h1('État de l\'art')
    d.h2('Normes IEEE 802.11')
    d.table(['Norme', 'Nom', 'Année', 'Bandes', 'Débit max. théorique', 'Canal max.', 'Apports clés'], [
        ['802.11b', '—', '1999', '2,4 GHz', '11 Mbit/s', '22 MHz', 'DSSS/CCK'],
        ['802.11a', '—', '1999', '5 GHz', '54 Mbit/s', '20 MHz', 'OFDM'],
        ['802.11g', '—', '2003', '2,4 GHz', '54 Mbit/s', '20 MHz', 'OFDM en 2,4 GHz'],
        ['802.11n', 'Wi-Fi 4', '2009', '2,4 / 5 GHz', '600 Mbit/s', '40 MHz', 'MIMO 4×4, agrégation'],
        ['802.11ac', 'Wi-Fi 5', '2013', '5 GHz', '6,9 Gbit/s', '160 MHz', 'MU-MIMO descendant, 256-QAM'],
        ['802.11ax', 'Wi-Fi 6/6E', '2021', '2,4 / 5 / 6 GHz', '9,6 Gbit/s', '160 MHz', 'OFDMA, 1024-QAM, BSS '
         'coloring, TWT'],
        ['802.11be', 'Wi-Fi 7', '2024', '2,4 / 5 / 6 GHz', '≈46 Gbit/s', '320 MHz', '4096-QAM, Multi-Link '
         'Operation'],
    ], 'Comparaison des normes Wi-Fi', [1.8, 1.8, 1.3, 2.4, 2.6, 1.8, 4.9], size=9)
    d.p('**Choix :** l\'émulateur simule 802.11g par défaut (mode `g`) ; c\'est suffisant pour étudier la '
        'couverture, les canaux et la charge, qui sont les objectifs du projet. Les débits absolus sont '
        'donc plus faibles qu\'en Wi-Fi 6, mais les **comparaisons relatives** restent valables. Le code gère '
        'déjà 5 GHz (`set_band`, canaux 36–161).')
    d.h2('Bandes de fréquences et canaux')
    d.table(['Critère', '2,4 GHz', '5 GHz', '6 GHz'], [
        ['Canaux de 20 MHz sans recouvrement', '3 (1, 6, 11)', '≈19 à 25 selon le pays', 'jusqu\'à 59 (24 en '
         'Europe)'],
        ['Portée / traversée des murs', 'Meilleure', 'Moyenne', 'Plus faible'],
        ['Interférences', 'Fortes (Bluetooth, micro-ondes, voisins)', 'Moyennes, DFS radar', 'Faibles'],
        ['Usage recommandé', 'Couverture, objets connectés', 'Capacité, voix / vidéo', 'Très haute densité'],
    ], 'Comparaison des bandes', [4.6, 4.0, 4.0, 4.0])
    d.p('La rareté des canaux en 2,4 GHz explique pourquoi l\'allocation de canaux est un problème de '
        '**coloration de graphe** : avec plus de 3 AP qui s\'entendent, un conflit est inévitable.')
    d.h2('Modèles de propagation intérieure')
    d.table(['Modèle', 'Principe', 'Précision', 'Coût', 'Usage dans le projet'], [
        ['Espace libre (Friis)', 'PL = 20 log(4πdf/c)', 'Faible en intérieur', 'Nul', 'Terme PL(1 m)'],
        ['!Log-distance', 'PL(d0) + 10 n log(d/d0) + Xσ', 'Moyenne (n ajusté)', 'Faible',
         '**Retenu** (n = 3,2, σ = 3 dB)'],
        ['ITU-R P.1238', 'Log-distance + pertes par étage', 'Moyenne', 'Faible', 'Alternative'],
        ['!Multi-murs (COST 231)', 'Ajoute la perte de chaque mur traversé', 'Bonne', 'Faible',
         '**Retenu** (murs par matériau)'],
        ['Lancer de rayons', 'Réflexions et diffractions', 'Très bonne', 'Élevé', 'Non (trop coûteux)'],
        ['Apprentissage automatique', 'Régression sur mesures', 'Bonne si données', 'Moyen', 'Perspective'],
    ], 'Modèles de propagation', [3.4, 4.4, 2.6, 1.6, 4.6], size=9)
    d.h2('Sécurité et authentification Wi-Fi')
    d.table(['Mécanisme', 'Authentification', 'Chiffrement', 'Faiblesses connues', 'Usage'], [
        ['Ouvert', 'Aucune', 'Aucun', 'Écoute triviale', 'Portail invité seulement'],
        ['WEP / WPA-TKIP', 'Clé partagée', 'RC4', 'Cassés', 'À proscrire'],
        ['WPA2-PSK', 'Clé partagée', 'AES-CCMP', 'Attaque hors ligne du handshake, KRACK (corrigé)',
         'Invités, petits sites'],
        ['WPA3-SAE', 'SAE (Dragonfly)', 'AES-CCMP/GCMP, PMF obligatoire', 'Canaux auxiliaires Dragonblood '
         '(corrigés)', 'Remplaçant du PSK'],
        ['!WPA2/3-Enterprise', '802.1X + RADIUS, identité par utilisateur', 'AES, clés par session',
         'Dépend du certificat serveur', '**Employés**'],
    ], 'Comparaison des modes de sécurité', [3.0, 3.4, 3.0, 4.0, 3.2], size=9)
    d.table(['Méthode EAP', 'Identifiants client', 'Certificat serveur', 'Certificat client', 'Commentaire'], [
        ['!PEAP-MSCHAPv2', 'Identifiant + mot de passe', 'Oui', 'Non', '**Par défaut** : simple à déployer'],
        ['EAP-TTLS', 'Identifiant + mot de passe', 'Oui', 'Non', 'Plus flexible côté serveur'],
        ['EAP-TLS', 'Certificat', 'Oui', 'Oui', 'Le plus sûr, nécessite une PKI'],
    ], 'Méthodes EAP prises en charge', [3.2, 3.8, 2.6, 2.6, 4.4], size=9)
    d.h2('Outils de simulation et d\'émulation')
    d.table(['Outil', 'Type', 'Pile réseau', 'Wi-Fi', 'Sécurité réelle', 'Licence', 'Verdict'], [
        ['ns-3', 'Simulateur à événements discrets', 'Modèles', 'Très détaillé (PHY/MAC)', 'Non', 'Libre',
         'Excellent pour la PHY, pas pour la configuration réelle'],
        ['OMNeT++ / INET', 'Simulateur', 'Modèles', 'Détaillé', 'Non', 'Libre (académique)', 'Idem'],
        ['Cisco Packet Tracer', 'Simulateur pédagogique', 'Simplifiée', 'Basique', 'Partielle', 'Gratuit',
         'Pas d\'API, pas d\'IA possible'],
        ['GNS3', 'Émulateur', 'Images réelles', 'Non', 'Oui (filaire)', 'Libre', 'Sans Wi-Fi'],
        ['!Mininet-WiFi', 'Émulateur', 'Noyau Linux réel', 'mac80211_hwsim + wmediumd', 'hostapd, '
         'wpa_supplicant, RADIUS', 'Libre', '**Retenu**'],
        ['Ekahau / Hamina', 'Planification prédictive', '—', 'Heatmaps', '—', 'Commercial', 'Référence '
         'industrielle de la planification'],
    ], 'Comparaison des outils', [2.6, 2.7, 2.2, 2.6, 2.6, 1.7, 2.8], size=8.5)
    d.h2('L\'intelligence artificielle appliquée au Wi-Fi')
    d.table(['Problème', 'Approche classique', 'Approches IA', 'Références / produits'], [
        ['Prédiction de couverture', 'Modèles empiriques, site survey', 'Régression / classification sur '
         'mesures (RF, réseaux de neurones)', 'Seretis & Sarris (2022)'],
        ['Localisation', 'Trilatération', 'Empreintes RSSI + k-NN', 'RADAR, Bahl & Padmanabhan (2000)'],
        ['Allocation de canaux', 'Plan manuel 1/6/11', 'Coloration pondérée, choix distribué, RL',
         'Mishra et al. (2005) ; Leith & Clifford (2006)'],
        ['Association / charge', 'Signal le plus fort', 'Contrôle d\'association équitable, steering 802.11k/v',
         'Bejerano et al. (2004)'],
        ['Gestion radio automatique', 'Réglage manuel', 'RRM, AirMatch, assistants IA', 'Cisco RRM, HPE Aruba '
         'AirMatch, Juniper Mist'],
        ['Optimisation MAC / PHY', 'Paramètres fixes', 'Apprentissage par renforcement', 'Szott et al. (2022), '
         'survey'],
    ], 'Panorama de l\'IA pour les réseaux Wi-Fi', [3.2, 3.4, 5.0, 5.0], size=9)
    d.h2('Synthèse et positionnement du projet')
    d.p('Les solutions industrielles (RRM, AirMatch, Mist) sont fermées et liées à un matériel ; les '
        'simulateurs académiques modélisent finement la PHY mais n\'exécutent pas une configuration réelle. Le '
        'projet se positionne entre les deux : un **émulateur avec une vraie pile Linux** (configuration '
        'réelle de sécurité, VLAN, DHCP) piloté par une **API ouverte** sur laquelle des modules d\'IA '
        'mesurent, prédisent et agissent. Les techniques d\'IA retenues sont volontairement explicables '
        '(forêt aléatoire, recherche locale, coloration, score avec hystérésis) et comparées à une référence.',
        align='justify')

    # ------------------------------------------------------------ 3 ----
    d.h1('Analyse des besoins de couverture et de capacité')
    d.h2('Site et hypothèses')
    d.p('Le site d\'étude est le plateau de bureaux du fichier `office_baseline.json` : environ **43 m × 25 m '
        '(≈1 090 m²)**, divisé par 8 murs en béton (8 à 12 dB) en bureaux ouest, sanitaires, salle de '
        'conférence et local technique. Le laboratoire d\'entreprise complet compte 7 AP et 10 stations.')
    d.table(['Zone', 'Usage', 'Densité', 'Exigence'], [
        ['Open space ouest', 'Postes de travail, visioconférence', 'Élevée', '≥ −67 dBm, ≥ 10 Mbit/s par client'],
        ['Salle de conférence', 'Réunions, présentations', 'Pics de charge', 'Capacité (plusieurs clients '
         'simultanés)'],
        ['Bureaux est', 'Postes fixes', 'Moyenne', '≥ −67 dBm'],
        ['Couloirs, sanitaires', 'Itinérance', 'Faible', 'Continuité de service (≥ −72 dBm)'],
        ['Local technique', 'Serveurs filaires', '—', 'Pas d\'AP obligatoire'],
    ], 'Besoins par zone', [3.6, 4.4, 2.6, 6.0])
    d.h2('Profils d\'utilisateurs')
    d.table(['Profil', 'Équipements', 'Accès requis', 'Authentification', 'Priorité'], [
        ['Employé (staff)', 'Portable, téléphone', 'Serveurs internes, Internet', 'WPA3-Enterprise (compte)',
         'Haute'],
        ['Administrateur', 'Portable', 'Tout le réseau', 'WPA3-Enterprise (rang élevé)', 'Haute'],
        ['Invité', 'Téléphone', 'Internet seulement, isolé', 'WPA2-PSK', 'Basse'],
        ['Serveurs', 'Filaire', 'Rendre le service', '—', 'Haute'],
        ['Public (Internet)', '—', 'Site web en DMZ seulement', '—', '—'],
    ], 'Profils et droits', [3.0, 3.2, 3.8, 3.8, 2.0])
    d.h2('Calcul de capacité')
    d.p('En 802.11g, le débit PHY maximal est de 54 Mbit/s ; après en-têtes MAC, accusés de réception et TCP, '
        'le débit utile est d\'environ 60 %, soit **≈32 Mbit/s par AP**, partagé entre ses clients. Avec un '
        'objectif de 10 Mbit/s par client actif :')
    d.code('clients actifs par AP ≈ 32 / 10 ≈ 3\n'
           'AP nécessaires (capacité) = ⌈ clients actifs simultanés / 3 ⌉ = ⌈ 10 / 3 ⌉ = 4\n'
           'AP nécessaires (couverture) : 4 AP de 14–15 dBm couvrent 100 % du plateau à −67 dBm (scénario A)\n'
           '→ dimensionnement = max(capacité, couverture) = 4 AP ; le laboratoire en déploie 7 (marge, salle de '
           'conférence)')
    d.p('Cette valeur de 3 clients est exactement la constante `CAPACITY = 3` de l\'add-on intelligent : au-delà, '
        'un AP est pénalisé dans le score d\'association.')
    d.h2('Exigences fonctionnelles et non fonctionnelles')
    d.table(['Type', 'Exigence', 'Indicateur', 'Cible'], [
        ['Couverture', 'Signal suffisant partout où il y a des postes', '% de points ≥ −67 dBm', '≥ 95 %'],
        ['Performance', 'Débit suffisant pour la visioconférence', '% de points < 10 Mbit/s', '≤ 5 %'],
        ['Capacité', 'Pas d\'AP saturé', 'Clients max par AP ; équité de Jain', '≤ 5 ; ≥ 0,9'],
        ['Interférence', 'AP voisins sur des canaux différents', 'Paires co-canal audibles', '0'],
        ['Sécurité', 'Authentification individuelle des employés', 'SSID entreprise', 'WPA3-Enterprise'],
        ['Segmentation', 'Invités isolés du réseau interne', 'ACL testées', '100 % bloqué'],
        ['Exploitabilité', 'Vérification automatique au démarrage', 'Rapport [PASS]/[FAIL]', 'Chaque exécution'],
    ], 'Exigences et indicateurs de réussite', [2.6, 5.6, 4.6, 3.8])

    # ------------------------------------------------------------ 4 ----
    d.h1('Conception de l\'architecture réseau')
    d.h2('Architecture globale')
    d.figure(f('arch_reseau.png'), 'Schéma d\'architecture du réseau Wi-Fi d\'entreprise (laboratoire 7 AP).', 16.5)
    d.p('Architecture en étoile autour d\'un commutateur Open vSwitch unique `s1` (mode standalone : '
        'commutateur à apprentissage, sans contrôleur). Les AP sont reliés à `s1` par des trunks 802.1Q ; un '
        'routeur Linux `r1` (router-on-a-stick) porte les passerelles de tous les VLAN et assure le filtrage, '
        'la DMZ et la traduction d\'adresses vers l\'hôte Internet `hwan`.', align='justify')
    d.table(['Équipement', 'Rôle', 'Logiciel', 'Connexion'], [
        ['ap1…ap7', 'Points d\'accès, 3 SSID chacun', 'hostapd (OVSKernelAP)', 'Trunk vers s1'],
        ['s1', 'Commutation 802.1Q', 'Open vSwitch, fail-mode standalone', 'Cœur de l\'étoile'],
        ['r1', 'Routage inter-VLAN, ACL, DMZ, PAT', 'Linux, iptables', 'Trunk vers s1 + r1-wan'],
        ['h_radius', 'Authentification 802.1X', 'FreeRADIUS', 'Access vers s1'],
        ['h1', 'Serveur interne', 'Linux', 'Access VLAN serveurs'],
        ['web1', 'Serveur web public', 'python http.server', 'Access VLAN 60 (DMZ)'],
        ['hwan', 'Internet simulé', 'Linux', 'Lien WAN de r1'],
        ['sta1…sta10', 'Clients Wi-Fi', 'wpa_supplicant, client DHCP', 'Sans fil'],
    ], 'Inventaire des équipements', [2.6, 5.0, 4.6, 4.4])
    d.h2('Segmentation des utilisateurs : SSID et VLAN')
    d.table(['VLAN', 'Nom', 'Sous-réseau', 'SSID', 'Sécurité', 'Politique'], [
        ['10', 'staff', '192.168.10.0/24', 'Staff', 'WPA3-Enterprise', 'Serveurs internes + Internet'],
        ['20', 'guest', '192.168.20.0/24', 'Guest', 'WPA2-PSK, isolation clients', 'Internet seulement'],
        ['30', 'servers', '192.168.30.0/24', '—', '—', 'Joignable depuis staff / admin'],
        ['40', 'admin', '192.168.40.0/24', 'Admin', 'WPA3-Enterprise', 'Accès complet'],
        ['60', 'dmz', '192.168.60.0/24', '—', '—', 'Ne peut ouvrir aucune connexion vers l\'intérieur'],
    ], 'Plan de segmentation (VLAN 20 et 60 conformes au laboratoire ; 10/30/40 : plan proposé)',
        [1.3, 1.8, 3.2, 1.8, 3.8, 4.7], size=9)
    d.p('**Justification :** un SSID par profil (et non un SSID par AP) permet l\'itinérance sans changer '
        'de réseau ; chaque SSID est associé à un VLAN, ce qui rend la segmentation applicable au niveau 3 '
        'par le routeur. Avec RADIUS, une règle peut aussi placer un utilisateur dans un VLAN selon ses '
        'attributs (rang, service). Le nombre de SSID est limité à 3 par AP : chaque SSID supplémentaire '
        'émet ses propres balises et consomme du temps d\'antenne.', align='justify')
    d.h2('Sécurité et authentification')
    d.h3('Authentification')
    d.p('Les employés utilisent WPA3-Enterprise avec FreeRADIUS. Les comptes et les règles sont stockés dans '
        '`auth.json` ; la **première règle qui correspond décide**, et **sans règle correspondante l\'accès '
        'est refusé** (refus par défaut). Exemple de règles par rang :')
    d.table(['Règle', 'Condition', 'SSID', 'Décision'], [
        ['exec-only', 'rank ≥ 4', 'Exec', 'Autoriser'],
        ['staff', 'rank ≥ 1', 'Staff', 'Autoriser'],
        ['(aucune)', '—', '—', 'Refuser'],
    ], 'Règles d\'accès RADIUS (exemple du dépôt)', [3.0, 4.6, 3.4, 5.6])
    d.p('Les mots de passe des comptes non-EAP sont hachés en PBKDF2-SHA256 (100 000 itérations) ; le '
        'secret RADIUS n\'est jamais enregistré dans la topologie (seulement le nom de la variable '
        'd\'environnement qui le contient).')
    d.h3('Filtrage, DMZ et traduction d\'adresses')
    d.table(['#', 'Règle sur r1 (première correspondance)', 'Objectif'], [
        ['1–7', 'ICMP vers chaque passerelle et 192.0.2.1', 'Diagnostic (ping de la passerelle)'],
        ['8', 'UDP 67', 'DHCP'],
        ['9', 'staff → h1', 'Serveur interne'],
        ['10', 'admin → tout', 'Administration'],
        ['11–12', 'tout → web1 TCP 80 / 443', 'Site web interne et public'],
        ['13', 'refuser → 192.0.2.1', 'Protéger l\'adresse publique du routeur'],
        ['14', 'refuser → 192.168.0.0/16', 'Aucun autre trafic inter-VLAN (isolation invités, DMZ)'],
        ['15–17', 'staff / guest / dmz → tout', 'Internet'],
    ], 'ACL du routeur r1 (politique par défaut : refuser)', [1.4, 7.4, 7.8])
    d.p('Ordre de traitement sur r1 : redirections de ports (`WIM-NAT-FWD`) et blocage DMZ (`WIM-DMZ`) '
        'avant l\'ACL (`WIM-FW`). Le PAT `internet` traduit staff, guest, admin et dmz vers l\'adresse WAN ; '
        'TCP 80/443 sur 192.0.2.1 est redirigé vers web1.')
    d.h2('Plan radiofréquence')
    d.table(['AP', 'Position (m)', 'Canal', 'Puissance', 'Mode'],
            [[a[0], '(%g ; %g)' % tuple(a[1]), str(a[2]), '%s dBm' % a[3], '802.11g'] for a in A['aps']],
            'Plan RF du plateau de référence (scénario A)', [2.4, 3.6, 2.2, 3.0, 5.4], align='lcccc')
    d.p('Les canaux 1, 6 et 11 sont les seuls sans recouvrement en 2,4 GHz. Avec 4 AP qui s\'entendent tous, '
        'une paire partage forcément un canal (ap1 et ap4) : le chapitre 6 montre comment l\'optimiseur '
        'l\'élimine en éloignant ces deux AP.')
    d.h2('Justification des choix techniques')
    d.table(['Domaine', 'Choix', 'Alternatives', 'Justification'], [
        ['Plateforme', 'Mininet-WiFi', 'ns-3, Packet Tracer, GNS3', 'Vraie pile Linux, vrais hostapd / '
         'RADIUS / DHCP, API Python, gratuit'],
        ['Commutation', 'OVS standalone', 'Contrôleur SDN Ryu', 'Topologie sans boucle : un commutateur à '
         'apprentissage suffit ; le contrôleur (src/wifi/sdn_controller.py) reste optionnel'],
        ['Routage', 'Routeur Linux + iptables', 'FRRouting, routeur virtuel', 'Un seul routeur : pas besoin de '
         'protocole de routage dynamique'],
        ['Authentification', 'WPA3-Ent + FreeRADIUS', 'WPA2-PSK, serveur EAP interne', 'Identité individuelle, '
         'révocation par compte, règles par attribut'],
        ['Méthode EAP', 'PEAP', 'EAP-TLS', 'Pas de PKI client à déployer ; TLS reste disponible'],
        ['DHCP', 'dnsmasq', 'Kea, ISC dhcpd, udhcpd', 'Léger, plusieurs instances par hôte possibles'],
        ['Propagation', 'Log-distance + murs', 'Lancer de rayons', 'Même modèle que Mininet-WiFi, rapide'],
        ['Modèle IA', 'Forêt aléatoire', 'Réseau de neurones, boosting', 'Robuste, explicable, peu de données, '
         'export JSON sûr'],
        ['Format du modèle', 'JSON', 'pickle, joblib', 'Le chargement d\'un fichier ne peut exécuter de code'],
        ['Accès programmatique', 'JSON-RPC sur 127.0.0.1 + clé', 'REST HTTP', 'Simple, local, une clé par '
         'simulation (hachée dans le registre)'],
    ], 'Choix techniques justifiés', [2.6, 3.2, 3.6, 7.2], size=9)

    # ------------------------------------------------------------ 5 ----
    d.h1('Mise en œuvre dans l\'émulateur')
    d.h2('Chaîne d\'outils')
    d.table(['Composant', 'Rôle'], [
        ['Mininet-WiFi', 'Crée les stations, AP et liens dans des espaces de noms réseau Linux'],
        ['mac80211_hwsim + wmediumd', 'Radios simulées par le noyau et médium sans fil'],
        ['Open vSwitch', 'AP et commutateurs (VLAN 802.1Q)'],
        ['hostapd / wpa_supplicant', 'Côté AP / côté station : SSID, WPA2/3, 802.1X'],
        ['FreeRADIUS', 'Serveur d\'authentification'],
        ['dnsmasq', 'DHCP par VLAN'],
        ['iptables', 'ACL, DMZ, NAT/PAT sur le routeur'],
        ['Python 3 / Tkinter', 'Lanceur, éditeur, visualiseur 3D, API, IA'],
    ], 'Logiciels utilisés', [5.0, 11.6])
    d.h2('Flux de travail')
    d.figure(f('demarrage.png'), 'Étapes du démarrage d\'une simulation.', 16.5)
    d.numbered([
        '**Lanceur** : contrôle du système (F1), choix de la topologie.',
        '**Éditeur** : dessin des équipements, murs et liens ; SSID, VLAN, DHCP, comptes ; enregistrement JSON.',
        '**Check network** : liste tout ce qui empêcherait la simulation (portées, IP, VLAN non tagués, mots '
        'de passe trop courts…).',
        '**Simulation** : construction, configuration en 10 étapes, attente de l\'association et du DHCP, '
        'validation automatique.',
        '**Visualiseur** : déplacement des stations, liens et signal en direct, terminal CLI, outils de mesure.',
        '**Mesure, automatisation, IA** : CSV, add-ons, planificateur.',
    ])
    d.h2('Fichiers de configuration et de simulation (livrable)')
    d.table(['Fichier', 'Contenu'], [
        ['`src/top/resources/office_baseline.json`', 'Plateau de référence : 4 AP, 3 stations, 1 hôte, 8 murs'],
        ['`src/top/resources/topology*.json`', 'Exemples : DHCP, VLAN, pare-feu, authentification, routines'],
        ['`src/top/data/topologies/*.json` (local)', 'Laboratoire 7 AP / 10 stations (contient des secrets de '
         'démonstration, hors Git)'],
        ['`/tmp/wim-config-*/`', 'Fichiers générés à l\'exécution : hostapd.conf, wpa_supplicant, RADIUS, DHCP'],
        ['`src/top/data/logs/simulation.log`', 'Journal complet de la simulation'],
        ['`docs/rapport/experiments.py`, `results.json`', 'Expériences IA de ce rapport'],
    ], 'Fichiers fournis', [6.6, 10.0])
    d.h2('Collecte des mesures')
    d.p('L\'API du simulateur expose `get_measures(appareil, types)` ; chaque mesure est horodatée et typée :')
    d.table(['Appareil', 'Mesures disponibles'], [
        ['Station', 'rssi, association, bitrate, ping, packet_loss, throughput (iperf TCP), jitter (iperf UDP), '
         'retries, position, ip, traffic'],
        ['AP', 'clients, channel, txpower, noise, airtime (occupation %), traffic, retries, flows'],
        ['Routeur', 'routes, firewall, dhcp_leases, traffic, ping'],
        ['Commutateur / contrôleur', 'ports, flows, controller, connections'],
    ], 'Mesures disponibles (MEASURE_KINDS)', [3.6, 13.0])
    d.p('L\'outil **Measure all** écrit une ligne par station : `run_id`, horodatage, position, statut, AP, '
        'BSSID, canal, RSSI rapporté et modélisé, nombre de clients, débit TCP, latence et perte. Ces colonnes '
        'couvrent exactement les mesures demandées : RSSI, débit, nombre d\'utilisateurs et qualité de '
        'connexion.')
    d.h2('Validation automatique et retour d\'expérience')
    d.p('Chaque démarrage vérifie, couche par couche : préparation des AP (chaque SSID en mode AP), '
        'association, adresse IPv4, passerelle, puis pings entre toutes les paires. Cette validation a permis de '
        'diagnostiquer un incident réel :')
    d.callout('Incident résolu : seuls les premiers SSID étaient diffusés', [
        '**Symptôme :** 0/10 stations associées ; les 2ᵉ et 3ᵉ SSID de chaque AP n\'étaient pas entendus.',
        '**Cause :** NetworkManager prenait en charge les interfaces créées par hostapd (`apN-wlan1-1`, `-2`) '
        'et les repassait en mode station.',
        '**Correction :** règle udev temporaire `NM_UNMANAGED=1` limitée aux radios simulées, installée dans '
        '`/run/udev/rules.d/` au démarrage et retirée à l\'arrêt. Résultat : 10/10 stations associées.'],
        color='FDF0E6', edge='F47230')

    # ------------------------------------------------------------ 6 ----
    chapter_ai(d)

    # ------------------------------------------------------------ 7 ----
    d.h1('Comparaison et discussion critique')
    d.h2('Bilan des objectifs')
    b0, b3 = B['ablation']['Disposition actuelle'], B['ablation']['Placement + plan de canaux']
    bal = A['balancing']
    d.table(['Indicateur', 'Cible', 'Avant (B)', 'Après (B)', 'Atteint ?'], [
        ['Couverture ≥ −67 dBm', '≥ 95 %', pct(b0['coverage_pct']), pct(b3['coverage_pct']), 'Presque'],
        ['Points < 10 Mbit/s', '≤ 5 %', pct(b0['poor_rate_pct']), pct(b3['poor_rate_pct']), 'Oui'],
        ['Paires co-canal audibles', '0', str(b0['cochannel_pairs']), str(b3['cochannel_pairs']), 'Oui'],
        ['Équité de Jain (14 stations, A)', '≥ 0,9', fmt(bal['Signal le plus fort (sans charge)']['jain'], 2),
         fmt(bal['Balance load (8 dB/client)']['jain'], 2), 'Oui'],
        ['Clients max par AP (A)', '≤ 5', str(bal['Signal le plus fort (sans charge)']['max_load']),
         str(bal['Balance load (8 dB/client)']['max_load']), 'Oui'],
        ['F1 détection zones mauvaises (B)', '> référence', fmt(B['models']['Seuil RSSI < -72 dBm (référence)']
                                                                ['f1'][0], 2),
         fmt(B['models']['Random forest (projet)']['f1'][0], 2), 'Oui'],
    ], 'Indicateurs avant / après', [5.0, 2.4, 2.6, 2.6, 2.4], align='lcccc')
    d.h2('Comparaison avec les approches existantes')
    d.table(['Critère', 'Plan manuel', 'Outil prédictif commercial', 'RRM constructeur', 'Ce projet'], [
        ['Couverture', 'Expérience de l\'ingénieur', 'Heatmaps précises', 'Ajustement de puissance',
         'Heatmap + P(mauvais) + placement'],
        ['Canaux', '1/6/11 manuel', 'Plan proposé', 'DCA automatique', 'Coloration + règles live'],
        ['Charge', 'Aucun', 'Estimation', 'Steering client', 'Score signal − charge + hystérésis'],
        ['Validation', 'Site survey', 'Survey', 'Télémétrie', 'Émulation réelle + validation auto'],
        ['Coût / ouverture', 'Faible / —', 'Élevé / fermé', 'Lié au matériel', 'Gratuit / code ouvert'],
        ['Réalisme radio', 'Terrain', 'Élevé', 'Terrain', 'Modèle (limite principale)'],
    ], 'Positionnement', [2.6, 3.0, 3.6, 3.2, 4.2], size=9)
    d.h2('Discussion')
    d.bullets([
        ('Ce qui fonctionne :', 'l\'IA détecte des zones mauvaises qu\'un seuil de RSSI ne voit pas '
         '(interférence), et les décisions qu\'elle propose (placement, canaux, répartition) améliorent tous '
         'les indicateurs ; tout est reproductible.'),
        ('Ce qui reste à prouver :', 'les gains sont mesurés sur le modèle radio. La prochaine étape est de '
         'confirmer les mêmes tendances avec des mesures iperf dans l\'émulateur (protocole en 6.11) puis, '
         'idéalement, sur un vrai site.'),
        ('Points ouverts techniques :', 'une défaillance hostapd sur ap6 n\'a pas été reproduite après la '
         'correction ; les pings bloqués volontairement par l\'ACL apparaissent encore comme [FAIL] dans la '
         'validation.'),
    ])

    # ------------------------------------------------------------ 8 ----
    d.h1('Conclusion et perspectives')
    d.p('Le projet répond à la problématique en montrant trois apports concrets de l\'IA : **prédire** les '
        'zones de mauvais service mieux qu\'un seuil de signal, **planifier** le placement et les canaux des '
        'AP, et **répartir** les utilisateurs pour éviter la saturation. Sur un déploiement naïf, la '
        'combinaison de ces leviers ramène le taux de mauvais service de %.0f %% à %.0f %%. L\'architecture '
        'proposée segmente les utilisateurs en VLAN, authentifie les employés individuellement et protège le '
        'réseau interne, le tout exécuté sur une vraie pile Linux et vérifié automatiquement.'
        % (b0['poor_rate_pct'], b3['poor_rate_pct']), align='justify')
    d.h2('Perspectives')
    d.bullets([
        'Ré-entraîner le modèle sur des mesures live et étendre les variables à la charge et à l\'occupation.',
        'Passer en bi-bande (5 GHz, 802.11n/ac) pour supprimer les conflits de canaux restants.',
        'Remplacer la recherche locale par un recuit simulé ou un algorithme génétique, avec zones interdites.',
        'Apprentissage par renforcement pour l\'auto-pilote (récompense : débit minimal et équité).',
        'Contrôleur SDN pour orienter le trafic selon la charge ; FRRouting pour un site multi-routeurs.',
        'Liste « blocages attendus » dans la validation pour distinguer politique de sécurité et panne.',
    ])

    # --------------------------------------------------------- annexes ----
    d.start_annexes()
    d.h1('Livrables attendus et emplacement')
    d.table(['Livrable demandé', 'Où le trouver'], [
        ['Schéma d\'architecture réseau clair et légendé', 'Figure 1 (§4.1) ; Guide, figure d\'architecture '
         'logicielle'],
        ['Fichiers de configuration et/ou de simulation', '`src/top/resources/*.json`, §5.3'],
        ['Jeu de données ou méthode de collecte / génération', '§6.2 ; `planner.py dataset` ; Measure all'],
        ['Code source de la partie IA', '`src/ai/` (planner, forest, main), `src/wifi/intelligent_wifi.py`'],
        ['Prétraitement et choix du modèle', '§6.3 et §6.4'],
        ['Résultats expérimentaux (tableaux / graphiques)', '§6.6 à §6.10 ; `docs/rapport/results.json`'],
        ['Comparaison et discussion critique', '§6.11 et chapitre 7'],
        ['Rapport technique', 'Ce document'],
        ['Présentation orale avec démonstration', 'Protocole de démonstration §6.11'],
    ], 'Correspondance avec les livrables', [7.0, 9.6])
    d.h1('Commandes de reproduction')
    d.code('# Installation (Ubuntu / Arch)\n./install_deps.sh\n\n'
           '# Lancer l\'application (root : espaces de noms et radios)\nsudo python3 src/top/launcher.py\n\n'
           '# Rapport IA hors ligne\npython3 src/ai/planner.py report src/top/resources/office_baseline.json\n\n'
           '# Expériences de ce rapport (scikit-learn, numpy, matplotlib)\npython3 docs/rapport/experiments.py\n\n'
           '# Add-on intelligent sur une simulation en cours\npython3 src/wifi/intelligent_wifi.py <ID> <CLE>\n\n'
           '# Classifieur sur mesures réelles\npython3 src/ai/main.py src/top/data/results/<mesures>.csv')
    d.h1('Bibliographie', numbered=False)
    refs = [
        'IEEE Std 802.11-2020, Wireless LAN Medium Access Control (MAC) and Physical Layer (PHY) Specifications.',
        'IEEE Std 802.1Q-2022, Bridges and Bridged Networks (VLAN) ; IEEE Std 802.1X-2020, Port-Based Network '
        'Access Control.',
        'Wi-Fi Alliance, WPA3 Specification, version 3, 2020.',
        'C. Rigney et al., RFC 2865 — Remote Authentication Dial In User Service (RADIUS), 2000 ; B. Aboba et al., '
        'RFC 3748 — Extensible Authentication Protocol (EAP), 2004.',
        'T. S. Rappaport, Wireless Communications: Principles and Practice, 2nd ed., Prentice Hall, 2002.',
        'ITU-R Recommendation P.1238, Propagation data and prediction methods for the planning of indoor radio '
        'communication systems.',
        'COST Action 231, Digital mobile radio towards future generation systems — Final report, European '
        'Commission, 1999.',
        'R. R. Fontes, S. Afzal, S. H. B. Brito, M. A. S. Santos, C. E. Rothenberg, « Mininet-WiFi: Emulating '
        'Software-Defined Wireless Networks », CNSM, 2015.',
        'B. Lantz, B. Heller, N. McKeown, « A Network in a Laptop: Rapid Prototyping for Software-Defined '
        'Networks », ACM HotNets, 2010.',
        'L. Breiman, « Random Forests », Machine Learning, 45(1), 5–32, 2001.',
        'F. Pedregosa et al., « Scikit-learn: Machine Learning in Python », JMLR, 12, 2825–2830, 2011.',
        'A. Mishra, S. Banerjee, W. Arbaugh, « Weighted coloring based channel assignment for WLANs », ACM '
        'SIGMOBILE MC2R, 9(3), 2005.',
        'D. J. Leith, P. Clifford, « A self-managed distributed channel selection algorithm for WLANs », '
        'RAWNET, 2006.',
        'Y. Bejerano, S.-J. Han, L. Li, « Fairness and load balancing in wireless LANs using association '
        'control », ACM MobiCom, 2004.',
        'P. Bahl, V. N. Padmanabhan, « RADAR: An in-building RF-based user location and tracking system », IEEE '
        'INFOCOM, 2000.',
        'S. Szott et al., « Wi-Fi Meets ML: A Survey on Improving IEEE 802.11 Performance With Machine '
        'Learning », IEEE Communications Surveys & Tutorials, 24(3), 2022.',
        'A. Seretis, C. D. Sarris, « An Overview of Machine Learning Techniques for Radiowave Propagation '
        'Modeling », IEEE Transactions on Antennas and Propagation, 70(6), 2022.',
        'R. Jain, D. Chiu, W. Hawe, « A Quantitative Measure of Fairness and Discrimination for Resource '
        'Allocation in Shared Computer Systems », DEC-TR-301, 1984.',
    ]
    for i, r in enumerate(refs, 1):
        d.p('[%d] %s' % (i, r), size=9.5, after=3)
    return d.save(os.path.join(RAP, 'Rapport_Technique_WiFi_Intelligent.docx'))


def build_ai_only():
    d = Doc('Partie IA — Réseau Wi-Fi intelligent', 'Réseau Wi-Fi intelligent — Partie intelligence artificielle')
    d.cover('Document détaillé · Partie IA', 'Partie intelligence artificielle',
            'Données, modèle, optimisation et évaluation — ' + TITLE, COVER_LINES, 'Décembre 2026')
    d.toc(levels='1-3')
    d.h = [5, 0, 0]          # même numérotation que dans le rapport (chapitre 6)
    chapter_ai(d, standalone=True)
    return d.save(os.path.join(RAP, 'Partie_IA_WiFi_Intelligent.docx'))


if __name__ == '__main__':
    print(build_report())
    print(build_ai_only())
