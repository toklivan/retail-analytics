"""Taux de TVA français et passage du TTC au HT."""

from decimal import ROUND_HALF_UP, Decimal

# Taux légaux en France métropolitaine : normal, intermédiaire, réduit, particulier.
TAUX_LEGAUX = (0.20, 0.10, 0.055, 0.021)


def ht_depuis_ttc(ttc_centimes, taux):
    """Montant HT en centimes, arrondi au centime le plus proche (0,5 vers le haut)."""
    # Decimal calcule en base 10, comme à la main : 0,5 reste exactement 0,5, ce que les
    # nombres décimaux ordinaires ne garantissent pas.
    ht = Decimal(int(ttc_centimes)) / (1 + Decimal(str(taux)))
    return int(ht.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def taux_legal(taux):
    """Vrai si le taux est l'un des taux légaux (à l'arrondi près des décimaux)."""
    return any(abs(taux - legal) < 1e-9 for legal in TAUX_LEGAUX)
