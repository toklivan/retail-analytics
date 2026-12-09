"""Les achats du jeu fictif cachent des événements connus ; l'outil doit les retrouver."""

import random

import pandas as pd
import pytest

from retail_analytics import achats, controles_achats, generateur, generateur_achats
from retail_analytics.catalogue import lister_produits


@pytest.fixture(scope="module")
def jeu(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("fictif")
    verite = generateur.generer(dossier, tmp_path_factory.mktemp("exemple"))
    documents, lignes = achats.lire_achats(dossier / "achats")
    return verite["achats"], documents, lignes, achats.completer_lignes(documents, lignes)


def couts(completes, libelle, debut=None, fin=None):
    """Coûts unitaires HT d'un produit, achetés entre deux dates (bornes comprises)."""
    lignes = completes[completes["libelle"] == libelle]
    dates = lignes["date_achat"]
    garde = pd.Series(True, index=lignes.index)
    if debut:
        garde &= dates >= pd.Timestamp(debut)
    if fin:
        garde &= dates <= pd.Timestamp(fin)
    return lignes.loc[garde, "cout_unitaire_ht"], lignes.loc[~garde, "cout_unitaire_ht"]


def test_relit_tous_les_documents_et_toutes_les_lignes(jeu):
    verite, documents, lignes, _ = jeu
    assert len(documents) == verite["nombre_documents"]
    assert len(lignes) == verite["nombre_lignes"]
    assert documents["fournisseur"].value_counts().to_dict() == verite["documents_par_fournisseur"]


def test_entre_40_et_80_documents_par_mois_complet(jeu):
    _, documents, _, _ = jeu
    par_mois = documents.groupby(documents["date_achat"].dt.to_period("M")).size()
    # Le dernier mois est incomplet, comme les ventes.
    assert par_mois.iloc[:-1].between(40, 80).all()


def test_le_jeu_de_reference_passe_tous_les_controles(jeu):
    _, documents, lignes, _ = jeu
    for nom, ecarts in controles_achats.controler_achats(documents, lignes).items():
        assert ecarts.empty, nom


def test_retrouve_la_hausse_de_prix(jeu):
    verite, _, _, completes = jeu
    hausse = verite["hausse"]
    apres, avant = couts(completes, hausse["libelle"], debut=hausse["date"])
    assert not avant.empty and not apres.empty
    # Le prix du colis est arrondi au centime : on accepte un écart d'un millième.
    assert apres.min() / avant.max() == pytest.approx(1 + hausse["taux"], abs=0.001)


def test_retrouve_la_promotion_de_trois_semaines(jeu):
    verite, _, _, completes = jeu
    promotion = verite["promotion"]
    pendant, hors = couts(completes, promotion["libelle"], promotion["debut"], promotion["fin"])
    assert not pendant.empty
    assert pendant.max() / hors.min() == pytest.approx(1 - promotion["taux"], abs=0.001)


def test_les_gratuites_baissent_le_cout_unitaire(jeu):
    verite, _, _, completes = jeu
    gratuites = verite["gratuites"]
    pendant, hors = couts(completes, gratuites["libelle"], gratuites["debut"], gratuites["fin"])
    assert not pendant.empty
    colis = completes.loc[completes["libelle"] == gratuites["libelle"], "unites_par_colis"].iloc[0]
    # Pour 24 canettes payées, 28 reçues : le coût d'une canette baisse d'autant.
    assert pendant.max() / hors.min() == pytest.approx(colis / (colis + gratuites["par_colis"]), abs=0.001)


def test_la_remise_de_fidelite_est_repartie_sur_tout_le_ticket(jeu):
    verite, documents, lignes, _ = jeu
    parts = achats.parts_de_remise_globale(documents, lignes).groupby(lignes["id_achat"]).sum()
    assert {id_achat: parts[id_achat] for id_achat in verite["remises_globales"]} == verite["remises_globales"]


def test_la_facture_tardive_porte_la_date_de_la_facture(jeu):
    verite, documents, _, _ = jeu
    tardive = verite["facture_tardive"]
    document = documents.set_index("id_achat").loc[tardive["id_achat"]]
    assert document["fournisseur"] == tardive["fournisseur"]
    assert document["date_achat"] == pd.Timestamp(tardive["facture"]) > pd.Timestamp(tardive["livraison"])


def test_le_stock_simule_n_est_jamais_negatif():
    produits = lister_produits()
    # Les ventes sont le premier tirage de la graine : on retrouve exactement celles du jeu.
    journees = generateur.simuler_magasin(random.Random(generateur.GRAINE), produits)
    _, plus_bas = generateur_achats.simuler_livraisons(random.Random(generateur.GRAINE + 2),
                                                       generateur_achats.produits_achetes(produits),
                                                       journees, generateur.DEBUT, generateur.FIN)
    assert min(plus_bas.values()) >= 0
