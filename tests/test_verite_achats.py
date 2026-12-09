"""Les achats du jeu fictif cachent des événements connus ; l'outil doit les retrouver."""

import random

import pandas as pd
import pytest

from retail_analytics import achats, controles_achats, generateur, generateur_achats, lecture, rattachement, rayons
from retail_analytics.catalogue import lister_produits


@pytest.fixture(scope="module")
def genere(tmp_path_factory):
    """Le jeu fictif, généré une seule fois pour tous les tests du fichier, et sa vérité terrain."""
    dossier = tmp_path_factory.mktemp("fictif")
    return dossier, generateur.generer(dossier, tmp_path_factory.mktemp("exemple"))


@pytest.fixture(scope="module")
def jeu(genere):
    dossier, verite = genere
    documents, lignes = achats.lire_achats(dossier / "achats")
    return verite["achats"], documents, lignes, achats.completer_lignes(documents, lignes)


@pytest.fixture(scope="module")
def lectures(genere):
    """Les lectures des photos du jeu, rattachées avec la mémoire tirée des achats validés."""
    dossier, verite = genere
    documents, lignes = achats.lire_achats(dossier / "achats")
    lus, lignes_lues, refusees = lecture.achats_depuis_lectures(lecture.lire_lectures(dossier / "achats"))
    memoire = rattachement.memoriser(pd.DataFrame(columns=rattachement.COLONNES_MEMOIRE), documents, lignes)
    correspondances = rayons.lire_correspondances(dossier / "correspondances.csv")
    rattachees = rattachement.rattacher_lignes(lus, lignes_lues, correspondances, memoire)
    return verite["achats"]["erreurs_de_lecture"], documents, lignes, lus, rattachees, refusees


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


# --- Les lectures des photos ---------------------------------------------------

def test_chaque_document_photographie_a_sa_lecture_et_aucune_n_est_refusee(lectures):
    _, documents, _, lus, _, refusees = lectures
    assert set(lus["id_achat"]) == set(documents.loc[documents["source"] == "photo", "id_achat"])
    assert refusees == {}


def test_autant_d_erreurs_de_chaque_type(lectures):
    erreurs = lectures[0]
    types = pd.Series([e["erreur"] for e in erreurs]).value_counts()
    assert types.to_dict() == {nom: generateur_achats.ERREURS_PAR_TYPE for nom in generateur_achats.ERREURS_DE_LECTURE}


def test_une_lecture_juste_rattachee_redonne_exactement_l_achat_valide(lectures):
    erreurs, documents, lignes, lus, rattachees, _ = lectures
    fausses = {e["id_achat"] for e in erreurs}
    justes = sorted(set(lus["id_achat"]) - fausses)
    # Tout sauf le statut : la lecture est en brouillon, l'achat de référence est validé.
    obtenus = lus[lus["id_achat"].isin(justes)].drop(columns="statut").reset_index(drop=True)
    attendus = documents[documents["id_achat"].isin(justes)].drop(columns="statut").reset_index(drop=True)
    pd.testing.assert_frame_equal(obtenus, attendus, check_dtype=False)
    obtenues = rattachees[rattachees["id_achat"].isin(justes)].drop(columns="rattachement").reset_index(drop=True)
    attendues = lignes[lignes["id_achat"].isin(justes)].reset_index(drop=True)
    pd.testing.assert_frame_equal(obtenues, attendues, check_dtype=False)


def test_chaque_erreur_de_lecture_est_reperee_par_le_bon_controle(lectures):
    erreurs, _, _, lus, rattachees, _ = lectures
    controles = controles_achats.controler_achats(lus, rattachees)
    totaux = set(controles["total des documents"]["id_achat"])
    calculs = set(zip(controles["calcul des lignes"]["id_achat"], controles["calcul des lignes"]["numero_ligne"]))
    for erreur in erreurs:
        if erreur["erreur"] == "chiffre mal lu":
            assert (erreur["id_achat"], erreur["numero_ligne"]) in calculs, erreur
        else:
            # Une ligne inventée fausse la somme ; un total illisible empêche de la vérifier.
            assert erreur["id_achat"] in totaux, erreur


def test_seules_les_lectures_fausses_sont_a_verifier(lectures):
    erreurs, _, _, lus, rattachees, _ = lectures
    a_verifier = controles_achats.achats_a_verifier(lus, rattachees)
    assert set(a_verifier["id_achat"]) == {e["id_achat"] for e in erreurs}
