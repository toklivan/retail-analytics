"""L'import d'un document : rangement, lecture, achat en brouillon, et refus des doublons."""

import json
from datetime import date

import pytest

from retail_analytics import achats, importation, lecture
from tests.test_lecture import TICKET, reponse


def fausse_lecture(document=TICKET, **changements):
    """Une lecture qui rend toujours le même document et compte ses appels."""
    def lire(contenu, type_mime):
        lire.appels.append(type_mime)
        return reponse(document, **changements)
    lire.appels = []
    return lire


def test_un_document_importe_devient_un_brouillon_avec_son_justificatif_et_sa_lecture(tmp_path):
    id_achat = importation.importer_document(tmp_path, "IMG_0042.JPG", b"photo", fausse_lecture())
    assert id_achat == "2026-03-03-001"
    documents, lignes = achats.lire_achats(tmp_path)
    achat = documents.iloc[0]
    assert (achat["statut"], achat["source"], achat["photo"]) == ("brouillon", "photo", "justificatifs/2026-03-03-001.jpg")
    assert achat["empreinte_photo"] == importation.empreinte(b"photo")
    assert len(lignes) == 2
    assert (tmp_path / "justificatifs" / "2026-03-03-001.jpg").read_bytes() == b"photo"
    assert list(lecture.lire_lectures(tmp_path)) == ["2026-03-03-001"]


def test_un_pdf_a_la_source_pdf(tmp_path):
    lire = fausse_lecture()
    importation.importer_document(tmp_path, "facture.pdf", b"%PDF", lire)
    assert lire.appels == ["application/pdf"]
    assert achats.lire_achats(tmp_path)[0]["source"].iloc[0] == "pdf"


def test_le_meme_fichier_n_est_ni_relu_ni_importe_deux_fois(tmp_path):
    importation.importer_document(tmp_path, "a.jpg", b"photo", fausse_lecture())
    lire = fausse_lecture()
    with pytest.raises(importation.DejaImporte, match="2026-03-03-001"):
        importation.importer_document(tmp_path, "copie.jpg", b"photo", lire)
    # Le service n'a pas été appelé : une lecture payée ne l'est pas deux fois.
    assert lire.appels == []
    assert len(achats.lire_achats(tmp_path)[0]) == 1


def test_deux_documents_du_meme_jour_ont_deux_numeros(tmp_path):
    importation.importer_document(tmp_path, "a.jpg", b"une", fausse_lecture())
    assert importation.importer_document(tmp_path, "b.jpg", b"deux", fausse_lecture()) == "2026-03-03-002"


def test_un_document_sans_date_lisible_prend_le_jour_de_l_import_et_garde_sa_date_vide(tmp_path):
    lire = fausse_lecture(date_document=None)
    id_achat = importation.importer_document(tmp_path, "a.jpg", b"photo", lire, aujourd_hui=date(2026, 12, 9))
    assert id_achat == "2026-12-09-001"
    assert achats.lire_achats(tmp_path)[0]["date_achat"].isna().all()


def test_un_format_refuse_n_appelle_pas_le_service_et_n_ecrit_rien(tmp_path):
    lire = fausse_lecture()
    with pytest.raises(ValueError, match="HEIC"):
        importation.importer_document(tmp_path, "IMG_0042.heic", b"photo", lire)
    assert lire.appels == [] and list(tmp_path.iterdir()) == []


def test_une_lecture_mal_formee_n_ecrit_rien(tmp_path):
    def lire(contenu, type_mime):
        return {"pages": []}
    with pytest.raises(ValueError, match="Lecture inutilisable"):
        importation.importer_document(tmp_path, "a.jpg", b"photo", lire)
    assert list(tmp_path.iterdir()) == []


def test_s_ajoute_aux_achats_deja_valides(tmp_path):
    # Un achat validé existe déjà ce jour-là : le brouillon prend le numéro suivant.
    document, lignes = lecture.achat_depuis_lecture(reponse(), "2026-03-03-001")
    achats.ecrire_achats(tmp_path, document.assign(statut="valide", empreinte_photo=None), lignes)
    assert importation.importer_document(tmp_path, "a.jpg", b"photo", fausse_lecture()) == "2026-03-03-002"
    documents, _ = achats.lire_achats(tmp_path)
    assert documents["statut"].tolist() == ["valide", "brouillon"]
