from pathlib import Path

import pandas as pd
import pytest

from retail_analytics import avancement

FEUILLE = """# Feuille de route

## Phase 1 : comprendre les ventes

### v0.1.0 : les fondations (Livré)

> Mes données sont-elles exploitables ?

- Un point qui n'est pas une étape

### v0.2.0 : les achats (En cours)

> Je prends ma facture en photo.

> Une citation plus bas, qui n'est pas la question.

- [x] Modèle des achats
- [ ] Écran de validation & saisie

## Phase 2 : piloter

### v0.3.0 : le pilotage (Prévu)

## Pistes après la v1

- [ ] Une piste qui n'appartient à aucune version
"""


def test_lit_les_versions_avec_leur_phase_leur_etat_et_leur_question():
    versions, _ = avancement.lire_feuille_de_route(FEUILLE)
    assert versions["version"].tolist() == ["v0.1.0", "v0.2.0", "v0.3.0"]
    assert versions["etat"].tolist() == ["Livré", "En cours", "Prévu"]
    assert versions["phase"].tolist() == ["Phase 1 : comprendre les ventes"] * 2 + ["Phase 2 : piloter"]
    assert versions.loc[1, "question"] == "Je prends ma facture en photo."
    assert pd.isna(versions.loc[2, "question"])


def test_lit_les_etapes_de_chaque_version_seulement():
    _, etapes = avancement.lire_feuille_de_route(FEUILLE)
    assert etapes["version"].tolist() == ["v0.2.0", "v0.2.0"]
    assert etapes["faite"].tolist() == [True, False]


def test_compte_les_fonctions_de_test():
    textes = ["def test_a():\n    pass\n\ndef aide():\n    pass\n", "def test_b():\n    x = 'def test_c'\n"]
    assert avancement.compter_tests(textes) == 2


def test_construit_la_page():
    versions, etapes = avancement.lire_feuille_de_route(FEUILLE)
    page = avancement.construire_page(versions, etapes, 1234, pd.Timestamp("2026-12-08"))
    assert "Page établie le 08/12/2026" in page
    assert "1 sur 3" in page   # versions livrées
    assert "1 sur 2" in page   # étapes de la version en cours
    assert "1 234" in page
    assert '<progress value="1" max="2">' in page
    # Un texte de la feuille de route est échappé : « & » ne casse pas la page.
    assert "Écran de validation &amp; saisie" in page
    # Une version sans question n'affiche pas « nan ».
    assert "nan" not in page


def test_refuse_une_feuille_sans_version():
    with pytest.raises(ValueError, match="Aucune version"):
        avancement.construire_page(*avancement.lire_feuille_de_route("# Vide\n"), 0, pd.Timestamp("2026-12-08"))


def test_chaque_version_de_la_vraie_feuille_de_route_est_lue():
    # Garde-fou : un titre de version mal écrit dans ROADMAP.md disparaîtrait de la page sans bruit.
    texte = (Path(__file__).parent.parent / "ROADMAP.md").read_text(encoding="utf-8")
    versions, etapes = avancement.lire_feuille_de_route(texte)
    titres = [ligne for ligne in texte.splitlines() if ligne.startswith("### v")]
    assert len(versions) == len(titres)
    assert versions["phase"].notna().all()
    assert set(etapes["version"]) <= set(versions.loc[versions["etat"] == "En cours", "version"])
