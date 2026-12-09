"""Contrôles des achats (docs/donnees.md, section 8, « Les garde-fous communs »).

Chaque contrôle rend un tableau de ce qui ne va pas, vide si tout va bien. Il ne
corrige rien : un achat signalé reste en brouillon jusqu'à ce qu'on le corrige.
"""

import pandas as pd

from retail_analytics.achats import completer_lignes, montants_nets
from retail_analytics.tva import taux_legal

# Écart de coût unitaire, par rapport au dernier achat validé, au-delà duquel une ligne est à vérifier.
SEUIL_PRIX_INHABITUEL = 0.30


def ecarts_de_total(achats, lignes):
    """Achats dont la somme des lignes, remises déduites, ne tombe pas sur le total imprimé."""
    sommes = montants_nets(lignes).groupby(lignes["id_achat"]).sum()
    calcule = (sommes.reindex(achats["id_achat"], fill_value=0).to_numpy()
               - achats["remise_globale"].fillna(0).to_numpy())
    resultat = achats[["id_achat", "fournisseur", "total_declare"]].assign(total_calcule=calcule)
    # Un total illisible (vide) est aussi un écart : on ne peut rien vérifier.
    differe = resultat["total_declare"].isna() | (resultat["total_declare"] != resultat["total_calcule"])
    return resultat[differe.fillna(True)]


def calculs_de_ligne(lignes):
    """Lignes dont le nombre de colis multiplié par le prix du colis ne donne pas le montant imprimé.

    Sur un document juste, la multiplication tombe au centime. Un écart trahit le plus souvent un
    chiffre mal lu sur le prix, la quantité ou le montant. Une ligne à qui il manque une de ces trois
    valeurs n'est pas jugée ici : elle est déjà signalée comme incomplète, ou n'a pas de prix imprimé.
    """
    calcule = lignes["quantite_colis"] * lignes["prix_colis"]
    differe = (calcule != lignes["montant_ligne"]).fillna(False)
    return lignes.assign(montant_calcule=calcule)[differe][["id_achat", "numero_ligne", "libelle_document",
                                                            "montant_ligne", "montant_calcule"]]


def lignes_incompletes(lignes):
    """Lignes qu'on ne peut pas transformer en lot, avec la première raison trouvée."""
    raisons = pd.Series(pd.NA, index=lignes.index, dtype="string")
    # Les règles sont testées de la dernière à la première : la première trouvée l'emporte.
    regles = [
        (~lignes["taux_tva"].map(lambda t: pd.notna(t) and taux_legal(t)), "taux de TVA absent ou non légal"),
        (lignes["remise"].fillna(0) < 0, "remise négative"),
        (lignes["unites_gratuites"].fillna(0) < 0, "unités gratuites négatives"),
        (lignes["montant_ligne"].isna(), "montant absent"),
        (~(lignes["unites_par_colis"] >= 1).fillna(False), "unités par colis absentes ou nulles"),
        (~(lignes["quantite_colis"] > 0).fillna(False), "quantité absente ou nulle"),
    ]
    for condition, raison in regles:
        raisons[condition] = raison
    return lignes.assign(raison=raisons)[raisons.notna()][["id_achat", "numero_ligne", "libelle_document", "raison"]]


def prix_inhabituels(achats, lignes, seuil=SEUIL_PRIX_INHABITUEL):
    """Lignes dont le coût unitaire s'écarte de plus de `seuil` du dernier achat validé du même produit.

    Le plus souvent, une erreur de lecture (un 8 lu comme un 3) ou de colisage. Seules les
    lignes rattachées à un produit sont comparées, et seulement à un achat plus ancien.
    """
    completes = completer_lignes(achats, lignes).dropna(subset=["libelle", "cout_unitaire_ht", "date_achat"])
    references = completes[completes["statut"] == "valide"][["libelle", "date_achat", "cout_unitaire_ht"]]
    # merge_asof associe à chaque ligne la référence la plus récente d'avant sa date, produit par produit ;
    # les deux tables doivent être triées par date.
    comparees = pd.merge_asof(completes.sort_values("date_achat"),
                              references.sort_values("date_achat").rename(columns={"cout_unitaire_ht": "cout_precedent"}),
                              on="date_achat", by="libelle", allow_exact_matches=False)
    ecart = comparees["cout_unitaire_ht"] / comparees["cout_precedent"] - 1
    comparees = comparees.assign(ecart=ecart)
    hors_seuil = (comparees["ecart"].abs() > seuil).fillna(False)
    return comparees[hors_seuil][["id_achat", "numero_ligne", "libelle", "cout_unitaire_ht", "cout_precedent", "ecart"]]


def doublons(achats):
    """Achats qui en répètent un autre, avec la raison.

    Même fournisseur et même numéro de document ; même photo ; ou, sans justificatif,
    même fournisseur, même date et même total.
    """
    regles = [
        (achats.dropna(subset=["numero_document"]), ["fournisseur", "numero_document"], "même numéro de document"),
        (achats.dropna(subset=["empreinte_photo"]), ["empreinte_photo"], "même justificatif"),
        (achats[achats["type_document"] == "sans_justificatif"], ["fournisseur", "date_achat", "total_declare"],
         "même fournisseur, date et total, sans justificatif"),
    ]
    trouves = []
    for table, cles, raison in regles:
        # keep=False marque toutes les lignes répétées, y compris la première.
        repetes = table[table.duplicated(cles, keep=False)]
        trouves.append(repetes[["id_achat", "fournisseur", "date_achat"]].assign(raison=raison))
    return pd.concat(trouves, ignore_index=True)


def controler_achats(achats, lignes):
    """Tous les contrôles : {nom du contrôle: tableau de ce qui ne va pas}."""
    return {
        "total des documents": ecarts_de_total(achats, lignes),
        "calcul des lignes": calculs_de_ligne(lignes),
        "lignes incomplètes": lignes_incompletes(lignes),
        "prix inhabituels": prix_inhabituels(achats, lignes),
        "documents en double": doublons(achats),
    }


def achats_a_verifier(achats, lignes):
    """Les achats signalés par au moins un contrôle, avec le nom des contrôles qui les signalent."""
    signales = {}
    for nom, ecarts in controler_achats(achats, lignes).items():
        for id_achat in ecarts["id_achat"].unique():
            # setdefault crée la liste vide au premier contrôle qui signale cet achat.
            signales.setdefault(id_achat, []).append(nom)
    return pd.DataFrame({"id_achat": list(signales), "controles": [", ".join(noms) for noms in signales.values()]},
                        columns=["id_achat", "controles"])
