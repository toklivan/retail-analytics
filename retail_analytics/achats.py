"""Achats : lecture, écriture et calculs (docs/donnees.md, sections 5 et 7).

Deux fichiers dans `data/raw/achats/` : `achats.csv` (un document par ligne) et
`lignes_achat.csv` (un article par ligne). Ils gardent ce qui est imprimé sur le
document, HT ou TTC ; le montant HT et le coût unitaire sont toujours calculés.
Les montants sont en centimes.
"""

import pandas as pd

from retail_analytics.tva import ht_depuis_ttc

COLONNES_ACHATS = ["id_achat", "type_document", "fournisseur", "date_achat", "numero_document",
                   "total_declare", "remise_globale", "prix_saisis_en", "source", "statut",
                   "photo", "empreinte_photo"]
COLONNES_LIGNES = ["id_achat", "numero_ligne", "reference_fournisseur", "code_barres", "libelle_document",
                   "libelle", "quantite_colis", "unites_par_colis", "unites_gratuites", "prix_colis",
                   "remise", "montant_ligne", "taux_tva"]

# Valeurs permises des colonnes codées. Le nom affiché à l'écran est défini à part.
VALEURS_PERMISES = {
    "type_document": {"facture_electronique", "facture_papier", "ticket", "sans_justificatif"},
    "prix_saisis_en": {"HT", "TTC"},
    "source": {"photo", "pdf", "facture_electronique", "export", "manuel"},
    "statut": {"brouillon", "valide"},
}
ENTIERS_ACHATS = ["total_declare", "remise_globale"]
ENTIERS_LIGNES = ["numero_ligne", "quantite_colis", "unites_par_colis", "unites_gratuites",
                  "prix_colis", "remise", "montant_ligne"]


# --- Lecture et écriture ----------------------------------------------------

def en_entiers(table, colonnes):
    """Convertit des colonnes de texte en entiers ; une case vide reste vide (type "Int64")."""
    for colonne in colonnes:
        valeurs = pd.to_numeric(table[colonne], errors="coerce")
        illisibles = table[colonne].notna() & valeurs.isna()
        if illisibles.any():
            raise ValueError(f"Valeurs non numériques dans {colonne} : {list(table.loc[illisibles, colonne])}")
        table[colonne] = valeurs.astype("Int64")
    return table


def valider_achats(achats, lignes):
    """Refuse des tables mal formées : colonnes, identifiants, valeurs codées, lignes orphelines.

    Le contenu (totaux, TVA, prix) n'est pas jugé ici : ce sont les contrôles qui le signalent.
    """
    for nom, table, attendues in [("achats", achats, COLONNES_ACHATS), ("lignes", lignes, COLONNES_LIGNES)]:
        if list(table.columns) != attendues:
            raise ValueError(f"Colonnes de {nom} attendues {attendues}, trouvées {list(table.columns)}")
    if achats["id_achat"].duplicated().any():
        raise ValueError(f"Achats en double : {list(achats.loc[achats['id_achat'].duplicated(), 'id_achat'])}")
    for colonne, permises in VALEURS_PERMISES.items():
        interdites = achats.loc[~achats[colonne].isin(permises), colonne]
        if not interdites.empty:
            raise ValueError(f"Valeurs inconnues dans {colonne} : {list(interdites)}")
    orphelines = lignes.loc[~lignes["id_achat"].isin(achats["id_achat"]), "id_achat"]
    if not orphelines.empty:
        raise ValueError(f"Lignes rattachées à un achat inconnu : {sorted(set(orphelines))}")
    if lignes.duplicated(["id_achat", "numero_ligne"]).any():
        raise ValueError("Deux lignes d'un même achat portent le même numéro")


def lire_achats(dossier):
    """Achats et lignes d'achat du dossier, validés ; deux tables vides si le dossier est neuf."""
    chemin_achats, chemin_lignes = dossier / "achats.csv", dossier / "lignes_achat.csv"
    if not chemin_achats.exists():
        return pd.DataFrame(columns=COLONNES_ACHATS), pd.DataFrame(columns=COLONNES_LIGNES)
    # Tout est lu en texte : un code-barres ou un numéro de document garde ses zéros en tête.
    achats = pd.read_csv(chemin_achats, sep=";", dtype=str, encoding="utf-8")
    lignes = pd.read_csv(chemin_lignes, sep=";", dtype=str, encoding="utf-8")
    valider_achats(achats, lignes)
    achats = en_entiers(achats, ENTIERS_ACHATS)
    achats["date_achat"] = pd.to_datetime(achats["date_achat"], format="%Y-%m-%d")
    lignes = en_entiers(lignes, ENTIERS_LIGNES)
    lignes["taux_tva"] = pd.to_numeric(lignes["taux_tva"])
    return achats, lignes


def ecrire_achats(dossier, achats, lignes):
    """Écrit les deux fichiers, après validation ; les dates au format AAAA-MM-JJ."""
    valider_achats(achats, lignes)
    dossier.mkdir(parents=True, exist_ok=True)
    achats.to_csv(dossier / "achats.csv", sep=";", index=False, encoding="utf-8", date_format="%Y-%m-%d")
    lignes.to_csv(dossier / "lignes_achat.csv", sep=";", index=False, encoding="utf-8")


# --- Calculs -----------------------------------------------------------------

def montants_nets(lignes):
    """Montant de chaque ligne après sa propre remise, dans l'unité du document (HT ou TTC)."""
    return lignes["montant_ligne"] - lignes["remise"].fillna(0)


def repartir(remise, nets):
    """Répartit une remise sur des montants, au prorata, en centimes entiers dont la somme tombe juste.

    On arrondit les cumuls, pas les parts : la dernière part reçoit les centimes d'arrondi.
    """
    # Une ligne sans montant compte pour zéro ; les contrôles la signalent par ailleurs.
    nets = nets.fillna(0)
    total = nets.sum()
    if remise == 0 or total == 0:
        return pd.Series(0, index=nets.index)
    cumuls = (nets.cumsum() * remise / total).round()
    # diff fait la différence entre chaque cumul et le précédent ; le premier n'en a pas et garde son cumul.
    return cumuls.diff().fillna(cumuls).astype("int64")


def parts_de_remise_globale(achats, lignes):
    """Part de la remise globale de son achat portée par chaque ligne."""
    remises = lignes["id_achat"].map(achats.set_index("id_achat")["remise_globale"].fillna(0))
    nets = montants_nets(lignes)
    parts = pd.Series(0, index=lignes.index, dtype="int64")
    for id_achat, index in lignes.groupby("id_achat").groups.items():
        parts[index] = repartir(remises[index].iloc[0], nets[index])
    return parts


def montant_ht_ligne(net, taux, prix_saisis_en):
    """Montant HT d'une ligne ; vide si le montant manque, ou si le taux manque sur un document TTC."""
    if pd.isna(net):
        return pd.NA
    if prix_saisis_en == "HT":
        return int(net)
    if pd.isna(taux):
        return pd.NA
    return ht_depuis_ttc(net, taux)


def completer_lignes(achats, lignes):
    """Lignes avec leur date, leur montant HT, les unités reçues et le coût unitaire HT réel.

    coût unitaire HT = montant HT (remises déduites) / (colis × unités par colis + unités gratuites).
    Il reste en centimes décimaux : 10,80 € pour 24 canettes donne 45 centimes.
    Un montant ou un taux manquant laisse le montant HT et le coût vides.
    """
    infos = lignes[["id_achat"]].merge(achats[["id_achat", "date_achat", "prix_saisis_en", "statut"]],
                                       on="id_achat", how="left").set_index(lignes.index)
    nets = montants_nets(lignes) - parts_de_remise_globale(achats, lignes)
    # zip parcourt les trois colonnes ensemble, ligne par ligne.
    montant_ht = pd.Series([montant_ht_ligne(n, t, p) for n, t, p in
                            zip(nets, lignes["taux_tva"], infos["prix_saisis_en"])], index=lignes.index, dtype="Int64")
    unites = lignes["quantite_colis"] * lignes["unites_par_colis"] + lignes["unites_gratuites"].fillna(0)
    cout = montant_ht / unites.where(unites > 0)
    return lignes.assign(date_achat=infos["date_achat"], statut=infos["statut"],
                         montant_ht=montant_ht, unites_recues=unites,
                         cout_unitaire_ht=cout)
