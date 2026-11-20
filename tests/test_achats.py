import pandas as pd
import pytest

from retail_analytics import achats as module


def faire_achats(*achats):
    """Table des achats à partir de quelques champs ; les autres colonnes prennent une valeur par défaut."""
    defauts = {"type_document": "facture_papier", "numero_document": None, "remise_globale": 0, "prix_saisis_en": "HT",
               "source": "photo", "statut": "valide", "photo": None, "empreinte_photo": None}
    table = pd.DataFrame([{**defauts, **achat} for achat in achats])
    table["date_achat"] = pd.to_datetime(table["date_achat"])
    textes = {c: "str" for c in module.COLONNES_ACHATS if c not in ["date_achat", *module.ENTIERS_ACHATS]}
    return table[module.COLONNES_ACHATS].astype({**textes, "total_declare": "Int64", "remise_globale": "Int64"})


def faire_lignes(*lignes):
    defauts = {"reference_fournisseur": None, "code_barres": None, "libelle": None, "unites_par_colis": 1,
               "unites_gratuites": 0, "prix_colis": None, "remise": 0}
    table = pd.DataFrame([{**defauts, **ligne} for ligne in lignes])
    entiers = {colonne: "Int64" for colonne in module.ENTIERS_LIGNES}
    # Les colonnes de texte prennent le type texte de pandas, comme à la lecture d'un fichier.
    textes = {c: "str" for c in module.COLONNES_LIGNES if c not in [*module.ENTIERS_LIGNES, "taux_tva"]}
    return table[module.COLONNES_LIGNES].astype({**textes, **entiers, "taux_tva": "float64"})


# Une facture de grossiste en HT : colisage, gratuité, remise sur une ligne.
# 21,60 + 12,00 + (19,20 - 1,92) = 50,88 € HT.
GROSSISTE = dict(id_achat="2026-03-02-001", fournisseur="Grossiste Exemple", date_achat="2026-03-02", total_declare=5088)
LIGNES_GROSSISTE = [
    dict(id_achat="2026-03-02-001", numero_ligne=1, libelle_document="COLA 33CL X24", libelle="Cola 33cl",
         quantite_colis=2, unites_par_colis=24, prix_colis=1080, montant_ligne=2160, taux_tva=0.055),
    dict(id_achat="2026-03-02-001", numero_ligne=2, libelle_document="CHIPS 150G X12 +2", libelle="Chips nature 150g",
         quantite_colis=1, unites_par_colis=12, unites_gratuites=2, prix_colis=1200, montant_ligne=1200, taux_tva=0.055),
    dict(id_achat="2026-03-02-001", numero_ligne=3, libelle_document="BIERE 33CL X24", libelle="Bière blonde 33cl",
         quantite_colis=1, unites_par_colis=24, prix_colis=1920, montant_ligne=1920, remise=192, taux_tva=0.20),
]
# Un ticket d'hypermarché en TTC, avec une remise sur une ligne et un bon de 1,00 € en bas du ticket.
# 5,70 + (3,89 - 0,50) + 3,18 - 1,00 = 11,27 € TTC.
HYPER = dict(id_achat="2026-03-03-001", fournisseur="Hyper Exemple", date_achat="2026-03-03", total_declare=1127,
             remise_globale=100, prix_saisis_en="TTC", type_document="ticket")
LIGNES_HYPER = [
    dict(id_achat="2026-03-03-001", numero_ligne=1, libelle_document="LAIT DEMI ECR 1L", quantite_colis=6,
         prix_colis=95, montant_ligne=570, taux_tva=0.055),
    dict(id_achat="2026-03-03-001", numero_ligne=2, libelle_document="PATE A TARTINER", quantite_colis=1,
         prix_colis=389, montant_ligne=389, remise=50, taux_tva=0.055),
    dict(id_achat="2026-03-03-001", numero_ligne=3, libelle_document="CHOCOLAT LAIT 100G", quantite_colis=2,
         prix_colis=159, montant_ligne=318, taux_tva=0.20),
]


@pytest.fixture
def tables():
    return faire_achats(GROSSISTE, HYPER), faire_lignes(*LIGNES_GROSSISTE, *LIGNES_HYPER)


def test_relit_ce_qu_il_a_ecrit(tables, tmp_path):
    achats, lignes = tables
    module.ecrire_achats(tmp_path, achats, lignes)
    relus_achats, relues_lignes = module.lire_achats(tmp_path)
    pd.testing.assert_frame_equal(relus_achats, achats, check_dtype=False)
    pd.testing.assert_frame_equal(relues_lignes, lignes, check_dtype=False)


def test_un_dossier_neuf_donne_des_tables_vides(tmp_path):
    achats, lignes = module.lire_achats(tmp_path)
    assert achats.empty and list(lignes.columns) == module.COLONNES_LIGNES


def test_refuse_une_valeur_codee_inconnue(tables):
    achats, lignes = tables
    with pytest.raises(ValueError, match="Facture"):
        module.valider_achats(achats.assign(type_document="Facture"), lignes)


def test_refuse_une_ligne_sans_achat(tables):
    achats, lignes = tables
    with pytest.raises(ValueError, match="achat inconnu"):
        module.valider_achats(achats.iloc[:1], lignes)


def test_refuse_deux_lignes_au_meme_numero(tables):
    achats, lignes = tables
    with pytest.raises(ValueError, match="même numéro"):
        module.valider_achats(achats, lignes.assign(numero_ligne=1))


def test_refuse_un_montant_illisible(tables, tmp_path):
    achats, lignes = tables
    module.ecrire_achats(tmp_path, achats, lignes)
    chemin = tmp_path / "lignes_achat.csv"
    chemin.write_text(chemin.read_text(encoding="utf-8").replace(";2160;", ";21,60;"), encoding="utf-8")
    with pytest.raises(ValueError, match="montant_ligne"):
        module.lire_achats(tmp_path)


def test_repartit_une_remise_au_centime_pres():
    parts = module.repartir(100, pd.Series([570, 339, 318]))
    assert parts.sum() == 100
    # 100 × 570 / 1227 = 46,45… : les parts suivent le poids de chaque ligne.
    assert parts.tolist() == [46, 28, 26]


def test_la_somme_des_parts_tombe_juste_meme_quand_l_arrondi_tombe_mal():
    # Arrondir chaque part donnerait 33 + 33 + 33 = 99 centimes : il en manquerait un.
    assert module.repartir(100, pd.Series([1, 1, 1])).tolist() == [33, 34, 33]


def test_cout_unitaire_avec_colisage_gratuite_et_remise(tables):
    achats, lignes = tables
    couts = module.completer_lignes(achats, lignes).set_index("libelle_document")["cout_unitaire_ht"]
    assert couts["COLA 33CL X24"] == pytest.approx(2160 / 48)
    # 12 achetées + 2 offertes : les 12,00 € se répartissent sur 14 unités.
    assert couts["CHIPS 150G X12 +2"] == pytest.approx(1200 / 14)
    assert couts["BIERE 33CL X24"] == pytest.approx((1920 - 192) / 24)


def test_ramene_un_ticket_ttc_au_ht_apres_remises(tables):
    achats, lignes = tables
    completes = module.completer_lignes(achats, lignes).set_index("libelle_document")
    # Lait : 5,70 € TTC moins sa part du bon (0,46 €) = 5,24 € TTC, soit 4,97 € HT à 5,5 %.
    assert completes.loc["LAIT DEMI ECR 1L", "montant_ht"] == 497
    assert completes.loc["LAIT DEMI ECR 1L", "cout_unitaire_ht"] == pytest.approx(497 / 6)
    # Chocolat : 3,18 - 0,26 = 2,92 € TTC, soit 2,43 € HT à 20 %.
    assert completes.loc["CHOCOLAT LAIT 100G", "montant_ht"] == 243


def test_un_taux_manquant_sur_un_ticket_laisse_le_ht_vide(tables):
    achats, lignes = tables
    lignes.loc[lignes["libelle_document"] == "LAIT DEMI ECR 1L", "taux_tva"] = None
    completes = module.completer_lignes(achats, lignes).set_index("libelle_document")
    assert pd.isna(completes.loc["LAIT DEMI ECR 1L", "montant_ht"])
    # Sur une facture HT, le taux ne sert pas à calculer le HT.
    lignes.loc[lignes["libelle_document"] == "COLA 33CL X24", "taux_tva"] = None
    assert module.completer_lignes(achats, lignes).set_index("libelle_document").loc["COLA 33CL X24", "montant_ht"] == 2160
