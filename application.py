"""L'application de Retail Analytics : ce que l'outil sait déjà faire, à l'écran.

Lancement, depuis la racine du dépôt :  streamlit run application.py

Streamlit relit ce fichier de haut en bas à chaque clic : chaque `st.` affiche un
élément (titre, tableau, graphique, liste de choix) et rend la valeur choisie.
Aucun calcul n'est fait ici : l'application appelle les mêmes fonctions que la
ligne de commande et le rapport mensuel. Chaque version ajoute son écran.
"""

from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from mistralai.client.errors import MistralError

from retail_analytics import (achats, controles_achats, graphiques, importation, indicateurs, inventaire, lecture,
                              mistral, rapport, rattachement, rayons, validation)
from retail_analytics.affichage import NOMS_DES_JOURS, NOMS_DOCUMENTS, date_fr, euros, evolution_fr, mois_fr, mois_long, nombre, pourcentage
from retail_analytics.chargement import dernier_inventaire, mois_a_detailler, preparer
from retail_analytics.graphiques import nom_de_rayon

# Dossiers suivis par Git : un vrai document ne doit jamais y être importé.
DOSSIERS_VERSIONNES = [Path("data/exemple"), Path("tests/fixtures")]


# st.cache_data garde le résultat en mémoire : les exports ne sont relus que si le dossier change,
# pas à chaque clic.
@st.cache_data(show_spinner="Lecture des exports de caisse…")
def charger(dossier):
    dossier = Path(dossier)
    return preparer(dossier / "sumup", dossier / "correspondances.csv")


@st.cache_data(show_spinner="Lecture des réponses du service de lecture…")
def charger_lectures(dossier):
    """Les lectures des photos en brouillon, rattachées aux produits, et les lectures refusées.

    La mémoire des rattachements est tirée des achats validés du dossier.
    """
    dossier = Path(dossier)
    lus, lignes_lues, refusees = lecture.achats_depuis_lectures(lecture.lire_lectures(dossier / "achats"))
    documents, lignes = achats.lire_achats(dossier / "achats")
    memoire = rattachement.memoriser(pd.DataFrame(columns=rattachement.COLONNES_MEMOIRE), documents, lignes)
    correspondances = rayons.lire_correspondances(dossier / "correspondances.csv")
    return lus, rattachement.rattacher_lignes(lus, lignes_lues, correspondances, memoire), refusees


def tableau(lignes, colonnes):
    """Un tableau de textes déjà mis en forme à la française, sans la colonne des numéros de ligne."""
    st.dataframe(pd.DataFrame(lignes, columns=colonnes), hide_index=True, width="stretch")


def ecran_mois(propres, resultats, mois, complets, dossier):
    st.header(f"Le mois : {mois_long(mois)}")
    ca = indicateurs.chiffre_affaires(propres["tickets"])
    comparable = indicateurs.comparable_au_mois_precedent(ca, complets, mois)
    if not complets.get(mois, False):
        st.warning("Ce mois est incomplet : les exports ne couvrent pas tous ses jours.")
    if not comparable:
        st.info(f"Pas de comparaison avec {mois_fr(mois - 1)} : l'un des deux mois est incomplet ou sans vente.")

    actuels = rapport.chiffres_du_mois(ca.loc[mois])
    precedents = rapport.chiffres_du_mois(ca.loc[mois - 1]) if comparable else {}
    # st.columns découpe la largeur en colonnes : une case par chiffre.
    for case, (nom, valeur) in zip(st.columns(len(actuels)), actuels.items()):
        mise_en_forme = nombre if nom == "Tickets payants" else euros
        precedent = precedents.get(nom)
        variation = None
        if valeur is not None and precedent is not None:
            variation = evolution_fr(rapport.evolution(valeur, precedent))
        # st.metric affiche un chiffre et, en dessous, sa variation en vert ou en rouge.
        case.metric(nom, "-" if valeur is None else mise_en_forme(valeur), variation)

    comparaison = indicateurs.comparer_au_mois_precedent(indicateurs.ventes_par_rayon(propres["ventes"]), mois)
    par_produit = indicateurs.ventes_par_produit(propres["ventes"], mois)
    st.subheader("À retenir")
    st.markdown("\n".join(f"- {point}" for point in
                          rapport.points_a_retenir(comparaison, par_produit, mois, comparable)))
    st.pyplot(graphiques.evolution_ca(ca, complets, mois))
    st.caption("Le mois choisi est en foncé. Un mois hachuré est incomplet.")


def ecran_rayons_produits(propres, resultats, mois, complets, dossier):
    st.header(f"Rayons et produits : {mois_long(mois)}")
    comparaison = indicateurs.comparer_au_mois_precedent(indicateurs.ventes_par_rayon(propres["ventes"]), mois)
    st.pyplot(graphiques.rayons(comparaison, mois))
    tableau([[nom_de_rayon(ligne.Index), euros(ligne.actuel), euros(ligne.precedent), evolution_fr(ligne.evolution)]
             for ligne in comparaison.itertuples()],
            ["Rayon", f"CA HT {mois_fr(mois)}", f"CA HT {mois_fr(mois - 1)}", "Évolution"])

    st.subheader("Classement ABC des produits")
    st.caption("Classe A : les produits qui font ensemble 80 % du CA HT. Classe B : les 15 % suivants. "
               "Classe C : les 5 % restants.")
    par_produit = indicateurs.classement_abc(indicateurs.ventes_par_produit(propres["ventes"], mois))
    noms = sorted(par_produit["rayon"].dropna().unique())
    rayon = st.selectbox("Rayon", ["Tous les rayons", *noms])
    if rayon != "Tous les rayons":
        par_produit = par_produit[par_produit["rayon"] == rayon]
    tableau([[ligne.Index, nom_de_rayon(ligne.rayon), euros(ligne.ca_ht), nombre(ligne.quantite),
              pourcentage(ligne.part), ligne.classe] for ligne in par_produit.itertuples()],
            ["Produit", "Rayon", "CA HT", "Vendus", "Part du CA", "Classe"])


def ecran_rythme(propres, resultats, mois, complets, dossier):
    st.header(f"Rythme du magasin : {mois_long(mois)}")
    tickets, paiements, journees = propres["tickets"], propres["paiements"], propres["journees"]
    par_jour = indicateurs.rythme_par_jour(tickets, paiements, journees, mois)
    par_heure = indicateurs.rythme_par_heure(tickets, paiements, journees, mois)
    st.markdown("\n".join(f"- {phrase}" for phrase in rapport.phrases_rythme(par_jour, par_heure)))
    st.pyplot(graphiques.carte_de_chaleur(indicateurs.ca_jour_heure(tickets, paiements, journees, mois)))
    st.caption("Chaque case donne ce que rapporte en moyenne cette heure-là, ce jour-là. "
               "Une ligne blanche est un jour où le magasin n'a pas ouvert.")
    tableau([[NOMS_DES_JOURS[jour].capitalize(), nombre(ligne.jours_ouverts), rapport.euros_ou_tiret(ligne.ca_ht_par_jour),
              rapport.euros_ou_tiret(ligne.panier_moyen_magasin)]
             for jour, ligne in zip(par_jour.index, par_jour.itertuples())],
            ["Jour", "Jours ouverts", "CA HT moyen", "Panier moyen magasin TTC"])


def ecran_inventaire(propres, resultats, mois, complets, dossier):
    st.header("Inventaire")
    chemin = dernier_inventaire(dossier)
    if chemin is None:
        st.info("Aucun inventaire dans ce dossier. Un comptage se saisit avec la commande "
                "`python -m retail_analytics compter`.")
        return
    correspondances = rayons.lire_correspondances(dossier / "correspondances.csv")
    lignes = inventaire.lire_inventaire(chemin)
    date_inventaire = lignes["date_inventaire"].iloc[0]
    stock = inventaire.stock_compte(lignes)
    rattache = inventaire.stock_rattache(stock, correspondances)
    ventes = inventaire.ventes_jusqu_a(propres["ventes"], date_inventaire)
    st.caption(f"Dernier comptage : {date_fr(date_inventaire)}. Cet écran ne dépend pas du mois choisi.")

    gauche, droite = st.columns(2)
    gauche.metric("Unités comptées", nombre(rattache["quantite_comptee"].sum()))
    droite.metric("Produits comptés", nombre(len(rattache)))
    # dropna=False garde la ligne des codes inconnus, dont le rayon est vide.
    par_rayon = rattache.groupby("rayon", dropna=False)["quantite_comptee"].agg(["count", "sum"])
    tableau([[nom_de_rayon(rayon), nombre(ligne["count"]), nombre(ligne["sum"])] for rayon, ligne in par_rayon.iterrows()],
            ["Rayon", "Produits", "Unités"])

    # st.expander replie une liste sous son titre : on l'ouvre d'un clic.
    a_traiter = [
        ("Codes-barres inconnus du référentiel", inventaire.codes_inconnus(rattache)),
        ("Comptés mais jamais vendus", inventaire.comptes_jamais_vendus(rattache, ventes, correspondances)),
        ("Vendus mais jamais comptés", inventaire.vendus_jamais_comptes(ventes, correspondances, stock)),
        ("Lignes de comptage écartées", inventaire.lignes_rejetees(lignes)),
    ]
    for titre, liste in a_traiter:
        with st.expander(f"{titre} ({nombre(len(liste))})"):
            st.dataframe(liste, hide_index=True, width="stretch")


def ecran_fiabilite(propres, resultats, mois, complets, dossier):
    st.header("Fiabilité des données")
    ventes_du_mois = propres["ventes"][indicateurs.mois_commercial(propres["ventes"]["journee_commerciale"]) == mois]
    st.metric(f"Part du CA HT non rattachée à un rayon, {mois_fr(mois)}",
              pourcentage(rayons.part_ca_non_rattachee(ventes_du_mois)))
    inconnus = rayons.libelles_inconnus(ventes_du_mois)
    if not inconnus.empty:
        st.write("Libellés absents de la table de correspondance, à y ajouter :")
        tableau([[libelle, nombre(ligne["nombre_lignes"]), euros(ligne["ca_ht"])] for libelle, ligne in inconnus.iterrows()],
                ["Libellé", "Lignes de vente", "CA HT"])
    st.subheader("Contrôles entre les rapports de la caisse")
    tableau([[nom, "OK" if ecarts.empty else f"{nombre(len(ecarts))} écart(s)"] for nom, ecarts in resultats.items()],
            ["Contrôle", "Résultat"])


def ecran_achats(propres, resultats, mois, complets, dossier):
    st.header(f"Achats : {mois_long(mois)}")
    documents, lignes = achats.lire_achats(dossier / "achats")
    if documents.empty:
        st.info(f"Aucun achat dans {dossier / 'achats'}.")
        return
    completes = achats.completer_lignes(documents, lignes)
    # Un brouillon n'est pas encore vérifié : il ne compte pas dans les achats du mois.
    brouillons = documents[documents["statut"] == "brouillon"]
    if not brouillons.empty:
        st.info(f"{nombre(len(brouillons))} achat(s) en brouillon, pas encore validés : ils ne sont pas comptés ici.")
    valides = documents[documents["statut"] == "valide"]
    # .dt.to_period("M") ramène chaque date à son mois, pour la comparer au mois choisi.
    du_mois = valides[valides["date_achat"].dt.to_period("M") == mois]
    lignes_du_mois = completes[completes["id_achat"].isin(du_mois["id_achat"])]

    documents_case, montant_case, lignes_case = st.columns(3)
    documents_case.metric("Documents", nombre(len(du_mois)))
    montant_case.metric("Achats HT", euros(int(lignes_du_mois["montant_ht"].sum())))
    lignes_case.metric("Lignes", nombre(len(lignes_du_mois)))

    montants = lignes_du_mois.merge(du_mois[["id_achat", "fournisseur"]], on="id_achat")
    par_fournisseur = montants.groupby("fournisseur").agg(documents=("id_achat", "nunique"), montant_ht=("montant_ht", "sum"))
    tableau([[nom, nombre(ligne.documents), euros(int(ligne.montant_ht))] for nom, ligne in par_fournisseur.iterrows()],
            ["Fournisseur", "Documents", "Achats HT"])

    st.subheader("Le détail d'un document")
    if du_mois.empty:
        st.info("Aucun achat ce mois-ci.")
    else:
        # format_func choisit le texte affiché dans la liste ; la valeur rendue reste l'identifiant.
        noms = {d.id_achat: f"{date_fr(d.date_achat)} · {d.fournisseur} · {NOMS_DOCUMENTS[d.type_document]} {d.numero_document}"
                for d in du_mois.itertuples()}
        choisi = st.selectbox("Document", list(noms), format_func=noms.get)
        document = du_mois.set_index("id_achat").loc[choisi]
        st.caption(f"Total imprimé : {euros(int(document['total_declare']))} {document['prix_saisis_en']}. "
                   "Le coût unitaire HT tient compte du colisage, des remises et des unités gratuites.")
        detail = completes[completes["id_achat"] == choisi]
        # Une case vide (montant illisible, ligne incomplète) s'affiche « - » : rien n'est inventé.
        detail = detail.assign(cout_arrondi=detail["cout_unitaire_ht"].round(),
                               unites_gratuites=detail["unites_gratuites"].fillna(0), remise=detail["remise"].fillna(0))
        tableau([[l.libelle_document, l.libelle, nombre(l.quantite_colis), nombre(l.unites_par_colis),
                  nombre(l.unites_gratuites), rapport.euros_ou_tiret(l.prix_colis), euros(l.remise),
                  rapport.euros_ou_tiret(l.montant_ht), rapport.euros_ou_tiret(l.cout_arrondi)]
                 for l in detail.itertuples()],
                ["Libellé imprimé", "Produit", "Colis", "Unités par colis", "Gratuites", "Prix du colis",
                 "Remise", "Montant HT", "Coût unitaire HT"])

        afficher_lecture(dossier, choisi)

    st.subheader("Contrôles des achats")
    tableau([[nom, "OK" if ecarts.empty else f"{nombre(len(ecarts))} à vérifier"]
             for nom, ecarts in controles_achats.controler_achats(documents, lignes).items()],
            ["Contrôle", "Résultat"])
    afficher_lectures_du_mois(dossier, mois)


def afficher_lecture(dossier, id_achat, ouvert=False):
    """Ce que le service a lu sur la photo du document, ligne par ligne, avec ce que les contrôles en disent."""
    lus, lignes_lues, _ = charger_lectures(str(dossier))
    if id_achat not in set(lus["id_achat"]):
        return
    document, lignes = lus[lus["id_achat"] == id_achat], lignes_lues[lignes_lues["id_achat"] == id_achat]
    controles = controles_achats.controler_achats(document, lignes)
    # Pour chaque ligne, les contrôles qui la signalent ; le total, lui, concerne tout le document.
    par_ligne = {}
    for nom, ecarts in controles.items():
        if "numero_ligne" in ecarts.columns:
            for numero in ecarts["numero_ligne"]:
                par_ligne.setdefault(numero, []).append(nom)
    with st.expander("Ce que la lecture de la photo a proposé", expanded=ouvert):
        total = controles["total des documents"]
        if total.empty:
            st.success("La somme des lignes lues tombe sur le total lu.")
        elif total["total_declare"].isna().all():
            st.warning("Total illisible : rien ne permet de vérifier la somme des lignes.")
        else:
            st.warning(f"La somme des lignes lues fait {euros(int(total['total_calcule'].iloc[0]))}, "
                       f"le total lu {euros(int(total['total_declare'].iloc[0]))}.")
        tableau([[nombre(l.numero_ligne), l.libelle_document, "à rattacher" if pd.isna(l.libelle) else l.libelle,
                  rapport.euros_ou_tiret(l.prix_colis), "-" if pd.isna(l.quantite_colis) else nombre(l.quantite_colis),
                  rapport.euros_ou_tiret(l.montant_ligne), ", ".join(par_ligne.get(l.numero_ligne, [])) or "OK"]
                 for l in lignes.itertuples()],
                ["Ligne", "Libellé lu", "Produit", "Prix lu", "Quantité lue", "Montant lu", "Contrôles"])


def afficher_lectures_du_mois(dossier, mois):
    """Les lectures des photos du mois : combien, et lesquelles demandent une vérification."""
    st.subheader("Lectures des photos")
    lus, lignes_lues, refusees = charger_lectures(str(dossier))
    if lus.empty and not refusees:
        st.info(f"Aucune lecture enregistrée dans {dossier / 'achats' / lecture.DOSSIER_LECTURES}.")
        return
    st.caption("Ce que le service de lecture a rendu pour chaque photo, avant validation. "
               "Rien n'entre dans les achats sans être vérifié.")
    for id_achat, raison in refusees.items():
        st.error(f"{id_achat} : {raison}")
    # Une lecture sans date lisible est montrée chaque mois : elle ne doit pas passer inaperçue.
    du_mois = lus[(lus["date_achat"].dt.to_period("M") == mois) | lus["date_achat"].isna()]
    lignes_du_mois = lignes_lues[lignes_lues["id_achat"].isin(du_mois["id_achat"])]
    a_verifier = controles_achats.achats_a_verifier(du_mois, lignes_du_mois).set_index("id_achat")["controles"]
    a_rattacher = rattachement.lignes_a_rattacher(lignes_du_mois)["id_achat"].value_counts()

    lues_case, verifier_case = st.columns(2)
    lues_case.metric("Photos lues", nombre(len(du_mois)))
    verifier_case.metric("À vérifier", nombre(len(a_verifier)))
    tableau([["-" if pd.isna(d.date_achat) else date_fr(d.date_achat), d.fournisseur, d.numero_document,
              nombre(int(a_rattacher.get(d.id_achat, 0))), a_verifier.get(d.id_achat, "OK")]
             for d in du_mois.itertuples()],
            ["Date lue", "Fournisseur lu", "Numéro lu", "Lignes à rattacher", "Contrôles"])


def lire_par_mistral(contenu, type_mime):
    return mistral.lire_document(mistral.client_mistral(), contenu, type_mime)


def dossier_publie(dossier):
    """Vrai si le dossier est suivi par Git : rien ne doit y être importé ni modifié depuis l'application."""
    return any(dossier.resolve() == publie.resolve() for publie in DOSSIERS_VERSIONNES)


def ecran_envoyer(propres, resultats, mois, complets, dossier):
    st.header("Envoyer un achat")
    if dossier_publie(dossier):
        st.warning(f"{dossier} est publié avec le code : on n'y importe aucun document. "
                   "Choisir un autre dossier dans la barre latérale.")
        return
    st.caption(f"Le document est lu par le service de lecture, puis ajouté en brouillon aux achats de "
               f"{dossier / 'achats'}. Rien n'entre dans le stock sans validation.")
    # type= limite le choix aux formats lus ; sur iPhone et iPad, Safari envoie alors les photos en JPEG.
    fichier = st.file_uploader("Photo ou PDF de la facture ou du ticket", type=["jpg", "jpeg", "png", "pdf"])
    if fichier is None:
        st.caption("Sur iPhone ou iPad, « Prendre une photo » ouvre directement l'appareil photo.")
        return
    if not st.button("Lire le document", type="primary"):
        return
    try:
        with st.spinner("Lecture du document…"):
            id_achat = importation.importer_document(dossier / "achats", fichier.name, fichier.getvalue(),
                                                     lire_par_mistral)
    except importation.DejaImporte as erreur:
        st.warning(str(erreur))
        return
    except ValueError as erreur:
        st.error(str(erreur))
        return
    except MistralError as erreur:
        # Une erreur du service (clé refusée, réseau, document trop lourd) : on la montre telle quelle.
        st.error(f"Le service de lecture a répondu par une erreur : {erreur}")
        return
    # Les lectures gardées en mémoire par l'application sont périmées : on les oublie.
    charger_lectures.clear()
    st.success(f"Achat {id_achat} ajouté en brouillon.")
    afficher_lecture(dossier, id_achat, ouvert=True)


def afficher_justificatif(dossier_achats, document):
    """La photo du document, ou de quoi ouvrir son PDF ; une mention s'il n'y a pas de justificatif."""
    photo = document["photo"]
    chemin = dossier_achats / photo if pd.notna(photo) else None
    if chemin is None or not chemin.exists():
        st.caption("Pas de justificatif pour cet achat.")
    elif chemin.suffix.lower() == ".pdf":
        st.download_button("Ouvrir le PDF", chemin.read_bytes(), file_name=chemin.name, mime="application/pdf")
    else:
        try:
            st.image(str(chemin))
        except OSError:
            # Un fichier abîmé ou d'un format inattendu ne doit pas empêcher de corriger le document.
            st.caption(f"La photo {photo} ne s'affiche pas : fichier abîmé ou format inattendu.")


def saisir_a_la_main(documents, lignes, dossier_achats):
    """Le formulaire qui crée un brouillon vide, à compléter ligne par ligne."""
    with st.expander("Saisir un achat à la main"):
        st.caption("En dernier recours, quand la photo ne passe pas ou qu'il n'y a pas de document.")
        # st.form regroupe les champs : rien ne se passe avant le clic sur le bouton du formulaire.
        with st.form("saisie_manuelle"):
            fournisseur = st.selectbox("Fournisseur", validation.fournisseurs_connus(documents), index=None,
                                       accept_new_options=True, placeholder="Choisir ou taper un nom")
            jour = st.date_input("Date du document", value=date.today(), format="DD/MM/YYYY")
            type_document = st.selectbox("Document", ["ticket", "facture_papier", "sans_justificatif"],
                                         format_func=NOMS_DOCUMENTS.get)
            prix_en = st.radio("Les prix sont", ["HT", "TTC"], horizontal=True)
            numero = st.text_input("Numéro du document (facultatif)")
            if st.form_submit_button("Créer le brouillon"):
                if not fournisseur:
                    st.error("Choisir ou taper le nom du fournisseur.")
                    return
                tous, toutes, id_achat = validation.nouveau_brouillon(documents, lignes, jour, fournisseur,
                                                                      type_document, prix_en, numero or None)
                achats.ecrire_achats(dossier_achats, tous, toutes)
                # Le nouveau brouillon sera le brouillon choisi au prochain affichage.
                st.session_state["brouillon"] = id_achat
                st.session_state["message"] = f"Brouillon {id_achat} créé : ajouter ses lignes."
                st.rerun()


def tableau_des_lignes(rattachees, document, documents, lignes, correspondances, id_achat):
    """Le tableau des lignes à corriger, montants en euros, avec le dernier prix payé pour comparer."""
    table = validation.lignes_a_editer(rattachees.drop(columns="rattachement"))
    prix = validation.derniers_prix(documents, lignes)
    fournisseur = document["fournisseur"]
    # Pour chaque produit, le dernier prix payé chez ce fournisseur, s'il existe.
    table["dernier_prix"] = [prix["prix_colis"].get((fournisseur, produit), pd.NA) for produit in table["libelle"]]
    table["dernier_prix"] = table["dernier_prix"].astype("Float64") / 100
    unite = document["prix_saisis_en"]
    colonnes = {
        "libelle_document": st.column_config.TextColumn("Libellé imprimé"),
        "libelle": st.column_config.SelectboxColumn("Produit", options=sorted(correspondances["libelle"])),
        "quantite_colis": st.column_config.NumberColumn("Colis", min_value=0, step=1),
        "unites_par_colis": st.column_config.NumberColumn("Unités par colis", min_value=1, step=1),
        "unites_gratuites": st.column_config.NumberColumn("Gratuites", min_value=0, step=1),
        "prix_colis": st.column_config.NumberColumn(f"Prix du colis {unite}", format="%.2f €", step=0.01),
        "remise": st.column_config.NumberColumn("Remise", format="%.2f €", min_value=0, step=0.01),
        "montant_ligne": st.column_config.NumberColumn(f"Montant {unite}", format="%.2f €", step=0.01),
        "taux_tva": st.column_config.NumberColumn("TVA %", step=0.1),
        "dernier_prix": st.column_config.NumberColumn("Dernier prix payé", format="%.2f €"),
        "reference_fournisseur": st.column_config.TextColumn("Référence"),
        "code_barres": st.column_config.TextColumn("Code-barres"),
    }
    # num_rows="dynamic" permet d'ajouter et de supprimer des lignes ; la clé propre au brouillon
    # repart du document enregistré quand on change de brouillon.
    corrige = st.data_editor(table, key=f"lignes-{id_achat}", num_rows="dynamic", hide_index=True,
                             column_config=colonnes, column_order=list(colonnes), disabled=["dernier_prix"])
    return validation.lignes_editees(corrige.drop(columns="dernier_prix"), id_achat)


def document_corrige(document, documents, id_achat):
    """Les champs du document, modifiables ; rend le document corrigé, sur une ligne."""
    connus = validation.fournisseurs_connus(documents)
    actuel = document["fournisseur"]
    options = connus if pd.isna(actuel) or actuel in connus else [actuel, *connus]
    fournisseur = st.selectbox("Fournisseur", options, index=None if pd.isna(actuel) else options.index(actuel),
                               accept_new_options=True, placeholder="Choisir ou taper un nom", key=f"fournisseur-{id_achat}")
    gauche, droite = st.columns(2)
    jour = gauche.date_input("Date", value=None if pd.isna(document["date_achat"]) else document["date_achat"].date(),
                             format="DD/MM/YYYY", key=f"date-{id_achat}")
    numero = droite.text_input("Numéro", value="" if pd.isna(document["numero_document"]) else document["numero_document"],
                               key=f"numero-{id_achat}")
    prix_en = st.radio("Les prix sont", ["HT", "TTC"], index=["HT", "TTC"].index(document["prix_saisis_en"]),
                       horizontal=True, key=f"prix-{id_achat}")
    gauche, droite = st.columns(2)
    total = gauche.number_input("Total du document (€)", value=None if pd.isna(document["total_declare"])
                                else document["total_declare"] / 100, step=0.01, format="%.2f", key=f"total-{id_achat}")
    remise = droite.number_input("Remise sur le document (€)", min_value=0.0, value=0.0 if pd.isna(document["remise_globale"])
                                 else document["remise_globale"] / 100, step=0.01, format="%.2f", key=f"remise-{id_achat}")
    return documents[documents["id_achat"] == id_achat].assign(
        fournisseur=fournisseur, date_achat=pd.Timestamp(jour) if jour else pd.NaT, numero_document=numero or None,
        total_declare=None if total is None else round(total * 100), remise_globale=round(remise * 100),
        prix_saisis_en=prix_en)


def ecran_valider(propres, resultats, mois, complets, dossier):
    st.header("Valider les achats")
    if "message" in st.session_state:
        st.success(st.session_state.pop("message"))
    dossier_achats = dossier / "achats"
    publie = dossier_publie(dossier)
    if publie:
        st.warning(f"{dossier} est publié avec le code : on peut regarder, mais rien n'y est enregistré.")
    documents, lignes = achats.lire_achats(dossier_achats)
    correspondances = rayons.lire_correspondances(dossier / "correspondances.csv")
    if not publie:
        saisir_a_la_main(documents, lignes, dossier_achats)
    a_valider = validation.brouillons(documents)
    if a_valider.empty:
        st.info("Aucun achat en brouillon. Une photo s'envoie depuis « Envoyer un achat ».")
        return

    noms = {d.id_achat: f"{'sans date' if pd.isna(d.date_achat) else date_fr(d.date_achat)} · "
                        f"{'fournisseur inconnu' if pd.isna(d.fournisseur) else d.fournisseur} · "
                        f"{NOMS_DOCUMENTS[d.type_document]}" for d in a_valider.itertuples()}
    if st.session_state.get("brouillon") not in noms:
        st.session_state.pop("brouillon", None)
    id_achat = st.selectbox(f"Brouillons à valider ({nombre(len(noms))})", list(noms), format_func=noms.get,
                            key="brouillon")
    document = a_valider.set_index("id_achat").loc[id_achat]
    memoire = validation.memoire_a_jour(rattachement.lire_memoire(dossier_achats, correspondances),
                                        documents, lignes, correspondances)
    du_document = documents[documents["id_achat"] == id_achat]
    rattachees = rattachement.rattacher_lignes(du_document, lignes[lignes["id_achat"] == id_achat],
                                               correspondances, memoire)

    # Sur un écran étroit (iPhone), les deux colonnes s'empilent : la photo, puis le document.
    photo, fiche = st.columns([2, 3])
    with photo:
        afficher_justificatif(dossier_achats, document)
    with fiche:
        corrige = document_corrige(document, documents, id_achat)
    st.subheader("Lignes")
    st.caption("Corriger ce qui a été mal lu. Une ligne s'ajoute en bas du tableau ; le produit se choisit "
               "dans le référentiel.")
    lignes_corrigees = tableau_des_lignes(rattachees, corrige.iloc[0], documents, lignes, correspondances, id_achat)
    tous, toutes = validation.remplacer(documents, lignes, corrige, lignes_corrigees)

    raisons = validation.bloquants(tous, toutes, id_achat)
    for raison in raisons:
        st.error(f"À corriger : {raison}.")
    for message in validation.avertissements(tous, toutes, id_achat):
        st.warning(message)
    if not raisons:
        st.success("Le document tombe juste : il peut être validé.")

    enregistrer, valider, supprimer = st.columns(3)
    if enregistrer.button("Enregistrer le brouillon", disabled=publie):
        achats.ecrire_achats(dossier_achats, tous, toutes)
        st.session_state["message"] = f"Brouillon {id_achat} enregistré."
        st.rerun()
    if valider.button("Valider", type="primary", disabled=publie or bool(raisons)):
        tous, toutes = validation.valider(tous, toutes, id_achat)
        achats.ecrire_achats(dossier_achats, tous, toutes)
        rattachement.ecrire_memoire(dossier_achats, validation.memoire_a_jour(memoire, tous, toutes, correspondances),
                                    correspondances)
        charger_lectures.clear()
        st.session_state["message"] = f"Achat {id_achat} validé."
        st.rerun()
    if supprimer.button("Supprimer le brouillon", disabled=publie):
        restants, restantes = validation.supprimer(documents, lignes, id_achat)
        achats.ecrire_achats(dossier_achats, restants, restantes)
        # La photo et la lecture partent avec le brouillon : un prochain achat pourra reprendre son numéro.
        fichiers = [dossier_achats / lecture.DOSSIER_LECTURES / f"{id_achat}.json"]
        if pd.notna(document["photo"]):
            fichiers.append(dossier_achats / document["photo"])
        for fichier in fichiers:
            # missing_ok : pas d'erreur si le fichier n'existe pas (saisie à la main, sans photo).
            fichier.unlink(missing_ok=True)
        charger_lectures.clear()
        st.session_state["message"] = f"Brouillon {id_achat} supprimé, avec sa photo et sa lecture."
        st.rerun()


# Chaque écran reçoit les mêmes données, même s'il n'en utilise qu'une partie.
ECRANS = {
    "Le mois": ecran_mois,
    "Rayons et produits": ecran_rayons_produits,
    "Rythme du magasin": ecran_rythme,
    "Inventaire": ecran_inventaire,
    "Fiabilité des données": ecran_fiabilite,
    "Achats": ecran_achats,
    "Envoyer un achat": ecran_envoyer,
    "Valider les achats": ecran_valider,
}

st.set_page_config(page_title="Retail Analytics", layout="wide")
st.sidebar.title("Retail Analytics")
dossier = Path(st.sidebar.text_input("Dossier des données", "data/fictif"))
if not (dossier / "sumup").is_dir():
    st.info(f"Aucun export de caisse dans {dossier / 'sumup'}. "
            "Le jeu fictif se génère avec la commande `python -m retail_analytics generer`.")
    # st.stop arrête l'affichage ici, sans erreur.
    st.stop()

propres, resultats = charger(str(dossier))
complets = indicateurs.mois_complets(propres["periodes"])
ca = indicateurs.chiffre_affaires(propres["tickets"])
# Du plus récent au plus ancien ; les tickets sans journée connue n'ont pas de mois.
liste_mois = sorted((m for m in ca.index if pd.notna(m)), reverse=True)
defaut = mois_a_detailler(None, complets, propres["tickets"])
mois = st.sidebar.selectbox("Mois", liste_mois, index=liste_mois.index(defaut), format_func=mois_long)
ecran = st.sidebar.radio("Écran", list(ECRANS))
st.sidebar.caption("Chaque version de l'outil ajoute son écran. La suite est décrite dans ROADMAP.md.")

if any(not ecarts.empty for ecarts in resultats.values()):
    st.sidebar.warning("Des contrôles signalent un écart : voir « Fiabilité des données ».")
ECRANS[ecran](propres, resultats, mois, complets, dossier)
