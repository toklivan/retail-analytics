"""Adaptateur des photos : de la réponse du service de lecture aux tables des achats (docs/donnees.md, section 8).

Le service lit l'image et remplit un format imposé, décrit ici par `SCHEMA_LECTURE`.
Sa réponse brute est enregistrée telle quelle dans `lectures/<id_achat>.json`, à côté
des achats : on peut toujours relire ce que le service a vraiment rendu.

Ce module transforme une réponse en un achat en brouillon, au format de achats.py.
Il ne devine rien : une valeur illisible reste vide, et ce sont les contrôles qui la
signalent. Une réponse dont la forme même est fausse est refusée avec un message clair.
Les tests n'appellent jamais le service : ils lisent des réponses enregistrées.
"""

import json
import math

import pandas as pd

from retail_analytics.achats import COLONNES_ACHATS, COLONNES_LIGNES, ENTIERS_ACHATS, ENTIERS_LIGNES

DOSSIER_LECTURES = "lectures"


def _nombre(description):
    # Un champ que le service laisse à null quand il ne peut pas le lire.
    return {"type": ["number", "null"], "description": description}


def _texte(description):
    return {"type": ["string", "null"], "description": description}


# Le format imposé au service de lecture, au standard JSON Schema. Les descriptions sont
# les consignes données au service. Les montants sont en euros, tels qu'imprimés.
SCHEMA_LECTURE = {
    "type": "object",
    "properties": {
        "fournisseur": _texte("Nom du fournisseur ou de l'enseigne, tel qu'imprimé en tête du document."),
        "type_document": {"type": "string", "enum": ["facture", "ticket"],
                          "description": "facture pour une facture, ticket pour un ticket de caisse."},
        "numero_document": _texte("Numéro de la facture ou du ticket, tel qu'imprimé."),
        "date_document": _texte("Date du document, au format AAAA-MM-JJ."),
        "prix_en": {"type": "string", "enum": ["HT", "TTC"],
                    "description": "HT si les prix des lignes sont hors taxes, TTC s'ils comprennent la TVA."},
        "total": _nombre(
            "Total du document en euros, dans la même unité que les prix des lignes (HT ou TTC), "
            "après les remises. null s'il est illisible."),
        "remise_globale": _nombre("Remise sur l'ensemble du document (bon d'achat, avoir), en euros, "
                                  "en nombre positif. 0 s'il n'y en a pas."),
        "lignes": {
            "type": "array",
            "description": "Les articles, dans l'ordre du document. Ne jamais inventer une ligne absente.",
            "items": {
                "type": "object",
                "properties": {
                    "reference": _texte("Référence de l'article chez le fournisseur, s'il y en a une."),
                    "code_barres": _texte("Code-barres EAN de l'article, s'il est imprimé."),
                    "libelle": _texte("Désignation de l'article, telle qu'imprimée."),
                    "quantite": _nombre("Nombre de colis, ou d'unités si l'article est vendu à l'unité."),
                    "unites_par_colis": _nombre("Nombre d'unités dans un colis, s'il est imprimé."),
                    "unites_gratuites": _nombre("Unités offertes en plus, s'il y en a. 0 sinon."),
                    "prix_unitaire": _nombre("Prix d'un colis, ou d'une unité, en euros."),
                    "remise": _nombre("Remise sur la ligne, en euros, en nombre positif. 0 s'il n'y en a pas."),
                    "montant": _nombre("Montant de la ligne avant sa remise, en euros."),
                    "taux_tva": _nombre("Taux de TVA de la ligne, en pourcentage : 5.5, 10 ou 20."),
                },
                "required": ["reference", "code_barres", "libelle", "quantite", "unites_par_colis",
                             "unites_gratuites", "prix_unitaire", "remise", "montant", "taux_tva"],
                # Le service ne doit rien ajouter d'autre que les champs demandés.
                "additionalProperties": False,
            },
        },
    },
    "required": ["fournisseur", "type_document", "numero_document", "date_document", "prix_en",
                 "total", "remise_globale", "lignes"],
    "additionalProperties": False,
}
CHAMPS_LIGNE = SCHEMA_LECTURE["properties"]["lignes"]["items"]["required"]
TYPES_DOCUMENT = {"facture": "facture_papier", "ticket": "ticket"}


# --- La réponse du service -----------------------------------------------------

def annotation(reponse):
    """Le document rempli selon le format imposé, extrait de la réponse brute du service.

    Mistral le rend dans le champ `document_annotation`, sous forme de texte JSON.
    """
    if "document_annotation" not in reponse:
        raise ValueError("Lecture inutilisable : la réponse ne contient pas de document rempli")
    contenu = reponse["document_annotation"]
    try:
        # json.loads transforme un texte JSON en dictionnaire Python.
        contenu = json.loads(contenu) if isinstance(contenu, str) else contenu
    except json.JSONDecodeError as erreur:
        raise ValueError(f"Lecture inutilisable : document rempli illisible ({erreur})") from erreur
    verifier_forme(contenu)
    return contenu


def verifier_forme(document):
    """Refuse un document dont la forme ne suit pas le format imposé. Le contenu n'est pas jugé ici."""
    if not isinstance(document, dict):
        raise ValueError("Lecture inutilisable : le document rempli n'est pas un objet")
    manquants = [champ for champ in SCHEMA_LECTURE["required"] if champ not in document]
    if manquants:
        raise ValueError(f"Lecture inutilisable : champs absents {manquants}")
    for champ in ["type_document", "prix_en"]:
        permises = SCHEMA_LECTURE["properties"][champ]["enum"]
        if document[champ] not in permises:
            raise ValueError(f"Lecture inutilisable : {champ} vaut {document[champ]!r}, attendu l'un de {permises}")
    if not isinstance(document["lignes"], list):
        raise ValueError("Lecture inutilisable : les lignes ne forment pas une liste")
    for numero, ligne in enumerate(document["lignes"], start=1):
        if not isinstance(ligne, dict) or any(champ not in ligne for champ in CHAMPS_LIGNE):
            raise ValueError(f"Lecture inutilisable : la ligne {numero} ne suit pas le format imposé")


# --- Les valeurs lues ----------------------------------------------------------
# Une valeur qui n'a pas la forme attendue devient vide (None) : elle n'est jamais devinée.

def est_nombre(valeur):
    # True et False sont aussi des nombres pour Python : on les écarte.
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool) and math.isfinite(valeur)


def centimes(valeur):
    """12.4 -> 1240. Les montants sont gardés en centimes entiers, comme dans tout l'outil."""
    return round(valeur * 100) if est_nombre(valeur) else None


def entier(valeur):
    """3 ou 3.0 -> 3 ; 2.5 -> vide : une quantité décimale n'a pas sa place dans un nombre de colis."""
    return int(valeur) if est_nombre(valeur) and float(valeur).is_integer() else None


def taux(valeur):
    """5.5 -> 0.055. L'arrondi efface les traces du calcul en nombres décimaux."""
    return round(valeur / 100, 4) if est_nombre(valeur) else None


def texte(valeur):
    """Un texte non vide, sans espaces autour ; vide sinon."""
    return valeur.strip() if isinstance(valeur, str) and valeur.strip() else None


# --- De la lecture aux tables des achats -----------------------------------------

def achat_depuis_lecture(reponse, id_achat, source="photo", photo=None, empreinte_photo=None):
    """Un achat en brouillon et ses lignes, aux formats de achats.py, à partir d'une réponse du service.

    Les lignes ne sont pas encore rattachées à un produit : c'est le rôle de rattachement.py.
    Une date illisible reste vide.
    """
    document = annotation(reponse)
    achat = {
        "id_achat": id_achat, "type_document": TYPES_DOCUMENT[document["type_document"]],
        "fournisseur": texte(document["fournisseur"]),
        # errors="coerce" rend une date vide (NaT) au lieu d'une erreur si le texte n'est pas une date.
        "date_achat": pd.to_datetime(texte(document["date_document"]), format="%Y-%m-%d", errors="coerce"),
        "numero_document": texte(document["numero_document"]),
        "total_declare": centimes(document["total"]), "remise_globale": centimes(document["remise_globale"]),
        "prix_saisis_en": document["prix_en"], "source": source, "statut": "brouillon",
        "photo": photo, "empreinte_photo": empreinte_photo,
    }
    lignes = [{
        "id_achat": id_achat, "numero_ligne": numero,
        "reference_fournisseur": texte(ligne["reference"]), "code_barres": texte(ligne["code_barres"]),
        "libelle_document": texte(ligne["libelle"]), "libelle": None,
        "quantite_colis": entier(ligne["quantite"]), "unites_par_colis": entier(ligne["unites_par_colis"]),
        "unites_gratuites": entier(ligne["unites_gratuites"]), "prix_colis": centimes(ligne["prix_unitaire"]),
        "remise": centimes(ligne["remise"]), "montant_ligne": centimes(ligne["montant"]),
        "taux_tva": taux(ligne["taux_tva"]),
    } for numero, ligne in enumerate(document["lignes"], start=1)]
    return mettre_aux_types(pd.DataFrame([achat], columns=COLONNES_ACHATS),
                            pd.DataFrame(lignes, columns=COLONNES_LIGNES))


def mettre_aux_types(achats, lignes):
    """Les mêmes types que ceux rendus par achats.lire_achats : texte, entiers avec vide, dates, taux décimaux."""
    textes_achats = {c: "str" for c in COLONNES_ACHATS if c not in ["date_achat", *ENTIERS_ACHATS]}
    textes_lignes = {c: "str" for c in COLONNES_LIGNES if c not in [*ENTIERS_LIGNES, "taux_tva"]}
    achats = achats.astype({**textes_achats, **{c: "Int64" for c in ENTIERS_ACHATS}, "date_achat": "datetime64[ns]"})
    lignes = lignes.astype({**textes_lignes, **{c: "Int64" for c in ENTIERS_LIGNES}, "taux_tva": "float64"})
    return achats, lignes


def achats_depuis_lectures(lectures):
    """Tous les achats en brouillon tirés de {id_achat: réponse}, et les lectures refusées avec leur raison.

    Une lecture refusée n'arrête pas les autres : elle est listée à part, pour être reprise.
    """
    tables, refusees = [], {}
    for id_achat, reponse in lectures.items():
        try:
            tables.append(achat_depuis_lecture(reponse, id_achat))
        except ValueError as erreur:
            refusees[id_achat] = str(erreur)
    if not tables:
        return (*mettre_aux_types(pd.DataFrame(columns=COLONNES_ACHATS), pd.DataFrame(columns=COLONNES_LIGNES)), refusees)
    achats = pd.concat([achat for achat, _ in tables], ignore_index=True)
    lignes = pd.concat([lignes for _, lignes in tables], ignore_index=True)
    return achats, lignes, refusees


# --- Les fichiers --------------------------------------------------------------

def ecrire_lecture(dossier_achats, id_achat, reponse):
    """Enregistre la réponse brute du service dans `lectures/<id_achat>.json`."""
    dossier = dossier_achats / DOSSIER_LECTURES
    dossier.mkdir(parents=True, exist_ok=True)
    texte_json = json.dumps(reponse, indent=2, ensure_ascii=False) + "\n"
    (dossier / f"{id_achat}.json").write_text(texte_json, encoding="utf-8")


def lire_lectures(dossier_achats):
    """{id_achat: réponse brute} pour chaque lecture enregistrée ; vide s'il n'y en a aucune."""
    dossier = dossier_achats / DOSSIER_LECTURES
    # .stem est le nom du fichier sans son extension : l'identifiant de l'achat.
    return {chemin.stem: json.loads(chemin.read_text(encoding="utf-8")) for chemin in sorted(dossier.glob("*.json"))}
