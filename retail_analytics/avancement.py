"""Page d'avancement du projet, construite à partir de ROADMAP.md.

La feuille de route reste la seule source : la page ne fait que la mettre en forme.
Le format attendu de ROADMAP.md :
- une phase : `## Phase 1 : comprendre les ventes`
- une version : `### v0.6.0 : les achats en photo (En cours)`, l'état entre parenthèses
- la question d'une version : la première ligne qui commence par `> ` sous son titre
- une étape : `- [x] Étape faite` ou `- [ ] Étape à faire`, sous le titre de sa version

Comme pour le rapport mensuel, le calcul ne lit aucun fichier : c'est la commande
`avancement` qui lit la feuille de route et les tests, puis écrit la page.
"""

import html
import re
from string import Template

import pandas as pd

from retail_analytics.affichage import date_fr, nombre
from retail_analytics.rapport import tableau

ETATS = ["Livré", "En cours", "Prévu"]
ADRESSE_FEUILLE_DE_ROUTE = "https://github.com/toklivan/retail-analytics/blob/main/ROADMAP.md"

# Une expression régulière décrit la forme d'une ligne ; les parenthèses capturent les morceaux utiles.
TITRE_PHASE = re.compile(r"## (Phase \d+ : .+)")
TITRE_VERSION = re.compile(r"### (v\d+\.\d+\.\d+) : (.+) \((" + "|".join(ETATS) + r")\)")
QUESTION = re.compile(r"> (.+)")
ETAPE = re.compile(r"- \[([ x])\] (.+)")

PAGE = Template("""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Avancement de Retail Analytics</title>
<style>
body { font-family: system-ui, sans-serif; max-width: 860px; margin: 0 auto; padding: 24px 16px;
       color: #1a1a1a; background: #fff; line-height: 1.5; }
h1 { margin-bottom: 0; }
h2 { border-bottom: 2px solid #1f4e79; padding-bottom: 4px; margin-top: 40px; }
.sous-titre, .question { color: #555; }
.question { font-style: italic; }
.chiffres { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
.chiffre { border: 1px solid #ddd; border-radius: 6px; padding: 12px; }
.chiffre span { display: block; }
.valeur { font-size: 1.5em; font-weight: bold; }
.nom { color: #555; font-size: 0.9em; }
progress { width: 100%; height: 14px; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 0.95em; }
th, td { padding: 4px 8px; border-bottom: 1px solid #ddd; text-align: left; }
th { background: #f0f4f8; }
.nombre { text-align: right; white-space: nowrap; }
</style>
</head>
<body>
<h1>Avancement de Retail Analytics</h1>
<p class="sous-titre">Page établie le $etabli_le à partir de la <a href="$adresse">feuille de route</a>.</p>
$contenu
</body>
</html>
""")


def lire_feuille_de_route(texte):
    """Deux tables tirées du texte de ROADMAP.md : les versions, et les étapes de chaque version."""
    versions, etapes = [], []
    phase, version = None, None
    for ligne in texte.splitlines():
        # fullmatch exige que toute la ligne ait la forme décrite, pas seulement son début.
        # L'opérateur := range le résultat dans `trouve` et le teste dans la même condition.
        if trouve := TITRE_PHASE.fullmatch(ligne):
            phase, version = trouve[1], None
        elif trouve := TITRE_VERSION.fullmatch(ligne):
            version = trouve[1]
            versions.append({"phase": phase, "version": version, "titre": trouve[2], "etat": trouve[3],
                             "question": None})
        elif ligne.startswith("## "):
            # Un autre titre de niveau 2 (« Pistes après la v1 ») clôt la phase et sa dernière version.
            phase, version = None, None
        elif version and (trouve := QUESTION.fullmatch(ligne)) and versions[-1]["question"] is None:
            versions[-1]["question"] = trouve[1]
        elif version and (trouve := ETAPE.fullmatch(ligne)):
            etapes.append({"version": version, "etape": trouve[2], "faite": trouve[1] == "x"})
    return (pd.DataFrame(versions, columns=["phase", "version", "titre", "etat", "question"]),
            pd.DataFrame(etapes, columns=["version", "etape", "faite"]))


def compter_tests(textes):
    """Nombre de fonctions de test dans le texte des fichiers de tests : les lignes `def test_...`."""
    return sum(len(re.findall(r"^def test_", texte, flags=re.MULTILINE)) for texte in textes)


def chiffre(valeur, nom):
    return f'<div class="chiffre"><span class="valeur">{html.escape(valeur)}</span><span class="nom">{html.escape(nom)}</span></div>'


def section_chiffres(versions, etapes, nombre_tests):
    livrees = (versions["etat"] == "Livré").sum()
    blocs = [chiffre(f"{livrees} sur {len(versions)}", "versions livrées")]
    for version in versions.loc[versions["etat"] == "En cours", "version"]:
        siennes = etapes[etapes["version"] == version]
        blocs.append(chiffre(f"{siennes['faite'].sum()} sur {len(siennes)}", f"étapes de la {version}"))
    blocs.append(chiffre(nombre(nombre_tests), "tests automatisés"))
    return f'<div class="chiffres">{"".join(blocs)}</div>'


def section_en_cours(version, etapes):
    """Une version en cours : sa question, une barre de progression et ses étapes."""
    siennes = etapes[etapes["version"] == version["version"]]
    contenu = f"<h2>En cours : {html.escape(version['version'])}, {html.escape(version['titre'])}</h2>"
    # Une question absente vaut NaN dans pandas, et NaN passe pour vrai dans un if : on teste avec pd.notna.
    if pd.notna(version["question"]):
        contenu += f'<p class="question">{html.escape(version["question"])}</p>'
    if siennes.empty:
        return contenu
    # La balise <progress> dessine une barre remplie à hauteur de value sur max.
    contenu += f'<progress value="{siennes["faite"].sum()}" max="{len(siennes)}"></progress>'
    lignes = [(rang, ligne.etape, "Fait" if ligne.faite else "À faire")
              for rang, ligne in enumerate(siennes.itertuples(), start=1)]
    return contenu + tableau(["N°", "Étape", "État"], lignes, nombres=(0,))


def section_versions(versions):
    """Toutes les versions, phase par phase."""
    contenu = "<h2>Toutes les versions</h2>"
    # sort=False garde les phases dans l'ordre de la feuille de route.
    for phase, siennes in versions.groupby("phase", sort=False):
        lignes = [(ligne.version, ligne.titre, "" if pd.isna(ligne.question) else ligne.question, ligne.etat) for ligne in siennes.itertuples()]
        contenu += f"<h3>{html.escape(phase)}</h3>" + tableau(["Version", "Contenu", "Question", "État"], lignes)
    return contenu


def construire_page(versions, etapes, nombre_tests, etabli_le):
    """Le texte HTML de la page d'avancement ; `etabli_le` est passé en paramètre pour que les tests le fixent."""
    if versions.empty:
        raise ValueError("Aucune version trouvée dans la feuille de route.")
    contenu = section_chiffres(versions, etapes, nombre_tests)
    for version in versions[versions["etat"] == "En cours"].to_dict("records"):
        contenu += section_en_cours(version, etapes)
    contenu += section_versions(versions)
    return PAGE.substitute(etabli_le=date_fr(etabli_le), adresse=ADRESSE_FEUILLE_DE_ROUTE, contenu=contenu)
