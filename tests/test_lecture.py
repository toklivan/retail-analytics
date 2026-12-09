"""L'adaptateur des photos : de la réponse du service de lecture à un achat en brouillon."""

import copy
import json

import pandas as pd
import pytest

from retail_analytics import achats, lecture

# Un ticket d'hypermarché tel qu'un service de lecture le remplit : montants en euros, taux en pourcentage.
TICKET = {
    "fournisseur": "Hyper Test", "type_document": "ticket", "numero_document": "T001",
    "date_document": "2026-03-03", "prix_en": "TTC", "total": 10.50, "remise_globale": 1.00,
    "lignes": [
        {"reference": None, "code_barres": "3000000000017", "libelle": "LAIT DEMI-ECREME 1L", "quantite": 6,
         "unites_par_colis": None, "unites_gratuites": 0, "prix_unitaire": 1.00, "remise": 0, "montant": 6.00,
         "taux_tva": 5.5},
        {"reference": None, "code_barres": None, "libelle": "BEURRE DOUX 250G", "quantite": 2,
         "unites_par_colis": None, "unites_gratuites": 0, "prix_unitaire": 2.75, "remise": 0, "montant": 5.50,
         "taux_tva": 5.5},
    ],
}


def reponse(document=TICKET, **changements):
    """Une réponse du service, comme celle de Mistral : le document rempli y est un texte JSON."""
    return {"model": "test", "pages": [], "document_annotation": json.dumps({**document, **changements})}


def avec_ligne(numero, **changements):
    """Le ticket, avec des valeurs changées sur une de ses lignes."""
    document = copy.deepcopy(TICKET)
    document["lignes"][numero].update(changements)
    return document


def test_une_lecture_devient_un_achat_en_brouillon():
    achat, lignes = lecture.achat_depuis_lecture(reponse(), "2026-03-03-001")
    ligne = achat.iloc[0]
    assert (ligne["type_document"], ligne["statut"], ligne["source"]) == ("ticket", "brouillon", "photo")
    assert (ligne["total_declare"], ligne["remise_globale"], ligne["prix_saisis_en"]) == (1050, 100, "TTC")
    assert ligne["date_achat"] == pd.Timestamp("2026-03-03")
    assert lignes["prix_colis"].tolist() == [100, 275]
    assert lignes["montant_ligne"].tolist() == [600, 550]
    assert lignes["taux_tva"].tolist() == [0.055, 0.055]
    assert lignes["numero_ligne"].tolist() == [1, 2]


def test_aucune_ligne_n_est_rattachee_par_la_lecture():
    _, lignes = lecture.achat_depuis_lecture(reponse(), "2026-03-03-001")
    assert lignes["libelle"].isna().all()


def test_une_facture_lue_est_une_facture_papier():
    achat, _ = lecture.achat_depuis_lecture(reponse(type_document="facture", prix_en="HT"), "x")
    assert achat["type_document"].iloc[0] == "facture_papier"


def test_le_document_rempli_peut_arriver_en_texte_ou_deja_en_objet():
    en_texte = lecture.achat_depuis_lecture(reponse(), "x")
    en_objet = lecture.achat_depuis_lecture({"document_annotation": TICKET}, "x")
    for attendu, obtenu in zip(en_texte, en_objet):
        pd.testing.assert_frame_equal(attendu, obtenu)


def test_le_brouillon_a_les_types_des_achats_relus_et_s_enregistre(tmp_path):
    achat, lignes = lecture.achat_depuis_lecture(reponse(), "2026-03-03-001")
    achats.ecrire_achats(tmp_path, achat, lignes)
    relu, relues = achats.lire_achats(tmp_path)
    pd.testing.assert_frame_equal(relu, achat, check_dtype=False)
    pd.testing.assert_frame_equal(relues, lignes, check_dtype=False)


@pytest.mark.parametrize("valeur", [None, "12,40", True, float("nan")])
def test_un_total_illisible_reste_vide(valeur):
    document = {**TICKET, "total": valeur}
    achat, _ = lecture.achat_depuis_lecture({"document_annotation": document}, "x")
    assert pd.isna(achat["total_declare"].iloc[0])


def test_une_quantite_decimale_n_est_pas_arrondie():
    # 2,5 colis n'existe pas : la quantité reste vide, le contrôle des lignes incomplètes la signale.
    _, lignes = lecture.achat_depuis_lecture(reponse(avec_ligne(0, quantite=2.5)), "x")
    assert pd.isna(lignes["quantite_colis"].iloc[0])


def test_une_date_illisible_reste_vide():
    achat, _ = lecture.achat_depuis_lecture(reponse(date_document="03/03/2026"), "x")
    assert pd.isna(achat["date_achat"].iloc[0])


def test_un_libelle_vide_reste_vide():
    _, lignes = lecture.achat_depuis_lecture(reponse(avec_ligne(1, libelle="  ")), "x")
    assert pd.isna(lignes["libelle_document"].iloc[1])


@pytest.mark.parametrize("reponse_fautive, message", [
    ({"pages": []}, "pas de document rempli"),
    ({"document_annotation": "{pas du JSON"}, "illisible"),
    ({"document_annotation": json.dumps({k: v for k, v in TICKET.items() if k != "total"})}, "champs absents"),
    (reponse(prix_en="TVAC"), "prix_en"),
    (reponse(type_document="bon de livraison"), "type_document"),
    (reponse(lignes="LAIT 6 x 1,00"), "liste"),
    (reponse(lignes=[{"libelle": "LAIT"}]), "ligne 1"),
])
def test_une_reponse_mal_formee_est_refusee_avec_un_message_clair(reponse_fautive, message):
    with pytest.raises(ValueError, match=message):
        lecture.achat_depuis_lecture(reponse_fautive, "x")


def test_une_lecture_refusee_n_empeche_pas_les_autres():
    lus, lignes, refusees = lecture.achats_depuis_lectures({"a": reponse(), "b": {"pages": []}, "c": reponse()})
    assert lus["id_achat"].tolist() == ["a", "c"]
    assert len(lignes) == 4
    assert list(refusees) == ["b"]


def test_aucune_lecture_donne_des_tables_vides():
    lus, lignes, refusees = lecture.achats_depuis_lectures({})
    assert (lus.empty, lignes.empty, refusees) == (True, True, {})
    assert list(lus.columns) == achats.COLONNES_ACHATS


def test_relit_les_lectures_enregistrees(tmp_path):
    lecture.ecrire_lecture(tmp_path, "2026-03-03-001", reponse())
    assert lecture.lire_lectures(tmp_path) == {"2026-03-03-001": reponse()}


def test_un_dossier_sans_lectures_n_en_a_aucune(tmp_path):
    assert lecture.lire_lectures(tmp_path) == {}


def test_chaque_champ_demande_est_decrit_au_service():
    # Le service ne remplit bien que ce qu'on lui décrit : chaque champ obligatoire a sa consigne.
    document = lecture.SCHEMA_LECTURE
    ligne = document["properties"]["lignes"]["items"]
    for schema in [document, ligne]:
        assert set(schema["required"]) == set(schema["properties"])
        assert all(champ.get("description") for champ in schema["properties"].values())
