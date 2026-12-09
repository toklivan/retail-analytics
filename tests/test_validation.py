"""La validation des brouillons et la saisie à la main, sans écran ni fichier."""

from datetime import date

import pandas as pd
import pytest

from retail_analytics import validation
from tests.test_achats import GROSSISTE, HYPER, LIGNES_GROSSISTE, LIGNES_HYPER, faire_achats, faire_lignes

# Le grossiste est déjà validé ; une nouvelle facture du même grossiste attend en brouillon.
# 2 × 10,80 + 1 × 12,00 = 33,60 € HT.
BROUILLON = dict(id_achat="2026-03-09-001", fournisseur="Grossiste Exemple", date_achat="2026-03-09",
                 total_declare=3360, numero_document="F002", statut="brouillon")
LIGNES_BROUILLON = [
    dict(id_achat="2026-03-09-001", numero_ligne=1, libelle_document="COLA 33CL X24", libelle="Cola 33cl",
         quantite_colis=2, unites_par_colis=24, prix_colis=1080, montant_ligne=2160, taux_tva=0.055),
    dict(id_achat="2026-03-09-001", numero_ligne=2, libelle_document="CHIPS 150G X12", libelle="Chips nature 150g",
         quantite_colis=1, unites_par_colis=12, prix_colis=1200, montant_ligne=1200, taux_tva=0.055),
]


def tables(brouillon=BROUILLON, lignes_brouillon=LIGNES_BROUILLON):
    return (faire_achats({**GROSSISTE, "numero_document": "F001"}, HYPER, brouillon),
            faire_lignes(*LIGNES_GROSSISTE, *LIGNES_HYPER, *lignes_brouillon))


def test_un_brouillon_juste_se_valide():
    achats, lignes = tables()
    assert validation.bloquants(achats, lignes, "2026-03-09-001") == []
    valides, _ = validation.valider(achats, lignes, "2026-03-09-001")
    assert (valides["statut"] == "valide").all()


def test_un_total_faux_bloque_la_validation():
    achats, lignes = tables({**BROUILLON, "total_declare": 3300})
    raisons = validation.bloquants(achats, lignes, "2026-03-09-001")
    assert raisons == ["la somme des lignes (33,60 €) ne tombe pas sur le total du document (33,00 €)"]
    with pytest.raises(ValueError, match="impossible à valider"):
        validation.valider(achats, lignes, "2026-03-09-001")


def test_un_prix_mal_lu_bloque_meme_si_le_total_tombe_juste():
    lignes_fausses = [{**LIGNES_BROUILLON[0], "prix_colis": 1030}, LIGNES_BROUILLON[1]]
    achats, lignes = tables(lignes_brouillon=lignes_fausses)
    assert validation.bloquants(achats, lignes, "2026-03-09-001") == [
        "ligne 1 (COLA 33CL X24) : colis × prix du colis donne 20,60 €, le montant est 21,60 €"]


def test_un_document_deja_enregistre_bloque():
    achats, lignes = tables({**BROUILLON, "numero_document": "F001"})
    assert validation.bloquants(achats, lignes, "2026-03-09-001") == [
        "un autre achat de ce fournisseur porte le même numéro de document"]


def test_sans_fournisseur_sans_date_et_sans_ligne_on_ne_valide_pas():
    achats, lignes = tables({**BROUILLON, "fournisseur": None, "date_achat": None, "total_declare": 0}, [])
    raisons = validation.bloquants(achats, lignes, "2026-03-09-001")
    assert raisons[:3] == ["le fournisseur n'est pas renseigné", "la date du document n'est pas renseignée",
                           "le document n'a aucune ligne"]


def test_une_ligne_incomplete_est_nommee_avec_sa_raison():
    achats, lignes = tables({**BROUILLON, "total_declare": 2160}, [{**LIGNES_BROUILLON[0], "taux_tva": None}])
    assert validation.bloquants(achats, lignes, "2026-03-09-001") == [
        "ligne 1 (COLA 33CL X24) : taux de TVA absent ou non légal"]


def test_un_total_vide_est_dit_tel_quel():
    achats, lignes = tables({**BROUILLON, "total_declare": None})
    assert validation.bloquants(achats, lignes, "2026-03-09-001") == ["le total du document n'est pas renseigné"]


def test_une_ligne_sans_produit_avertit_sans_bloquer():
    achats, lignes = tables(lignes_brouillon=[LIGNES_BROUILLON[0], {**LIGNES_BROUILLON[1], "libelle": None}])
    assert validation.bloquants(achats, lignes, "2026-03-09-001") == []
    assert "1 ligne(s) sans produit" in validation.avertissements(achats, lignes, "2026-03-09-001")[0]


def test_un_nouveau_fournisseur_avertit():
    achats, lignes = tables({**BROUILLON, "fournisseur": "Nouveau Grossiste"})
    assert validation.avertissements(achats, lignes, "2026-03-09-001")[0].startswith("Premier achat")


def test_un_prix_inhabituel_avertit():
    # Le cola à 15,80 € le colis au lieu de 10,80 € : +46 % par rapport à l'achat validé du 02/03.
    lignes_cheres = [{**LIGNES_BROUILLON[0], "prix_colis": 1580, "montant_ligne": 3160}, LIGNES_BROUILLON[1]]
    achats, lignes = tables({**BROUILLON, "total_declare": 4360}, lignes_cheres)
    assert any("Cola 33cl" in message for message in validation.avertissements(achats, lignes, "2026-03-09-001"))


def test_on_ne_supprime_qu_un_brouillon():
    achats, lignes = tables()
    restants, restantes = validation.supprimer(achats, lignes, "2026-03-09-001")
    assert "2026-03-09-001" not in set(restants["id_achat"]) | set(restantes["id_achat"])
    with pytest.raises(ValueError, match="pas un brouillon"):
        validation.supprimer(achats, lignes, GROSSISTE["id_achat"])


def test_une_correction_remplace_le_document_et_renumerote_ses_lignes():
    achats, lignes = tables()
    document = achats[achats["id_achat"] == "2026-03-09-001"].assign(total_declare=2160)
    corrigees = lignes[lignes["id_achat"] == "2026-03-09-001"].iloc[[0]]
    tous, toutes = validation.remplacer(achats, lignes, document, corrigees)
    assert len(tous) == 3
    assert tous.set_index("id_achat").loc["2026-03-09-001", "total_declare"] == 2160
    assert toutes.loc[toutes["id_achat"] == "2026-03-09-001", "numero_ligne"].tolist() == [1]
    assert len(toutes) == len(lignes) - 1


def test_une_saisie_a_la_main_cree_un_brouillon_vide():
    achats, lignes = tables()
    tous, toutes, id_achat = validation.nouveau_brouillon(achats, lignes, date(2026, 3, 9), "Primeur du coin",
                                                          "sans_justificatif", "TTC")
    assert id_achat == "2026-03-09-002"
    nouveau = tous.set_index("id_achat").loc[id_achat]
    assert (nouveau["source"], nouveau["statut"], nouveau["prix_saisis_en"]) == ("manuel", "brouillon", "TTC")
    assert toutes is lignes


def test_le_dernier_prix_paye_vient_du_dernier_achat_valide():
    achats, lignes = tables()
    prix = validation.derniers_prix(achats, lignes)
    # Le brouillon (10,80 € aussi) ne compte pas ; le grossiste validé a payé le cola 10,80 € HT.
    assert prix.loc[("Grossiste Exemple", "Cola 33cl"), "prix_colis"] == 1080
    assert ("Grossiste Exemple", "Chips nature 150g") in prix.index


def test_la_memoire_n_apprend_que_les_produits_du_referentiel():
    achats, lignes = tables()
    valides, _ = validation.valider(achats, lignes, "2026-03-09-001")
    correspondances = pd.DataFrame({"libelle": ["Cola 33cl"]})
    vide = pd.DataFrame(columns=["fournisseur", "reference_fournisseur", "libelle_document", "libelle", "unites_par_colis"])
    memoire = validation.memoire_a_jour(vide, valides, lignes, correspondances)
    assert set(memoire["libelle"]) == {"Cola 33cl"}


def test_les_lignes_passent_en_euros_a_l_ecran_et_reviennent_en_centimes():
    _, lignes = tables()
    du_brouillon = lignes[lignes["id_achat"] == "2026-03-09-001"]
    ecran = validation.lignes_a_editer(du_brouillon)
    assert ecran["prix_colis"].tolist() == [10.80, 12.00]
    assert ecran["taux_tva"].tolist() == [5.5, 5.5]
    retour = validation.lignes_editees(ecran, "2026-03-09-001")
    pd.testing.assert_frame_equal(retour.reset_index(drop=True), du_brouillon.reset_index(drop=True), check_dtype=False)


def test_une_ligne_ajoutee_puis_laissee_vide_est_ignoree_et_un_texte_vide_reste_vide():
    _, lignes = tables()
    ecran = validation.lignes_a_editer(lignes[lignes["id_achat"] == "2026-03-09-001"])
    ecran.loc[0, "libelle_document"] = ""
    ecran.loc[len(ecran)] = [None] * len(ecran.columns)
    retour = validation.lignes_editees(ecran, "2026-03-09-001")
    assert len(retour) == 2
    assert pd.isna(retour.loc[0, "libelle_document"])
