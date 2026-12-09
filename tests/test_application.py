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


# --- L'écran de validation ---------------------------------------------------

def dossier_avec_brouillon(tmp_path, **changements):
    """Le grossiste validé des tests, et une nouvelle facture en brouillon, juste sauf changement demandé."""
    from retail_analytics import achats as module_achats, lecture as module_lecture
    from tests.test_achats import GROSSISTE, LIGNES_GROSSISTE, faire_achats, faire_lignes
    from tests.test_validation import BROUILLON, LIGNES_BROUILLON
    dossier = dossier_de_travail(tmp_path)
    module_achats.ecrire_achats(dossier / "achats",
                                faire_achats({**GROSSISTE, "total_declare": 5088}, {**BROUILLON, **changements}),
                                faire_lignes(*LIGNES_GROSSISTE, *LIGNES_BROUILLON))
    return dossier


def ecran_validation(dossier):
    application = lancer(dossier)
    application.sidebar.radio[0].set_value("Valider les achats").run()
    assert not application.exception
    return application


def bouton(application, texte):
    return next(b for b in application.button if b.label == texte)


def test_sans_brouillon_l_ecran_le_dit(tmp_path):
    application = ecran_validation(dossier_de_travail(tmp_path))
    assert "Aucun achat en brouillon" in application.info[0].value


def test_un_brouillon_juste_se_valide_et_la_memoire_apprend(tmp_path):
    from retail_analytics import achats as module_achats
    dossier = dossier_avec_brouillon(tmp_path)
    application = ecran_validation(dossier)
    assert "tombe juste" in application.success[0].value
    bouton(application, "Valider").click().run()
    assert not application.exception
    assert "validé" in application.success[0].value
    documents, _ = module_achats.lire_achats(dossier / "achats")
    assert (documents["statut"] == "valide").all()
    assert (dossier / "achats" / "correspondances_fournisseurs.csv").exists()


def test_un_total_faux_empeche_de_valider(tmp_path):
    application = ecran_validation(dossier_avec_brouillon(tmp_path, total_declare=3300))
    assert application.error[0].value == ("À corriger : la somme des lignes (33,60 €) ne tombe pas sur le total "
                                          "du document (33,00 €).")
    assert bouton(application, "Valider").disabled


def test_corriger_le_total_a_l_ecran_permet_de_valider(tmp_path):
    application = ecran_validation(dossier_avec_brouillon(tmp_path, total_declare=3300))
    next(n for n in application.number_input if n.label.startswith("Total")).set_value(33.60).run()
    assert not application.error
    assert not bouton(application, "Valider").disabled


def test_supprimer_un_brouillon(tmp_path):
    from retail_analytics import achats as module_achats
    dossier = dossier_avec_brouillon(tmp_path)
    application = ecran_validation(dossier)
    bouton(application, "Supprimer le brouillon").click().run()
    assert "supprimé" in application.success[0].value
    documents, _ = module_achats.lire_achats(dossier / "achats")
    assert documents["statut"].tolist() == ["valide"]


def test_une_saisie_a_la_main_cree_un_brouillon_a_completer(tmp_path):
    from retail_analytics import achats as module_achats
    dossier = dossier_avec_brouillon(tmp_path)
    application = ecran_validation(dossier)
    formulaire = application.get("form")[0]
    next(s for s in formulaire.selectbox if s.label == "Fournisseur").set_value("Grossiste Exemple")
    bouton(application, "Créer le brouillon").click().run()
    assert not application.exception
    assert "créé" in application.success[0].value
    documents, _ = module_achats.lire_achats(dossier / "achats")
    assert documents.loc[documents["source"] == "manuel", "statut"].tolist() == ["brouillon"]
    # Le nouveau brouillon, sans ligne, ne peut pas être validé tel quel.
    assert any("aucune ligne" in erreur.value for erreur in application.error)


def test_dans_un_dossier_publie_on_regarde_sans_rien_enregistrer():
    application = ecran_validation(FIXTURES)
    assert "publié avec le code" in application.warning[0].value
