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


# Une facture lue sans erreur, au format imposé au service de lecture.
def document_lu():
    ligne = {"reference": "G100", "code_barres": None, "libelle": "COLA 33CL", "quantite": 2, "unites_par_colis": 24,
             "unites_gratuites": 0, "prix_unitaire": 10.80, "remise": 0.0, "montant": 21.60, "taux_tva": 5.5}
    return {"fournisseur": "Grossiste Exemple", "type_document": "facture", "numero_document": "GR00001",
            "date_document": "2026-03-03", "prix_en": "HT", "total": 43.20, "remise_globale": 0.0,
            "lignes": [ligne, {**ligne, "reference": "G200"}]}


def test_un_chiffre_mal_lu_change_un_seul_chiffre_par_un_chiffre_ressemblant():
    document = document_lu()
    erreur = module.mal_lire_un_chiffre(random.Random(1), document)
    imprime, lu = str(erreur["imprime"]), str(erreur["lu"])
    differences = [(a, b) for a, b in zip(imprime, lu) if a != b]
    assert len(imprime) == len(lu) and len(differences) == 1
    assert module.CHIFFRES_CONFONDUS[differences[0][0]] == differences[0][1]
    ligne = document["lignes"][erreur["numero_ligne"] - 1]
    assert round(ligne[erreur["champ"]] * 100) == erreur["lu"]


def test_une_ligne_inventee_repete_la_ligne_du_dessus():
    document = document_lu()
    erreur = module.inventer_une_ligne(random.Random(1), document)
    assert len(document["lignes"]) == 3
    numero = erreur["numero_ligne"]
    assert document["lignes"][numero - 1] == document["lignes"][numero - 2]


def test_un_total_illisible_est_laisse_vide():
    document = document_lu()
    module.effacer_le_total(random.Random(1), document)
    assert document["total"] is None


def test_un_ticket_lu_n_a_pas_de_colisage_imprime():
    achat = {"fournisseur": "Hyper Exemple", "type_document": "ticket", "numero_document": "HY00001",
             "date_achat": "2026-03-02", "prix_saisis_en": "TTC", "total_declare": 294, "remise_globale": 0}
    ligne = dict(module.ligne_imprimee(random.Random(1), produit(rayon="Crèmerie", fournisseur="Hyper Exemple",
                                                                 libelle="Lait 1L", prix_ttc=1.25), 3, date(2026, 3, 1)))
    lu = module.lecture_juste(achat, [ligne])
    assert lu["type_document"] == "ticket"
    assert lu["lignes"][0]["unites_par_colis"] is None
    assert (lu["total"], lu["lignes"][0]["prix_unitaire"], lu["lignes"][0]["taux_tva"]) == (2.94, 0.98, 5.5)
