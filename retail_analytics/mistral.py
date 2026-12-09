"""Lecture réelle des photos et des PDF par le service de Mistral (docs/donnees.md, section 8).

Ce module est le seul à parler au service. Il envoie le document avec le format imposé
(lecture.SCHEMA_LECTURE) et rend la réponse brute, telle que Mistral l'a renvoyée.
Tout le reste (transformer la réponse en achat, contrôler, rattacher) se fait ailleurs.

La clé d'accès est lue dans le fichier `.env` à la racine du dépôt, jamais dans le code.
Les tests n'appellent jamais le service : ils passent un faux client à `lire_document`.
"""

import base64
import os
from pathlib import Path

from retail_analytics.lecture import SCHEMA_LECTURE

# Une version datée plutôt que « la dernière » : on change de modèle volontairement,
# et les lectures restent comparables d'un mois sur l'autre.
MODELE = "mistral-ocr-2512"

# Le fichier .env à la racine du dépôt, à côté de .env.exemple.
FICHIER_ENV = Path(__file__).parent.parent / ".env"

# Les formats envoyés au service, et leur type pour le service (type MIME).
FORMATS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf"}
MESSAGE_HEIC = ("Les photos HEIC ne sont pas lues. Envoyez la photo depuis l'application dans Safari "
                "(elle est alors convertie en JPEG), ou réglez l'iPhone sur « Le plus compatible » "
                "(Réglages > Appareil photo > Formats).")


def type_du_fichier(nom):
    """'facture.JPG' -> 'image/jpeg'. Un format que le service ne lit pas est refusé avec un message clair."""
    # rpartition coupe le nom au dernier point : 'a.b.jpg' -> ('a.b', '.', 'jpg').
    extension = "." + nom.rpartition(".")[2].lower()
    if extension in (".heic", ".heif"):
        raise ValueError(MESSAGE_HEIC)
    if extension not in FORMATS:
        raise ValueError(f"Format non lu : {nom}. Formats acceptés : JPEG, PNG ou PDF.")
    return FORMATS[extension]


def document_a_envoyer(contenu, type_mime):
    """Le document tel que le service l'attend : le fichier encodé en base64 dans une adresse « data: ».

    Le base64 écrit n'importe quel fichier avec des lettres et des chiffres, pour le glisser dans du texte.
    """
    adresse = f"data:{type_mime};base64,{base64.b64encode(contenu).decode('ascii')}"
    if type_mime == "application/pdf":
        return {"type": "document_url", "document_url": adresse}
    return {"type": "image_url", "image_url": adresse}


def format_impose():
    """Le format que le service doit remplir. strict : il ne peut ni ajouter ni oublier un champ."""
    return {"type": "json_schema",
            "json_schema": {"name": "achat", "schema_definition": SCHEMA_LECTURE, "strict": True}}


def lire_document(client, contenu, type_mime):
    """Envoie le document au service et rend sa réponse brute, sous forme de dictionnaire."""
    reponse = client.ocr.process(model=MODELE, document=document_a_envoyer(contenu, type_mime),
                                 document_annotation_format=format_impose(), include_image_base64=False)
    # model_dump transforme la réponse du SDK en dictionnaire, prêt à être enregistré en JSON.
    return reponse.model_dump(mode="json", by_alias=True)


def client_mistral():
    """Le client du service, avec la clé lue dans `.env`. Sans clé, un message dit quoi faire."""
    # Les imports sont faits ici : le reste de l'outil, et les tests, n'ont pas besoin du SDK.
    from dotenv import load_dotenv
    from mistralai.client import Mistral

    # load_dotenv copie les lignes CLE=valeur du fichier .env dans les variables d'environnement.
    load_dotenv(FICHIER_ENV)
    cle = os.environ.get("MISTRAL_API_KEY")
    if not cle:
        raise ValueError("Clé MISTRAL_API_KEY absente : l'ajouter dans le fichier .env à la racine du dépôt "
                         "(modèle dans .env.exemple).")
    return Mistral(api_key=cle)
