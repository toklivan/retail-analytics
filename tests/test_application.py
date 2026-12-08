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
                                   "Fiabilité des données"])
def test_chaque_ecran_s_affiche_sans_erreur(ecran):
    application = lancer(FIXTURES)
    application.sidebar.radio[0].set_value(ecran).run()
    assert not application.exception
    assert application.header[0].value.startswith(ecran)
