"""Rattachement des lignes d'achat aux produits du référentiel (docs/donnees.md, sections 5 et 6).

Une ligne d'achat se rattache, dans cet ordre :
1. par son code-barres, dans la table de correspondance du magasin ;
2. par le couple fournisseur et référence, dans la mémoire des rattachements ;
3. par le couple fournisseur et libellé imprimé, dans la même mémoire.

Une clé qui mène à deux produits différents ne rattache rien : la ligne n'est
jamais devinée, elle reste à rattacher à la main. La mémoire
(`correspondances_fournisseurs.csv`) ne retient que les achats validés.
"""

import re

import pandas as pd

COLONNES_MEMOIRE = ["fournisseur", "reference_fournisseur", "libelle_document", "libelle", "unites_par_colis"]
NOM_FICHIER = "correspondances_fournisseurs.csv"


def normaliser(texte):
    """Libellé imprimé ramené à une forme stable : majuscules, espaces simples. 'Cola  33cl ' -> 'COLA 33CL'.

    Un même article est lu tantôt en majuscules, tantôt avec un espace de trop : ce n'est
    pas une raison pour ne pas le reconnaître. Une vraie faute de lecture, elle, ne passe pas.
    """
    if pd.isna(texte):
        return pd.NA
    # \s+ désigne une suite d'espaces (ou de tabulations) : elle est remplacée par un seul espace.
    return re.sub(r"\s+", " ", texte).strip().upper()


# --- La mémoire des rattachements --------------------------------------------

def sans_doublons(memoire):
    """Une seule entrée par fournisseur et référence, ou par fournisseur et libellé imprimé sans référence.

    En cas de doublon, la dernière entrée l'emporte : c'est le rattachement le plus récent.
    """
    avec_ref = memoire[memoire["reference_fournisseur"].notna()]
    sans_ref = memoire[memoire["reference_fournisseur"].isna()]
    avec_ref = avec_ref.drop_duplicates(["fournisseur", "reference_fournisseur"], keep="last")
    sans_ref = sans_ref.assign(cle=sans_ref["libelle_document"].map(normaliser))
    sans_ref = sans_ref.drop_duplicates(["fournisseur", "cle"], keep="last").drop(columns="cle")
    return pd.concat([avec_ref, sans_ref]).sort_values(["fournisseur", "libelle"]).reset_index(drop=True)


def valider_memoire(memoire, correspondances):
    """Refuse une mémoire mal formée, ou qui renvoie vers un produit absent du référentiel."""
    if list(memoire.columns) != COLONNES_MEMOIRE:
        raise ValueError(f"Colonnes attendues {COLONNES_MEMOIRE}, trouvées {list(memoire.columns)}")
    incompletes = memoire[memoire["fournisseur"].isna() | memoire["libelle"].isna()
                          | (memoire["reference_fournisseur"].isna() & memoire["libelle_document"].isna())]
    if not incompletes.empty:
        raise ValueError(f"Entrées sans fournisseur, sans produit ou sans référence ni libellé : {incompletes.index.tolist()}")
    inconnus = memoire.loc[~memoire["libelle"].isin(correspondances["libelle"]), "libelle"]
    if not inconnus.empty:
        raise ValueError(f"Produits absents du référentiel : {sorted(set(inconnus))}")
    if len(sans_doublons(memoire)) != len(memoire):
        raise ValueError("Une même référence ou un même libellé imprimé figure deux fois pour un fournisseur")


def lire_memoire(dossier, correspondances):
    """Mémoire des rattachements du dossier des achats, validée ; vide si elle n'existe pas encore."""
    chemin = dossier / NOM_FICHIER
    if not chemin.exists():
        return pd.DataFrame(columns=COLONNES_MEMOIRE).astype({"unites_par_colis": "Int64"})
    memoire = pd.read_csv(chemin, sep=";", dtype=str, encoding="utf-8")
    valider_memoire(memoire, correspondances)
    return memoire.astype({"unites_par_colis": "Int64"})


def ecrire_memoire(dossier, memoire, correspondances):
    valider_memoire(memoire, correspondances)
    dossier.mkdir(parents=True, exist_ok=True)
    memoire.to_csv(dossier / NOM_FICHIER, sep=";", index=False, encoding="utf-8")


def memoriser(memoire, achats, lignes):
    """Mémoire enrichie des lignes rattachées des achats validés.

    Une ligne sans référence ni libellé imprimé n'apprend rien : elle n'est pas retenue.
    Les achats sont pris du plus ancien au plus récent, pour que le dernier rattachement l'emporte.
    """
    valides = achats.loc[achats["statut"] == "valide", ["id_achat", "fournisseur", "date_achat"]]
    # Une jointure « inner » (par défaut) ne garde que les lignes des achats validés.
    nouvelles = lignes.merge(valides, on="id_achat").sort_values(["date_achat", "id_achat", "numero_ligne"])
    nouvelles = nouvelles.dropna(subset=["libelle"])
    nouvelles = nouvelles[nouvelles["reference_fournisseur"].notna() | nouvelles["libelle_document"].notna()]
    if nouvelles.empty:
        return memoire
    if memoire.empty:
        return sans_doublons(nouvelles[COLONNES_MEMOIRE])
    return sans_doublons(pd.concat([memoire, nouvelles[COLONNES_MEMOIRE]], ignore_index=True))


# --- Le rattachement -----------------------------------------------------------

def chercher(cles, table, colonnes, valeur="libelle"):
    """Pour chaque ligne de `cles`, la `valeur` que `table` associe à ses `colonnes`, si elle est unique.

    Une clé vide ne cherche rien ; une clé associée à deux valeurs différentes non plus.
    """
    uniques = table.dropna(subset=[*colonnes, valeur])[[*colonnes, valeur]].drop_duplicates()
    # keep=False marque toutes les répétitions : une clé ambiguë disparaît entièrement.
    uniques = uniques[~uniques.duplicated(colonnes, keep=False)]
    # Une jointure « left » garde chaque ligne de `cles`, dans le même ordre ; les clés de
    # `uniques` étant uniques, elle n'en ajoute aucune.
    trouves = cles[colonnes].merge(uniques, on=colonnes, how="left")
    return pd.Series(trouves[valeur].to_numpy(), index=cles.index)


def rattacher_lignes(achats, lignes, correspondances, memoire):
    """Lignes avec leur produit et leur colisage habituel quand ils sont reconnus.

    La colonne ajoutée `rattachement` dit comment chaque ligne a été reconnue :
    déjà rattachée, code-barres, référence, libellé imprimé ; vide si elle reste à rattacher.
    Le colisage habituel ne complète qu'une ligne qui n'en a pas : celui lu sur le document l'emporte.
    """
    if lignes.empty:
        # Rien à rattacher ; sans ce cas, les jointures plus bas comparent des colonnes vides de types différents.
        return lignes.assign(rattachement=pd.Series(dtype="string"))
    fournisseurs = lignes["id_achat"].map(achats.set_index("id_achat")["fournisseur"])
    cles = lignes.assign(fournisseur=fournisseurs, cle=lignes["libelle_document"].map(normaliser))
    memoire_cles = memoire.assign(cle=memoire["libelle_document"].map(normaliser))
    etapes = [
        ("code-barres", correspondances, ["code_barres"]),
        ("référence", memoire_cles, ["fournisseur", "reference_fournisseur"]),
        ("libellé imprimé", memoire_cles, ["fournisseur", "cle"]),
    ]
    libelles = lignes["libelle"].copy()
    moyens = pd.Series(pd.NA, index=lignes.index, dtype="string")
    moyens[libelles.notna()] = "déjà rattachée"
    for moyen, table, colonnes in etapes:
        trouves = chercher(cles, table, colonnes)
        nouveaux = libelles.isna() & trouves.notna()
        libelles[nouveaux] = trouves[nouveaux]
        moyens[nouveaux] = moyen
    habituels = chercher(cles.assign(libelle=libelles), memoire, ["fournisseur", "libelle"], valeur="unites_par_colis")
    colisages = lignes["unites_par_colis"].fillna(habituels.astype("Int64"))
    return lignes.assign(libelle=libelles, unites_par_colis=colisages, rattachement=moyens)


def lignes_a_rattacher(rattachees):
    """Lignes qu'aucune clé n'a reconnues : elles attendent un rattachement à la main."""
    return rattachees[rattachees["libelle"].isna()][["id_achat", "numero_ligne", "reference_fournisseur",
                                                     "code_barres", "libelle_document"]]
