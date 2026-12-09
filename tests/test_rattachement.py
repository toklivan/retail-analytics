from pathlib import Path

import pandas as pd
import pytest

from retail_analytics import rattachement as module
from retail_analytics.rayons import lire_correspondances
from tests.test_achats import faire_achats, faire_lignes

CORRESPONDANCES = lire_correspondances(Path(__file__).parent / "fixtures" / "correspondances.csv")

GROSSISTE = dict(id_achat="2026-03-02-001", fournisseur="Grossiste Exemple", date_achat="2026-03-02", total_declare=0)
AUTRE = dict(id_achat="2026-03-09-001", fournisseur="Autre Grossiste", date_achat="2026-03-09", total_declare=0)


def faire_memoire(*entrees):
    defauts = {"reference_fournisseur": None, "libelle_document": None, "unites_par_colis": None}
    table = pd.DataFrame([{**defauts, **entree} for entree in entrees], columns=module.COLONNES_MEMOIRE)
    return table.astype({**{c: "str" for c in module.COLONNES_MEMOIRE[:4]}, "unites_par_colis": "Int64"})


def ligne(**champs):
    """Une ligne d'achat du grossiste, à 1 colis, sans produit ni colisage connus."""
    return {"id_achat": GROSSISTE["id_achat"], "numero_ligne": 1, "libelle_document": None, "quantite_colis": 1,
            "unites_par_colis": None, "montant_ligne": 1000, "taux_tva": 0.055, **champs}


MEMOIRE = faire_memoire(
    dict(fournisseur="Grossiste Exemple", reference_fournisseur="10452", libelle_document="COLA 33CL X24",
         libelle="Cola 33cl", unites_par_colis=24),
    dict(fournisseur="Grossiste Exemple", libelle_document="CHIPS NATURE 150G X12",
         libelle="Chips nature 150g", unites_par_colis=12),
)


def rattacher(*lignes, memoire=MEMOIRE):
    return module.rattacher_lignes(faire_achats(GROSSISTE, AUTRE), faire_lignes(*lignes), CORRESPONDANCES, memoire)


def test_normalise_la_casse_et_les_espaces():
    assert module.normaliser("  Cola   33cl x24 ") == "COLA 33CL X24"
    assert pd.isna(module.normaliser(None))


def test_rattache_par_le_code_barres_du_referentiel():
    resultat = rattacher(ligne(code_barres="2000000000152", libelle_document="BIERE BLDE 33"))
    assert resultat.loc[0, "libelle"] == "Bière blonde 33cl"
    assert resultat.loc[0, "rattachement"] == "code-barres"


def test_rattache_par_la_reference_et_complete_le_colisage():
    resultat = rattacher(ligne(reference_fournisseur="10452", libelle_document="COCA 33 X24"))
    assert resultat.loc[0, "libelle"] == "Cola 33cl"
    assert resultat.loc[0, "rattachement"] == "référence"
    assert resultat.loc[0, "unites_par_colis"] == 24


def test_rattache_par_le_libelle_imprime_ecrit_autrement():
    resultat = rattacher(ligne(libelle_document="Chips nature  150g x12"))
    assert resultat.loc[0, "libelle"] == "Chips nature 150g"
    assert resultat.loc[0, "rattachement"] == "libellé imprimé"


def test_le_code_barres_passe_avant_la_memoire():
    # La référence 10452 mène au cola, mais le code-barres imprimé est celui des chips.
    resultat = rattacher(ligne(code_barres="2000000000411", reference_fournisseur="10452"))
    assert resultat.loc[0, "libelle"] == "Chips nature 150g"


def test_la_memoire_d_un_fournisseur_ne_sert_pas_pour_un_autre():
    resultat = rattacher(ligne(id_achat=AUTRE["id_achat"], reference_fournisseur="10452"))
    assert pd.isna(resultat.loc[0, "libelle"])
    assert pd.isna(resultat.loc[0, "rattachement"])


def test_une_ligne_deja_rattachee_garde_son_produit():
    resultat = rattacher(ligne(libelle="Baguette", reference_fournisseur="10452"))
    assert resultat.loc[0, "libelle"] == "Baguette"
    assert resultat.loc[0, "rattachement"] == "déjà rattachée"


def test_le_colisage_lu_sur_le_document_l_emporte():
    resultat = rattacher(ligne(reference_fournisseur="10452", unites_par_colis=12))
    assert resultat.loc[0, "unites_par_colis"] == 12


def test_un_code_barres_a_deux_produits_ne_rattache_rien():
    # Le produit a été renommé en caisse : le même code mène à deux libellés.
    renomme = pd.concat([CORRESPONDANCES, pd.DataFrame([{"libelle": "Cola canette 33cl", "rayon": "Boissons",
                                                          "code_barres": "2000000000046"}])], ignore_index=True)
    resultat = module.rattacher_lignes(faire_achats(GROSSISTE), faire_lignes(ligne(code_barres="2000000000046")),
                                       renomme, MEMOIRE)
    assert pd.isna(resultat.loc[0, "libelle"])


def test_un_libelle_imprime_ambigu_ne_rattache_rien():
    # Deux références différentes impriment le même libellé, pour deux produits différents.
    memoire = faire_memoire(
        dict(fournisseur="Grossiste Exemple", reference_fournisseur="1", libelle_document="BOISSON 33CL",
             libelle="Cola 33cl"),
        dict(fournisseur="Grossiste Exemple", reference_fournisseur="2", libelle_document="BOISSON 33CL",
             libelle="Bière blonde 33cl"),
    )
    resultat = rattacher(ligne(libelle_document="BOISSON 33CL"), memoire=memoire)
    assert pd.isna(resultat.loc[0, "libelle"])


def test_liste_les_lignes_a_rattacher():
    resultat = rattacher(ligne(reference_fournisseur="10452"), ligne(numero_ligne=2, libelle_document="PRODUIT INCONNU"))
    a_rattacher = module.lignes_a_rattacher(resultat)
    assert a_rattacher["numero_ligne"].tolist() == [2]


def test_memorise_les_lignes_des_achats_valides_seulement():
    brouillon = {**AUTRE, "statut": "brouillon"}
    lignes = faire_lignes(ligne(reference_fournisseur="777", libelle="Baguette", unites_par_colis=1),
                          ligne(id_achat=AUTRE["id_achat"], reference_fournisseur="888", libelle="Baguette"))
    memoire = module.memoriser(MEMOIRE, faire_achats(GROSSISTE, brouillon), lignes)
    assert "777" in memoire["reference_fournisseur"].tolist()
    assert "888" not in memoire["reference_fournisseur"].tolist()


def test_le_rattachement_le_plus_recent_remplace_l_ancien():
    # La référence 10452 désigne désormais la bière : une correction validée à l'écran.
    lignes = faire_lignes(ligne(reference_fournisseur="10452", libelle="Bière blonde 33cl", unites_par_colis=24))
    memoire = module.memoriser(MEMOIRE, faire_achats(GROSSISTE), lignes)
    assert len(memoire) == len(MEMOIRE)
    assert memoire.loc[memoire["reference_fournisseur"] == "10452", "libelle"].tolist() == ["Bière blonde 33cl"]


def test_une_ligne_sans_reference_ni_libelle_n_apprend_rien():
    lignes = faire_lignes(ligne(code_barres="2000000000152", libelle="Bière blonde 33cl"))
    assert module.memoriser(MEMOIRE, faire_achats(GROSSISTE), lignes).equals(MEMOIRE)


def test_memoire_partie_de_rien():
    vide = module.lire_memoire(Path("/dossier/qui/n/existe/pas"), CORRESPONDANCES)
    lignes = faire_lignes(ligne(reference_fournisseur="10452", libelle="Cola 33cl", unites_par_colis=24))
    memoire = module.memoriser(vide, faire_achats(GROSSISTE), lignes)
    assert memoire["libelle"].tolist() == ["Cola 33cl"]


def test_ecrit_et_relit_la_memoire(tmp_path):
    module.ecrire_memoire(tmp_path, MEMOIRE, CORRESPONDANCES)
    relue = module.lire_memoire(tmp_path, CORRESPONDANCES)
    pd.testing.assert_frame_equal(relue, MEMOIRE, check_dtype=False)


def test_refuse_un_produit_absent_du_referentiel():
    memoire = faire_memoire(dict(fournisseur="Grossiste Exemple", reference_fournisseur="1", libelle="Produit fantôme"))
    with pytest.raises(ValueError, match="absents du référentiel"):
        module.valider_memoire(memoire, CORRESPONDANCES)


def test_refuse_une_reference_en_double():
    memoire = faire_memoire(dict(fournisseur="Grossiste Exemple", reference_fournisseur="1", libelle="Cola 33cl"),
                            dict(fournisseur="Grossiste Exemple", reference_fournisseur="1", libelle="Baguette"))
    with pytest.raises(ValueError, match="deux fois"):
        module.valider_memoire(memoire, CORRESPONDANCES)


def test_refuse_une_entree_sans_reference_ni_libelle_imprime():
    memoire = faire_memoire(dict(fournisseur="Grossiste Exemple", libelle="Cola 33cl"))
    with pytest.raises(ValueError, match="sans référence ni libellé"):
        module.valider_memoire(memoire, CORRESPONDANCES)


def test_aucune_lecture_et_aucune_memoire_ne_plantent_pas():
    # Un dossier dont aucun achat n'est validé et qui n'a aucune lecture : tout est vide.
    from retail_analytics.lecture import achats_depuis_lectures
    lus, lignes, _ = achats_depuis_lectures({})
    memoire = pd.DataFrame(columns=module.COLONNES_MEMOIRE)
    resultat = module.rattacher_lignes(lus, lignes, CORRESPONDANCES, memoire)
    assert resultat.empty
    assert "rattachement" in resultat.columns
