"""Validation des achats en brouillon, et saisie à la main (docs/donnees.md, section 8).

Un brouillon vient d'une photo lue ou d'une saisie à la main. On le corrige, puis on le
valide : seul un achat validé comptera dans le stock et la marge. Ce module ne lit ni
n'écrit aucun fichier et n'affiche rien : il prend les tables des achats et rend des tables,
ou la liste de ce qui ne va pas. L'écran de l'application s'appuie sur lui.

Ce qui bloque la validation : un document qui ne tombe pas juste, une ligne incomplète ou
mal calculée, un doublon, un fournisseur ou une date absents.
Ce qui avertit seulement : un prix inhabituel, une ligne sans produit, un nouveau fournisseur.
"""

import pandas as pd

from retail_analytics import controles_achats
from retail_analytics.achats import COLONNES_ACHATS, COLONNES_LIGNES
from retail_analytics.affichage import euros
from retail_analytics.importation import nouvel_identifiant
from retail_analytics.lecture import mettre_aux_types
from retail_analytics.rattachement import memoriser

# --- Ce qu'on montre -------------------------------------------------------------

def brouillons(achats):
    """Les achats en brouillon, du plus ancien au plus récent ; ceux sans date en dernier."""
    return achats[achats["statut"] == "brouillon"].sort_values(["date_achat", "id_achat"], na_position="last")


def fournisseurs_connus(achats):
    """Les fournisseurs des achats validés, par ordre alphabétique."""
    return sorted(achats.loc[achats["statut"] == "valide", "fournisseur"].dropna().unique())


def derniers_prix(achats, lignes):
    """Le dernier prix du colis payé pour chaque produit chez chaque fournisseur, sur les achats validés.

    Rend une table indexée par (fournisseur, libelle), avec le prix, son unité (HT ou TTC) et sa date.
    """
    valides = achats.loc[achats["statut"] == "valide", ["id_achat", "fournisseur", "date_achat", "prix_saisis_en"]]
    payees = lignes.merge(valides, on="id_achat").dropna(subset=["libelle", "prix_colis"])
    # Trié par date, le dernier de chaque groupe est le plus récent.
    payees = payees.sort_values(["date_achat", "id_achat", "numero_ligne"])
    return payees.groupby(["fournisseur", "libelle"])[["prix_colis", "prix_saisis_en", "date_achat"]].last()


# --- Ce qui bloque, ce qui avertit -------------------------------------------------

# Les raisons de controles_achats.doublons, dites pour l'écran.
PHRASES_DOUBLONS = {
    "même numéro de document": "un autre achat de ce fournisseur porte le même numéro de document",
    "même justificatif": "ce justificatif a déjà été importé pour un autre achat",
    "même fournisseur, date et total, sans justificatif":
        "un autre achat sans justificatif a le même fournisseur, la même date et le même total",
}


def phrases_des_controles(controles):
    """Ce que chaque contrôle bloquant reproche, en phrases lisibles, avec la ligne et les montants en cause."""
    phrases = []
    for ecart in controles["total des documents"].itertuples():
        if pd.isna(ecart.total_declare):
            phrases.append("le total du document n'est pas renseigné")
        else:
            phrases.append(f"la somme des lignes ({euros(int(ecart.total_calcule))}) ne tombe pas sur le total "
                           f"du document ({euros(int(ecart.total_declare))})")
    for ecart in controles["calcul des lignes"].itertuples():
        phrases.append(f"ligne {ecart.numero_ligne} ({ecart.libelle_document}) : colis × prix du colis donne "
                       f"{euros(int(ecart.montant_calcule))}, le montant est {euros(int(ecart.montant_ligne))}")
    for ecart in controles["lignes incomplètes"].itertuples():
        phrases.append(f"ligne {ecart.numero_ligne} ({ecart.libelle_document}) : {ecart.raison}")
    for raison in controles["documents en double"]["raison"].unique():
        phrases.append(PHRASES_DOUBLONS[raison])
    return phrases


def bloquants(achats, lignes, id_achat):
    """Les raisons qui empêchent de valider l'achat ; une liste vide s'il peut l'être."""
    document = achats[achats["id_achat"] == id_achat]
    du_document = lignes[lignes["id_achat"] == id_achat]
    raisons = []
    if document["fournisseur"].isna().all():
        raisons.append("le fournisseur n'est pas renseigné")
    if document["date_achat"].isna().all():
        raisons.append("la date du document n'est pas renseignée")
    if du_document.empty:
        raisons.append("le document n'a aucune ligne")
    controles = controles_achats.controler_achats(document, du_document)
    # Les doublons se cherchent parmi tous les achats, pas dans le seul document.
    doublons = controles_achats.doublons(achats)
    controles["documents en double"] = doublons[doublons["id_achat"] == id_achat]
    return raisons + phrases_des_controles(controles)


def avertissements(achats, lignes, id_achat):
    """Ce qui mérite un coup d'œil sans empêcher de valider."""
    document = achats[achats["id_achat"] == id_achat]
    du_document = lignes[lignes["id_achat"] == id_achat]
    messages = []
    fournisseur = document["fournisseur"].iloc[0]
    if pd.notna(fournisseur) and fournisseur not in fournisseurs_connus(achats):
        messages.append("Premier achat chez ce fournisseur : vérifier chaque ligne.")
    sans_produit = du_document["libelle"].isna().sum()
    if sans_produit:
        messages.append(f"{sans_produit} ligne(s) sans produit : elles ne compteront pas dans le stock "
                        "(fournitures, sacs, produits pas encore au référentiel).")
    # Le prix est comparé au dernier achat validé du même produit, tous fournisseurs confondus.
    inhabituels = controles_achats.prix_inhabituels(achats, lignes)
    for ligne in inhabituels[inhabituels["id_achat"] == id_achat].itertuples():
        messages.append(f"Ligne {ligne.numero_ligne} ({ligne.libelle}) : coût unitaire très éloigné "
                        f"du dernier achat ({ligne.ecart:+.0%}). Erreur de lecture ou de colisage ?")
    return messages


# --- Ce qui change les tables ------------------------------------------------------

def remplacer(achats, lignes, document, lignes_document):
    """Les tables où l'achat est remplacé par sa version corrigée. Les lignes sont renumérotées 1, 2, 3..."""
    id_achat = document["id_achat"].iloc[0]
    lignes_document = lignes_document.assign(id_achat=id_achat,
                                             numero_ligne=range(1, len(lignes_document) + 1))
    document, lignes_document = mettre_aux_types(document[COLONNES_ACHATS], lignes_document[COLONNES_LIGNES])
    tous = pd.concat([achats[achats["id_achat"] != id_achat], document], ignore_index=True)
    toutes = pd.concat([lignes[lignes["id_achat"] != id_achat], lignes_document], ignore_index=True)
    return (tous.sort_values("id_achat", ignore_index=True),
            toutes.sort_values(["id_achat", "numero_ligne"], ignore_index=True))


def valider(achats, lignes, id_achat):
    """Les tables où le brouillon devient validé. Refuse un achat qui a encore un défaut bloquant."""
    raisons = bloquants(achats, lignes, id_achat)
    if raisons:
        raise ValueError("Achat impossible à valider : " + " ; ".join(raisons))
    achats = achats.copy()
    achats.loc[achats["id_achat"] == id_achat, "statut"] = "valide"
    return achats, lignes


def supprimer(achats, lignes, id_achat):
    """Les tables sans ce brouillon. Un achat validé ne se supprime pas ici."""
    if not (achats.loc[achats["id_achat"] == id_achat, "statut"] == "brouillon").all():
        raise ValueError(f"{id_achat} n'est pas un brouillon : il ne se supprime pas.")
    return achats[achats["id_achat"] != id_achat], lignes[lignes["id_achat"] != id_achat]


def nouveau_brouillon(achats, lignes, jour, fournisseur, type_document, prix_saisis_en, numero_document=None):
    """Un brouillon saisi à la main, sans ligne, ajouté aux tables. Rend les tables et son identifiant."""
    id_achat = nouvel_identifiant(achats, jour)
    document = pd.DataFrame([{
        "id_achat": id_achat, "type_document": type_document, "fournisseur": fournisseur,
        "date_achat": pd.Timestamp(jour), "numero_document": numero_document, "total_declare": None,
        "remise_globale": 0, "prix_saisis_en": prix_saisis_en, "source": "manuel", "statut": "brouillon",
        "photo": None, "empreinte_photo": None,
    }], columns=COLONNES_ACHATS)
    document, vides = mettre_aux_types(document, pd.DataFrame(columns=COLONNES_LIGNES))
    tous = pd.concat([achats, document], ignore_index=True) if not achats.empty else document
    return tous, lignes if not lignes.empty else vides, id_achat


def memoire_a_jour(memoire, achats, lignes, correspondances):
    """La mémoire des rattachements enrichie des achats validés.

    Seuls les produits du référentiel y entrent : la mémoire ne renvoie jamais vers un produit inconnu.
    """
    nouvelle = memoriser(memoire, achats, lignes)
    return nouvelle[nouvelle["libelle"].isin(correspondances["libelle"])].reset_index(drop=True)


# --- Des centimes à l'écran, et retour ------------------------------------------------
# À l'écran, les montants sont en euros et la TVA en pourcentage ; dans les tables, en centimes et en taux.

EN_EUROS = ["prix_colis", "remise", "montant_ligne"]
ENTIERS = ["quantite_colis", "unites_par_colis", "unites_gratuites"]


def lignes_a_editer(lignes):
    """Les lignes d'un document, montants en euros et TVA en pourcentage, pour le tableau à corriger."""
    table = lignes.drop(columns=["id_achat", "numero_ligne"]).reset_index(drop=True)
    for colonne in EN_EUROS:
        table[colonne] = table[colonne].astype("Float64") / 100
    table["taux_tva"] = (table["taux_tva"] * 100).round(2)
    return table


def lignes_editees(table, id_achat):
    """Le tableau corrigé, revenu en centimes et en taux, au format des lignes d'achat.

    Une case vidée reste vide. Une ligne entièrement vide (ajoutée puis laissée) est ignorée.
    """
    table = table.dropna(how="all").reset_index(drop=True).copy()
    for colonne in EN_EUROS:
        table[colonne] = (pd.to_numeric(table[colonne]) * 100).round().astype("Int64")
    for colonne in ENTIERS:
        table[colonne] = pd.to_numeric(table[colonne]).astype("Int64")
    table["taux_tva"] = (pd.to_numeric(table["taux_tva"]) / 100).round(4)
    # Un texte vidé à l'écran devient une chaîne vide : on le remet à vide.
    for colonne in ["reference_fournisseur", "code_barres", "libelle_document", "libelle"]:
        table[colonne] = table[colonne].replace("", None)
    return table.assign(id_achat=id_achat, numero_ligne=range(1, len(table) + 1))[COLONNES_LIGNES]
