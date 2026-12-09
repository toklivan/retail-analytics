"""Achats du jeu fictif : livraisons, factures et tickets des fournisseurs (docs/donnees.md, section 9).

Les livraisons suivent les ventes déjà simulées. Chaque produit part d'un stock,
qui baisse avec les ventes ; un jour de livraison, le générateur commande ce qui
manque chez le fournisseur du produit. Le coût se déduit du prix de vente et d'un
taux de marque par rayon. Quelques événements sont cachés (hausse, promotion,
gratuités, remise de fidélité, facture tardive) et listés dans la vérité terrain.

Les achats ont leur propre tirage au hasard : ils ne changent pas les ventes.
Les montants sont en centimes entiers, tels qu'imprimés sur le document (HT ou TTC).
"""

import json
import math
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta

import pandas as pd

from retail_analytics.achats import COLONNES_ACHATS, COLONNES_LIGNES

# Un fournisseur par forme de document. `jours` : jours de livraison (lundi = 0).
# `colis` : vrai si le fournisseur vend par colis, faux s'il vend à l'unité.
FOURNISSEURS = {
    "Grossiste Exemple": {"rayons": ["Boissons", "Épicerie salée", "Épicerie sucrée", "Hygiène et entretien"],
                          "jours": {1}, "type_document": "facture_papier", "prix_saisis_en": "HT",
                          "source": "photo", "reference": "G", "colis": True, "code_barres": False},
    "Hyper Exemple": {"rayons": ["Crèmerie", "Surgelés et glaces", "Snacking"],
                      "jours": {0, 2, 4}, "type_document": "ticket", "prix_saisis_en": "TTC",
                      "source": "photo", "reference": None, "colis": False, "code_barres": True},
    "Cave Exemple": {"rayons": ["Alcools"],
                     "jours": {3}, "type_document": "facture_papier", "prix_saisis_en": "HT",
                     "source": "photo", "reference": "C", "colis": True, "code_barres": False},
    "Fournil Exemple": {"rayons": ["Boulangerie"],
                        "jours": {0, 1, 2, 3, 4, 5}, "type_document": "facture_electronique", "prix_saisis_en": "HT",
                        "source": "facture_electronique", "reference": "B", "colis": False, "code_barres": False},
    "Primeur Exemple": {"rayons": ["Fruits et légumes"],
                        "jours": {1, 4}, "type_document": "facture_papier", "prix_saisis_en": "HT",
                        "source": "export", "reference": "P", "colis": False, "code_barres": False},
}

# Produits qui ne s'achètent pas tels quels : les touches libres, et le café préparé sur place.
SANS_ACHAT = {"Fruits et légumes vrac", "Divers 20 %", "Café à emporter"}

# Taux de marque visé par rayon : marge / prix de vente HT.
TAUX_DE_MARQUE = {"Boissons": 0.30, "Alcools": 0.35, "Épicerie salée": 0.30, "Épicerie sucrée": 0.30,
                  "Crèmerie": 0.22, "Surgelés et glaces": 0.28, "Fruits et légumes": 0.35,
                  "Boulangerie": 0.40, "Snacking": 0.30, "Hygiène et entretien": 0.35}

# Sous le seuil, on commande ; on remonte jusqu'à seuil + écart entre deux livraisons.
# Le seuil : quelques jours de vente d'avance, plus un minimum en rayon pour absorber un gros panier.
JOURS_DE_SECURITE = 4
STOCK_MINIMAL = 10

# Les événements cachés, que l'outil doit retrouver.
HAUSSE = {"libelle": "Café moulu 250g", "date": date(2026, 6, 1), "taux": 0.08}
PROMOTION = {"libelle": "Chips nature 150g", "debut": date(2026, 4, 6), "fin": date(2026, 4, 26), "taux": 0.15}
GRATUITES = {"libelle": "Cola 33cl", "debut": date(2026, 6, 1), "fin": date(2026, 8, 31), "par_colis": 4}
REMISE_FIDELITE = 500   # bon de 5 € sur le premier ticket de l'hypermarché de chaque mois
REMISE_LIGNE = 0.15     # remise immédiate sur quelques lignes de l'hypermarché
FACTURE_TARDIVE = {"fournisseur": "Grossiste Exemple", "livraison": date(2026, 9, 8), "retard": 4}

# Les erreurs typiques du service de lecture, glissées dans quelques lectures de photos.
ERREURS_DE_LECTURE = ["chiffre mal lu", "ligne inventée", "total illisible"]
ERREURS_PAR_TYPE = 4
# Les chiffres qu'un lecteur confond sur un ticket thermique pâli : un 8 lu 3, un 1 lu 7...
CHIFFRES_CONFONDUS = {"0": "8", "1": "7", "3": "8", "5": "6", "6": "5", "7": "1", "8": "3"}


# --- Petits outils ---------------------------------------------------------

def fournisseur_du_produit(produit):
    for nom, fournisseur in FOURNISSEURS.items():
        if produit["rayon"] in fournisseur["rayons"]:
            return nom
    return None


def produits_achetes(produits):
    """Les produits qui ont un fournisseur, chacun avec le nom de ce fournisseur."""
    # Le numéro du produit dans le catalogue sert à fabriquer sa référence chez le fournisseur.
    return [dict(p, fournisseur=fournisseur_du_produit(p), numero=numero) for numero, p in enumerate(produits, start=1)
            if p["libelle"] not in SANS_ACHAT and fournisseur_du_produit(p)]


def colisage(produit):
    """Unités par colis : les produits bon marché se vendent par carton plus grand."""
    if not FOURNISSEURS[produit["fournisseur"]]["colis"]:
        return 1
    if produit["prix_ttc"] < 1.5:
        return 24
    if produit["prix_ttc"] < 3:
        return 12
    return 6


def libelle_imprime(libelle):
    """Le libellé tel qu'un fournisseur l'imprime : majuscules, sans accents. 'Café moulu' -> 'CAFE MOULU'."""
    # NFKD sépare chaque lettre accentuée en lettre + accent ; on ne garde que les caractères ASCII.
    # La ligature Œ ne se décompose pas : on l'écrit OE à la main.
    libelle = libelle.replace("Œ", "OE").replace("œ", "oe")
    sans_accents = unicodedata.normalize("NFKD", libelle).encode("ascii", "ignore").decode()
    return sans_accents.upper()


def cout_unitaire_ht(produit, jour):
    """Coût d'achat HT d'une unité, en centimes décimaux, avec la hausse cachée à partir de sa date."""
    prix_ht = produit["prix_ttc"] * 100 / (1 + produit["taux_tva"])
    cout = prix_ht * (1 - TAUX_DE_MARQUE[produit["rayon"]])
    if produit["libelle"] == HAUSSE["libelle"] and jour >= HAUSSE["date"]:
        cout *= 1 + HAUSSE["taux"]
    return cout


# --- Les livraisons ----------------------------------------------------------

def ventes_par_jour(journees):
    """{jour: Counter(libellé: quantité)}. Un article offert quitte aussi le rayon."""
    ventes = defaultdict(Counter)
    for journee in journees:
        for ticket in journee["tickets"]:
            for ligne in ticket["lignes"]:
                ventes[journee["ouverture"].date()][ligne["libelle"]] += ligne["quantite"]
    return ventes


def moyennes_par_mois(ventes):
    """{(libellé, mois): quantité vendue en moyenne par jour ouvert}."""
    totaux, jours = Counter(), Counter()
    for jour, quantites in ventes.items():
        jours[jour.month] += 1
        for libelle, quantite in quantites.items():
            totaux[libelle, jour.month] += quantite
    return {cle: total / jours[cle[1]] for cle, total in totaux.items()}


def seuil_et_cible(produit, moyenne):
    """Sous le seuil, on commande ; la commande remonte le stock jusqu'à la cible."""
    ecart = 7 / len(FOURNISSEURS[produit["fournisseur"]]["jours"])
    seuil = moyenne * (ecart + JOURS_DE_SECURITE) + STOCK_MINIMAL
    return seuil, seuil + moyenne * ecart


def simuler_livraisons(rng, produits, journees, debut, fin):
    """Livraisons de la période, et le stock le plus bas atteint par chaque produit.

    Chaque jour : d'abord les livraisons du matin, puis les ventes de la journée.
    Une livraison : {"fournisseur", "date", "lignes": [(produit, nombre de colis)]}.
    """
    ventes = ventes_par_jour(journees)
    moyennes = moyennes_par_mois(ventes)
    stock, plus_bas = {}, {}
    for p in produits:
        _, cible = seuil_et_cible(p, moyennes.get((p["libelle"], debut.month), 0))
        stock[p["libelle"]] = plus_bas[p["libelle"]] = math.ceil(cible * rng.uniform(0.6, 1.0))
    livraisons = []
    jour = debut
    while jour <= fin:
        for nom, fournisseur in FOURNISSEURS.items():
            if jour.weekday() not in fournisseur["jours"]:
                continue
            lignes = []
            for p in (p for p in produits if p["fournisseur"] == nom):
                seuil, cible = seuil_et_cible(p, moyennes.get((p["libelle"], jour.month), 0))
                if stock[p["libelle"]] < seuil:
                    colis = math.ceil((cible - stock[p["libelle"]]) / colisage(p))
                    stock[p["libelle"]] += colis * colisage(p)
                    lignes.append((p, colis))
            if lignes:
                livraisons.append({"fournisseur": nom, "date": jour, "lignes": lignes})
        for libelle, quantite in ventes.get(jour, {}).items():
            if libelle in stock:
                stock[libelle] -= quantite
                plus_bas[libelle] = min(plus_bas[libelle], stock[libelle])
        jour += timedelta(days=1)
    return livraisons, plus_bas


# --- Les documents -------------------------------------------------------------

def ligne_imprimee(rng, produit, colis, jour):
    """Une ligne d'achat telle qu'imprimée, avec les événements cachés qui la concernent."""
    fournisseur = FOURNISSEURS[produit["fournisseur"]]
    unites = colisage(produit)
    cout = cout_unitaire_ht(produit, jour)
    if fournisseur["prix_saisis_en"] == "TTC":
        prix_colis = round(cout * unites * (1 + produit["taux_tva"]))
    else:
        prix_colis = round(cout * unites)
    montant = prix_colis * colis
    remise = 0
    if produit["libelle"] == PROMOTION["libelle"] and PROMOTION["debut"] <= jour <= PROMOTION["fin"]:
        remise = round(montant * PROMOTION["taux"])
    elif fournisseur["prix_saisis_en"] == "TTC" and rng.random() < 0.05:
        remise = round(montant * REMISE_LIGNE)
    gratuites = 0
    if produit["libelle"] == GRATUITES["libelle"] and GRATUITES["debut"] <= jour <= GRATUITES["fin"]:
        gratuites = GRATUITES["par_colis"] * colis
    return {
        # Une référence interne inventée, propre au produit : G10077, C10630...
        "reference_fournisseur": f"{fournisseur['reference']}{10000 + 7 * produit['numero']}"
                                 if fournisseur["reference"] else None,
        "code_barres": produit["code_barres"] if fournisseur["code_barres"] else None,
        "libelle_document": libelle_imprime(produit["libelle"]),
        "libelle": produit["libelle"],
        "quantite_colis": colis,
        "unites_par_colis": unites,
        "unites_gratuites": gratuites,
        "prix_colis": prix_colis,
        "remise": remise,
        "montant_ligne": montant,
        "taux_tva": produit["taux_tva"],
    }


def date_du_document(livraison):
    """La date imprimée : celle de la livraison, sauf pour la facture tardive cachée."""
    if livraison["fournisseur"] == FACTURE_TARDIVE["fournisseur"] and livraison["date"] == FACTURE_TARDIVE["livraison"]:
        return livraison["date"] + timedelta(days=FACTURE_TARDIVE["retard"])
    return livraison["date"]


def creer_documents(rng, livraisons):
    """Tables `achats` et `lignes_achat`, au format lu par achats.py, tous les achats validés."""
    achats, lignes = [], []
    numeros = Counter()
    mois_remises = set()
    for livraison in sorted(livraisons, key=lambda l: (date_du_document(l), l["fournisseur"])):
        nom = livraison["fournisseur"]
        fournisseur = FOURNISSEURS[nom]
        jour = date_du_document(livraison)
        numeros[jour] += 1
        id_achat = f"{jour.isoformat()}-{numeros[jour]:03d}"
        du_document = [dict(ligne_imprimee(rng, p, colis, livraison["date"]), id_achat=id_achat, numero_ligne=n)
                       for n, (p, colis) in enumerate(livraison["lignes"], start=1)]
        sous_total = sum(l["montant_ligne"] - l["remise"] for l in du_document)
        remise_globale = 0
        # Le bon de fidélité ne sert que sur un ticket qui dépasse largement son montant.
        if fournisseur["type_document"] == "ticket" and jour.month not in mois_remises and sous_total > 4 * REMISE_FIDELITE:
            remise_globale = REMISE_FIDELITE
            mois_remises.add(jour.month)
        total = sous_total - remise_globale
        numeros[nom] += 1
        achats.append({
            "id_achat": id_achat, "type_document": fournisseur["type_document"], "fournisseur": nom,
            "date_achat": jour.isoformat(), "numero_document": f"{nom[:2].upper()}{numeros[nom]:05d}",
            "total_declare": total, "remise_globale": remise_globale,
            "prix_saisis_en": fournisseur["prix_saisis_en"], "source": fournisseur["source"],
            "statut": "valide", "photo": None, "empreinte_photo": None,
        })
        lignes += du_document
    return pd.DataFrame(achats, columns=COLONNES_ACHATS), pd.DataFrame(lignes, columns=COLONNES_LIGNES)


def verite_achats(achats, livraisons):
    """Ce que l'outil doit retrouver dans les achats fictifs."""
    facture = FACTURE_TARDIVE["livraison"] + timedelta(days=FACTURE_TARDIVE["retard"])
    tardive = achats[(achats["fournisseur"] == FACTURE_TARDIVE["fournisseur"])
                     & (achats["date_achat"] == facture.isoformat())]
    remises = achats[achats["remise_globale"] > 0]
    return {
        "nombre_documents": len(achats),
        # int() : le fichier JSON n'accepte que les nombres ordinaires de Python.
        "documents_par_fournisseur": {nom: int(n) for nom, n in achats["fournisseur"].value_counts().sort_index().items()},
        "nombre_lignes": sum(len(l["lignes"]) for l in livraisons),
        "hausse": {**HAUSSE, "date": HAUSSE["date"].isoformat()},
        "promotion": {**PROMOTION, "debut": PROMOTION["debut"].isoformat(), "fin": PROMOTION["fin"].isoformat()},
        "gratuites": {**GRATUITES, "debut": GRATUITES["debut"].isoformat(), "fin": GRATUITES["fin"].isoformat()},
        "remises_globales": {id_achat: int(remise) for id_achat, remise in zip(remises["id_achat"], remises["remise_globale"])},
        "facture_tardive": {"id_achat": tardive["id_achat"].iloc[0], "fournisseur": FACTURE_TARDIVE["fournisseur"],
                            "livraison": FACTURE_TARDIVE["livraison"].isoformat(), "facture": facture.isoformat()},
    }


# --- Les lectures des photos -----------------------------------------------------
# Pour chaque document photographié, la réponse que le service de lecture aurait rendue,
# au format imposé par lecture.py. Quelques-unes contiennent une erreur typique.

def texte_ou_rien(valeur):
    return None if pd.isna(valeur) else str(valeur)


def lecture_juste(achat, lignes):
    """Ce qu'un service sans erreur lirait sur ce document : ce qui est imprimé, montants en euros."""
    colis_imprime = FOURNISSEURS[achat["fournisseur"]]["colis"]
    return {
        "fournisseur": achat["fournisseur"],
        "type_document": "ticket" if achat["type_document"] == "ticket" else "facture",
        "numero_document": achat["numero_document"],
        "date_document": achat["date_achat"],
        "prix_en": achat["prix_saisis_en"],
        "total": int(achat["total_declare"]) / 100,
        "remise_globale": int(achat["remise_globale"]) / 100,
        "lignes": [{
            "reference": texte_ou_rien(ligne["reference_fournisseur"]),
            "code_barres": texte_ou_rien(ligne["code_barres"]),
            "libelle": ligne["libelle_document"],
            "quantite": int(ligne["quantite_colis"]),
            # Un ticket d'hypermarché n'imprime pas de colisage : le rattachement le retrouvera.
            "unites_par_colis": int(ligne["unites_par_colis"]) if colis_imprime else None,
            "unites_gratuites": int(ligne["unites_gratuites"]),
            "prix_unitaire": int(ligne["prix_colis"]) / 100,
            "remise": int(ligne["remise"]) / 100,
            "montant": int(ligne["montant_ligne"]) / 100,
            "taux_tva": round(float(ligne["taux_tva"]) * 100, 2),
        } for ligne in lignes],
    }


def reponse_du_service(document):
    """La réponse brute, de la même forme que celle de Mistral : le document rempli y est un texte JSON."""
    return {"model": "lecture-fictive", "pages": [], "document_annotation": json.dumps(document, ensure_ascii=False)}


def mal_lire_un_chiffre(rng, document):
    """Un chiffre confondu dans le prix ou le montant d'une ligne. Rend ce qui a été changé."""
    candidats = [(numero, champ) for numero in range(len(document["lignes"])) for champ in ["prix_unitaire", "montant"]]
    rng.shuffle(candidats)
    for numero, champ in candidats:
        imprime = round(document["lignes"][numero][champ] * 100)
        chiffres = str(imprime)
        positions = [i for i, chiffre in enumerate(chiffres) if chiffre in CHIFFRES_CONFONDUS]
        if positions:
            i = rng.choice(positions)
            lu = int(chiffres[:i] + CHIFFRES_CONFONDUS[chiffres[i]] + chiffres[i + 1:])
            document["lignes"][numero][champ] = lu / 100
            return {"numero_ligne": numero + 1, "champ": champ, "imprime": imprime, "lu": lu}
    raise ValueError("Aucun chiffre à confondre dans ce document")


def inventer_une_ligne(rng, document):
    """Une ligne lue deux fois : le service la répète juste en dessous. Rend le numéro de la ligne inventée."""
    numero = rng.randrange(len(document["lignes"]))
    document["lignes"].insert(numero + 1, dict(document["lignes"][numero]))
    return {"numero_ligne": numero + 2}


def effacer_le_total(rng, document):
    """Le total en bas du ticket est trop pâle : le service le laisse vide."""
    document["total"] = None
    return {}


ERREURS = {"chiffre mal lu": mal_lire_un_chiffre, "ligne inventée": inventer_une_ligne,
           "total illisible": effacer_le_total}


def creer_lectures(rng, achats, lignes):
    """{id_achat: réponse du service} pour chaque document photographié, et la liste des erreurs glissées."""
    photos = achats[achats["source"] == "photo"]
    par_achat = {id_achat: groupe.to_dict("records") for id_achat, groupe in lignes.groupby("id_achat")}
    documents = {achat["id_achat"]: lecture_juste(achat, par_achat[achat["id_achat"]])
                 for achat in photos.to_dict("records")}
    erreurs = []
    choisis = rng.sample(sorted(documents), len(ERREURS) * ERREURS_PAR_TYPE)
    for rang, id_achat in enumerate(choisis):
        # Les types d'erreur se suivent à tour de rôle : autant de chaque.
        nom = ERREURS_DE_LECTURE[rang % len(ERREURS_DE_LECTURE)]
        erreurs.append({"id_achat": id_achat, "erreur": nom, **ERREURS[nom](rng, documents[id_achat])})
    lectures = {id_achat: reponse_du_service(document) for id_achat, document in documents.items()}
    return lectures, sorted(erreurs, key=lambda e: e["id_achat"])
