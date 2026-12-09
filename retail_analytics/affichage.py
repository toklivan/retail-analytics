"""Mise en forme des nombres pour un lecteur humain, aux conventions françaises."""

import pandas as pd

# Nom affiché de chaque moyen de paiement ; un moyen inconnu garde son libellé d'origine.
NOMS_MOYENS = {"especes": "Espèces", "carte": "Carte", "plateforme": "Uber Eats"}

# Nom affiché de chaque type de document d'achat.
NOMS_DOCUMENTS = {"facture_electronique": "Facture électronique", "facture_papier": "Facture papier",
                  "ticket": "Ticket de caisse", "sans_justificatif": "Sans justificatif"}

NOMS_DES_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
                 "septembre", "octobre", "novembre", "décembre"]

# Dans l'ordre de pandas : 0 pour lundi, 6 pour dimanche.
NOMS_DES_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def nombre(entier):
    """28578 -> '28 578'."""
    # Le format ',' sépare les milliers par une virgule ; on la remplace par une espace.
    return f"{entier:,}".replace(",", " ")


def euros(centimes):
    """1234560 -> '12 345,60 €'."""
    signe = "-" if centimes < 0 else ""
    return f"{signe}{nombre(abs(centimes) // 100)},{abs(centimes) % 100:02d} €"


def pourcentage(part):
    """0.0328 -> '3,3 %'."""
    return f"{part * 100:.1f} %".replace(".", ",")


def date_fr(moment):
    """Date au format JJ/MM/AAAA."""
    return moment.strftime("%d/%m/%Y")


def mois_fr(mois):
    """Mois au format MM/AAAA ; un mois vide (ticket sans journée connue) est nommé comme tel."""
    # pd.isna reconnaît toutes les formes de valeur manquante, dont celle d'un mois vide.
    if pd.isna(mois):
        return "sans journée"
    return mois.strftime("%m/%Y")


def mois_long(mois):
    """Mois en toutes lettres : 2026-09 -> 'septembre 2026'."""
    return f"{NOMS_DES_MOIS[mois.month - 1]} {mois.year}"


def evolution_fr(part):
    """0.1 -> '+10,0 %', -0.25 -> '-25,0 %' ; une évolution vide (rien à comparer) -> '-'."""
    if pd.isna(part):
        return "-"
    return ("+" if part > 0 else "") + pourcentage(part)


def heure_fr(heure_de_journee):
    """Heure de journée -> « 18 h » ; après minuit, 24 redevient « 0 h »."""
    return f"{heure_de_journee % 24} h"
