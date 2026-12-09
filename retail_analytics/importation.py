"""Import d'une photo ou d'un PDF d'achat : du fichier envoyé à l'achat en brouillon (docs/donnees.md, section 8).

Le circuit, dans l'ordre :
1. le format est vérifié (JPEG, PNG ou PDF) ;
2. une photo déjà importée est reconnue à son empreinte, et refusée ;
3. le document est lu par le service ;
4. le justificatif est rangé dans `justificatifs/`, la réponse brute dans `lectures/`,
   et l'achat est ajouté en brouillon aux tables des achats.

Rien n'est écrit si une étape échoue. Le service est passé en paramètre (`lire`) :
les tests utilisent une fausse lecture, sans réseau. Le rattachement aux produits et
la validation se font ensuite, à l'écran : un brouillon n'entre jamais dans le stock.
"""

import hashlib
from datetime import date

import pandas as pd

from retail_analytics.achats import ecrire_achats, lire_achats
from retail_analytics.lecture import achat_depuis_lecture, ecrire_lecture
from retail_analytics.mistral import type_du_fichier

DOSSIER_JUSTIFICATIFS = "justificatifs"


class DejaImporte(ValueError):
    """Le même fichier a déjà été importé : on ne paie pas deux fois sa lecture, et l'achat n'entre qu'une fois."""


def empreinte(contenu):
    """Empreinte SHA-256 du fichier : deux fichiers identiques ont la même, deux fichiers différents jamais en pratique."""
    return hashlib.sha256(contenu).hexdigest()


def nouvel_identifiant(achats, jour):
    """'AAAA-MM-JJ-NNN' : le jour du document, puis le premier numéro libre ce jour-là."""
    prefixe = jour.isoformat()
    pris = achats["id_achat"][achats["id_achat"].str.startswith(prefixe)]
    # Le numéro est ce qui suit le dernier tiret : '2026-03-02-004' -> 4.
    dernier = pris.str.rpartition("-")[2].astype(int).max() if not pris.empty else 0
    return f"{prefixe}-{dernier + 1:03d}"


def importer_document(dossier_achats, nom_fichier, contenu, lire, aujourd_hui=None):
    """Lit un document et l'ajoute en brouillon aux achats du dossier. Rend l'identifiant de l'achat.

    `lire(contenu, type_mime)` rend la réponse brute du service. Un document sans date lisible
    prend la date du jour de l'import dans son identifiant ; sa date d'achat, elle, reste vide.
    """
    type_mime = type_du_fichier(nom_fichier)
    achats, lignes = lire_achats(dossier_achats)
    cle = empreinte(contenu)
    deja = achats.loc[achats["empreinte_photo"] == cle, "id_achat"]
    if not deja.empty:
        raise DejaImporte(f"Ce document a déjà été importé : achat {deja.iloc[0]}.")

    reponse = lire(contenu, type_mime)
    # Une première lecture, sous un identifiant provisoire, donne la date qui sert à choisir le vrai.
    achat, _ = achat_depuis_lecture(reponse, "provisoire")
    date_lue = achat["date_achat"].iloc[0]
    jour = date_lue.date() if pd.notna(date_lue) else (aujourd_hui or date.today())
    id_achat = nouvel_identifiant(achats, jour)

    extension = nom_fichier.rpartition(".")[2].lower()
    chemin_photo = f"{DOSSIER_JUSTIFICATIFS}/{id_achat}.{extension}"
    source = "pdf" if type_mime == "application/pdf" else "photo"
    achat, lignes_lues = achat_depuis_lecture(reponse, id_achat, source=source, photo=chemin_photo,
                                              empreinte_photo=cle)

    (dossier_achats / DOSSIER_JUSTIFICATIFS).mkdir(parents=True, exist_ok=True)
    (dossier_achats / chemin_photo).write_bytes(contenu)
    ecrire_lecture(dossier_achats, id_achat, reponse)
    # Une table vide ne s'ajoute pas : pandas ne saurait pas quel type donner à ses colonnes.
    tous = pd.concat([achats, achat], ignore_index=True) if not achats.empty else achat
    toutes = pd.concat([lignes, lignes_lues], ignore_index=True) if not lignes.empty else lignes_lues
    ecrire_achats(dossier_achats, tous, toutes)
    return id_achat
