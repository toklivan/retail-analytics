"""L'appel au service de lecture, vérifié avec un faux client : aucun test ne contacte Mistral."""

import base64

import pytest

from retail_analytics import mistral
from retail_analytics.lecture import SCHEMA_LECTURE


class FauxClient:
    """Imite le client du SDK : retient ce qu'on lui envoie et rend une réponse préparée."""

    def __init__(self, reponse):
        self.reponse, self.envois = reponse, []
        # self.ocr.process(...) doit exister, comme sur le vrai client.
        self.ocr = self

    def process(self, **parametres):
        self.envois.append(parametres)
        return self.reponse


class FausseReponse:
    def model_dump(self, mode, by_alias):
        return {"pages": [], "model": mistral.MODELE, "document_annotation": "{}",
                "usage_info": {"pages_processed": 1, "doc_size_bytes": 3}}


@pytest.mark.parametrize("nom, attendu", [("facture.jpg", "image/jpeg"), ("TICKET.JPEG", "image/jpeg"),
                                          ("scan.png", "image/png"), ("facture.2026.pdf", "application/pdf")])
def test_reconnait_les_formats_lus(nom, attendu):
    assert mistral.type_du_fichier(nom) == attendu


def test_une_photo_heic_est_refusee_avec_la_marche_a_suivre():
    with pytest.raises(ValueError, match="Le plus compatible"):
        mistral.type_du_fichier("IMG_0042.HEIC")


def test_un_format_inconnu_est_refuse():
    with pytest.raises(ValueError, match="Format non lu"):
        mistral.type_du_fichier("facture.docx")


def test_une_image_part_en_image_url_et_un_pdf_en_document_url():
    image = mistral.document_a_envoyer(b"abc", "image/png")
    assert image == {"type": "image_url", "image_url": "data:image/png;base64," + base64.b64encode(b"abc").decode()}
    assert mistral.document_a_envoyer(b"abc", "application/pdf")["type"] == "document_url"


def test_envoie_le_modele_fixe_et_le_format_impose_et_rend_la_reponse_brute():
    client = FauxClient(FausseReponse())
    reponse = mistral.lire_document(client, b"abc", "image/jpeg")
    envoi = client.envois[0]
    assert envoi["model"] == mistral.MODELE
    assert envoi["document_annotation_format"]["json_schema"]["schema_definition"] is SCHEMA_LECTURE
    assert envoi["document_annotation_format"]["json_schema"]["strict"] is True
    assert reponse["document_annotation"] == "{}"


def test_sans_cle_le_message_dit_ou_la_mettre(monkeypatch, tmp_path):
    # monkeypatch modifie l'environnement le temps du test : ici, pas de clé, et un .env qui n'existe pas.
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.setattr(mistral, "FICHIER_ENV", tmp_path / ".env")
    with pytest.raises(ValueError, match=".env"):
        mistral.client_mistral()
