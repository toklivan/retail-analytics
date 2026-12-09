"""L'application s'affiche sans erreur, écran par écran, sur les données de test.

AppTest fait tourner l'application sans navigateur : on change une valeur
(dossier, écran) comme le ferait un clic, puis on relance le fichier.
"""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


RACINE = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"


def lancer(dossier):
    application = AppTest.from_file(str(RACINE / "application.py"), default_timeout=60)
    application.run()
    application.sidebar.text_input[0].set_value(str(dossier)).run()
    return application


def test_un_dossier_sans_export_affiche_comment_generer_le_jeu_fictif(tmp_path):
    application = lancer(tmp_path)
    assert not application.exception
    assert "generer" in application.info[0].value


@pytest.mark.parametrize("ecran", ["Le mois", "Rayons et produits", "Rythme du magasin", "Inventaire",
                                   "Fiabilité des données", "Achats", "Envoyer un achat"])
def test_chaque_ecran_s_affiche_sans_erreur(ecran):
    application = lancer(FIXTURES)
    application.sidebar.radio[0].set_value(ecran).run()
    assert not application.exception
    assert application.header[0].value.startswith(ecran)


def test_l_ecran_des_achats_montre_les_documents_du_mois_et_les_controles():
    application = lancer(FIXTURES)
    application.sidebar.radio[0].set_value("Achats").run()
    assert not application.exception
    # Facture : 21,60 + 16,32 = 37,92 € HT. Ticket : le lait (6,00 € TTC) porte seul le bon de 1 €,
    # puisque le beurre n'a pas de montant : 5,00 € TTC, soit 4,74 € HT. Total : 42,66 €.
    assert [m.value for m in application.metric][:3] == ["2", "42,66 €", "4"]
    # La ligne sans montant n'est pas devinée : son montant et son coût s'affichent « - ».
    application.selectbox[0].set_value("2026-03-03-001").run()
    detail = application.dataframe[1].value
    assert list(detail["Montant HT"]) == ["4,74 €", "-"]
    controles = application.dataframe[2].value
    assert controles.set_index("Contrôle").loc["total des documents", "Résultat"] == "1 à vérifier"


def test_l_ecran_des_achats_montre_la_lecture_de_la_photo_et_son_erreur():
    application = lancer(FIXTURES)
    application.sidebar.radio[0].set_value("Achats").run()
    # Une photo lue en mars 2026, à vérifier : le prix du cola est lu 10,30 € au lieu de 10,80 €.
    assert [m.value for m in application.metric][3:] == ["1", "1"]
    application.selectbox[0].set_value("2026-03-02-001").run()
    assert not application.exception
    lue = application.dataframe[2].value
    assert list(lue["Prix lu"]) == ["10,30 €", "16,32 €"]
    assert list(lue["Contrôles"]) == ["calcul des lignes", "OK"]
    # Le total, lui, tombe juste : seule la multiplication de la ligne trahit l'erreur.
    assert "tombe sur le total" in application.success[0].value


def test_un_dossier_sans_achats_le_dit(tmp_path):
    (tmp_path / "sumup").symlink_to(FIXTURES / "sumup")
    (tmp_path / "correspondances.csv").symlink_to(FIXTURES / "correspondances.csv")
    application = lancer(tmp_path)
    application.sidebar.radio[0].set_value("Achats").run()
    assert not application.exception
    assert "Aucun achat" in application.info[0].value


def dossier_de_travail(tmp_path):
    """Un dossier de données hors du dépôt, avec les exports et la table de correspondance des tests."""
    (tmp_path / "sumup").symlink_to(FIXTURES / "sumup")
    (tmp_path / "correspondances.csv").symlink_to(FIXTURES / "correspondances.csv")
    return tmp_path


def test_on_n_importe_aucun_document_dans_un_dossier_publie():
    application = lancer(FIXTURES)
    application.sidebar.radio[0].set_value("Envoyer un achat").run()
    assert not application.exception
    assert "publié avec le code" in application.warning[0].value


def test_l_envoi_propose_de_choisir_une_photo_ou_un_pdf(tmp_path):
    application = lancer(dossier_de_travail(tmp_path))
    application.sidebar.radio[0].set_value("Envoyer un achat").run()
    assert not application.exception
    assert not application.warning
    assert any("iPad" in legende.value for legende in application.caption)


def test_un_brouillon_n_est_pas_compte_dans_les_achats_du_mois(tmp_path):
    from retail_analytics import achats as module_achats
    from tests.test_achats import GROSSISTE, LIGNES_GROSSISTE, faire_achats, faire_lignes
    dossier = dossier_de_travail(tmp_path)
    module_achats.ecrire_achats(dossier / "achats", faire_achats({**GROSSISTE, "statut": "brouillon"}),
                                faire_lignes(*LIGNES_GROSSISTE))
    application = lancer(dossier)
    application.sidebar.radio[0].set_value("Achats").run()
    assert not application.exception
    assert "1 achat(s) en brouillon" in application.info[0].value
    assert [m.value for m in application.metric][:2] == ["0", "0,00 €"]
