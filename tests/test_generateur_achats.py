import random
from datetime import date

import pytest

from retail_analytics import generateur_achats as module


def produit(**champs):
    defaut = {"libelle": "Cola 33cl", "rayon": "Boissons", "prix_ttc": 1.30, "taux_tva": 0.055,
              "code_barres": "2000000000046", "fournisseur": "Grossiste Exemple", "numero": 4}
    return {**defaut, **champs}


def test_le_libelle_imprime_est_en_majuscules_sans_accents():
    assert module.libelle_imprime("Crème fraîche 20cl") == "CREME FRAICHE 20CL"
    assert module.libelle_imprime("Œufs x6") == "OEUFS X6"


@pytest.mark.parametrize("prix, attendu", [(1.30, 24), (2.60, 12), (5.90, 6)])
def test_le_colisage_depend_du_prix(prix, attendu):
    assert module.colisage(produit(prix_ttc=prix)) == attendu


def test_un_fournisseur_a_l_unite_livre_par_un():
    assert module.colisage(produit(rayon="Crèmerie", fournisseur="Hyper Exemple")) == 1


def test_les_touches_libres_ne_s_achetent_pas():
    libres = [produit(libelle="Divers 20 %", rayon="Divers", prix_ttc=None),
              produit(libelle="Fruits et légumes vrac", rayon="Fruits et légumes", prix_ttc=None)]
    assert module.produits_achetes(libres) == []


def test_le_cout_respecte_le_taux_de_marque_du_rayon():
    # 1,30 € TTC à 5,5 % : 123,22 centimes HT ; 30 % de marque laissent 86,26 centimes de coût.
    assert module.cout_unitaire_ht(produit(), date(2026, 3, 1)) == pytest.approx(130 / 1.055 * 0.70)


def test_un_ticket_ttc_imprime_le_prix_avec_la_tva():
    # Avec la graine 1, le premier tirage (0,13) ne déclenche pas la remise immédiate (5 % des lignes).
    ligne = module.ligne_imprimee(random.Random(1), produit(rayon="Crèmerie", fournisseur="Hyper Exemple", libelle="Lait 1L",
                                                prix_ttc=1.25), 3, date(2026, 3, 1))
    # 1,25 € TTC, 22 % de marque : coût 92,4 centimes HT, soit 97,5 centimes TTC, imprimés 98.
    assert (ligne["prix_colis"], ligne["montant_ligne"], ligne["reference_fournisseur"]) == (98, 294, None)
