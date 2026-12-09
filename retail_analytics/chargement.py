"""Chargement des données depuis un dossier, commun à la ligne de commande et à l'application.

Un dossier de données suit toujours la même forme, réel (`data/raw/`) ou fictif (`data/fictif/`) :
les exports de la caisse dans `sumup/`, la table `correspondances.csv` et les fichiers
`inventaire-AAAA-MM-JJ.csv` à côté.
"""

import pandas as pd

from retail_analytics import controles, indicateurs, nettoyage, rayons, sumup


def preparer(dossier_export, chemin_correspondances):
    """Tables nettoyées, ventes catégorisées, et résultats des contrôles, depuis les fichiers."""
    propres = nettoyage.nettoyer(sumup.lire_export(dossier_export))
    correspondances = rayons.lire_correspondances(chemin_correspondances)
    resultats = controles.controler(propres)
    propres["ventes"] = rayons.rattacher_rayons(propres["ventes"], correspondances)
    return propres, resultats


def mois_a_detailler(choisi, complets, tickets):
    """Le mois demandé, sinon le dernier mois complet, sinon le dernier mois des ventes."""
    if choisi:
        return pd.Period(choisi, freq="M")
    if complets.any():
        return complets[complets].index.max()
    return indicateurs.mois_commercial(tickets["journee_commerciale"]).max()


def dernier_inventaire(dossier):
    """Le fichier d'inventaire le plus récent du dossier, ou None s'il n'y en a aucun.

    La date dans le nom suffit à les trier.
    """
    # glob liste les fichiers dont le nom suit le modèle ; * remplace n'importe quelle suite de caractères.
    fichiers = sorted(dossier.glob("inventaire-*.csv"))
    return fichiers[-1] if fichiers else None
