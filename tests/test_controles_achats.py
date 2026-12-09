import pandas as pd

from retail_analytics import controles_achats
from tests.test_achats import GROSSISTE, HYPER, LIGNES_GROSSISTE, LIGNES_HYPER, faire_achats, faire_lignes


def test_des_documents_justes_ne_signalent_rien():
    achats, lignes = faire_achats(GROSSISTE, HYPER), faire_lignes(*LIGNES_GROSSISTE, *LIGNES_HYPER)
    for nom, resultat in controles_achats.controler_achats(achats, lignes).items():
        assert resultat.empty, nom


def test_signale_un_total_qui_ne_tombe_pas_juste():
    # Le 8 de 50,88 € lu comme un 3.
    achats = faire_achats({**GROSSISTE, "total_declare": 5033}, HYPER)
    ecarts = controles_achats.ecarts_de_total(achats, faire_lignes(*LIGNES_GROSSISTE, *LIGNES_HYPER))
    assert ecarts[["id_achat", "total_declare", "total_calcule"]].values.tolist() == [["2026-03-02-001", 5033, 5088]]


def test_un_total_illisible_est_un_ecart():
    achats = faire_achats({**GROSSISTE, "total_declare": None})
    assert len(controles_achats.ecarts_de_total(achats, faire_lignes(*LIGNES_GROSSISTE))) == 1


def test_signale_les_lignes_incompletes_avec_leur_raison():
    lignes = faire_lignes(
        {**LIGNES_GROSSISTE[0], "taux_tva": 0.07},
        {**LIGNES_GROSSISTE[1], "quantite_colis": 0},
        {**LIGNES_GROSSISTE[2], "montant_ligne": None},
    )
    raisons = controles_achats.lignes_incompletes(lignes)["raison"].tolist()
    assert raisons == ["taux de TVA absent ou non légal", "quantité absente ou nulle", "montant absent"]


def test_signale_un_prix_tres_different_du_dernier_achat_valide():
    # Même colis de cola, un mois plus tard : 10,80 € lu 18,00 €.
    suivant = {**GROSSISTE, "id_achat": "2026-04-02-001", "date_achat": "2026-04-02", "total_declare": 3600,
               "statut": "brouillon"}
    ligne = {**LIGNES_GROSSISTE[0], "id_achat": "2026-04-02-001", "prix_colis": 1800, "montant_ligne": 3600}
    achats, lignes = faire_achats(GROSSISTE, suivant), faire_lignes(*LIGNES_GROSSISTE, ligne)
    inhabituels = controles_achats.prix_inhabituels(achats, lignes)
    assert inhabituels[["id_achat", "libelle"]].values.tolist() == [["2026-04-02-001", "Cola 33cl"]]
    assert inhabituels["ecart"].iloc[0] == 3600 / 2160 - 1


def test_ne_compare_pas_a_un_brouillon_ni_a_un_achat_posterieur():
    brouillon = {**GROSSISTE, "statut": "brouillon"}
    suivant = {**GROSSISTE, "id_achat": "2026-04-02-001", "date_achat": "2026-04-02", "total_declare": 3600}
    ligne = {**LIGNES_GROSSISTE[0], "id_achat": "2026-04-02-001", "prix_colis": 1800, "montant_ligne": 3600}
    # La référence d'avril est plus récente que l'achat de mars, et l'achat de mars n'est pas validé.
    assert controles_achats.prix_inhabituels(faire_achats(brouillon, suivant),
                                             faire_lignes(*LIGNES_GROSSISTE, ligne)).empty


def test_signale_les_documents_en_double():
    copie = {**GROSSISTE, "id_achat": "2026-03-05-001", "numero_document": "F123"}
    sans_1 = dict(id_achat="2026-03-06-001", fournisseur="Cave Exemple", date_achat="2026-03-06", total_declare=4500,
                  type_document="sans_justificatif")
    sans_2 = {**sans_1, "id_achat": "2026-03-06-002"}
    # Le même ticket photographié deux fois.
    photo_1 = {**HYPER, "empreinte_photo": "abc"}
    photo_2 = {**HYPER, "id_achat": "2026-03-07-001", "empreinte_photo": "abc"}
    achats = faire_achats({**GROSSISTE, "numero_document": "F123"}, copie, sans_1, sans_2, photo_1, photo_2)
    trouves = controles_achats.doublons(achats)
    assert sorted(zip(trouves["id_achat"], trouves["raison"])) == [
        ("2026-03-02-001", "même numéro de document"),
        ("2026-03-03-001", "même justificatif"),
        ("2026-03-05-001", "même numéro de document"),
        ("2026-03-06-001", "même fournisseur, date et total, sans justificatif"),
        ("2026-03-06-002", "même fournisseur, date et total, sans justificatif"),
        ("2026-03-07-001", "même justificatif"),
    ]


def test_signale_une_ligne_dont_la_multiplication_ne_tombe_pas_juste():
    # Le prix du colis de cola lu 10,30 € au lieu de 10,80 € : 2 × 10,30 ne fait pas 21,60.
    lignes = faire_lignes({**LIGNES_GROSSISTE[0], "prix_colis": 1030}, *LIGNES_GROSSISTE[1:])
    ecarts = controles_achats.calculs_de_ligne(lignes)
    assert ecarts[["numero_ligne", "montant_ligne", "montant_calcule"]].values.tolist() == [[1, 2160, 2060]]


def test_une_ligne_sans_prix_imprime_n_est_pas_jugee_sur_sa_multiplication():
    lignes = faire_lignes({**LIGNES_GROSSISTE[0], "prix_colis": None})
    assert controles_achats.calculs_de_ligne(lignes).empty


def test_liste_les_achats_a_verifier_avec_leurs_controles():
    achats = faire_achats({**GROSSISTE, "total_declare": None}, HYPER)
    lignes = faire_lignes({**LIGNES_GROSSISTE[0], "prix_colis": 1030}, *LIGNES_GROSSISTE[1:], *LIGNES_HYPER)
    a_verifier = controles_achats.achats_a_verifier(achats, lignes)
    assert a_verifier.values.tolist() == [["2026-03-02-001", "total des documents, calcul des lignes"]]


def test_des_achats_justes_ne_sont_pas_a_verifier():
    achats, lignes = faire_achats(GROSSISTE, HYPER), faire_lignes(*LIGNES_GROSSISTE, *LIGNES_HYPER)
    assert controles_achats.achats_a_verifier(achats, lignes).empty
