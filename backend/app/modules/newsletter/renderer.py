"""Rendu d'un courriel : la coquille, le corps du modèle, et les variables.

Un modèle ne porte que son CORPS. La bannière et la signature vivent une seule
fois, dans `templates/coquille.html` : sans cela, changer le logo demanderait de
rouvrir chaque modèle, et un modèle oublié enverrait l'ancien.

Les variables s'écrivent `{{nom}}`. Deux règles :

1. Toute valeur substituée est ÉCHAPPÉE. Une valeur vient d'une saisie ou d'un
   inscrit : laisser passer du HTML, ce serait accepter qu'un titre de webinaire
   referme une balise et casse la mise en page de tous les destinataires.
2. Une variable sans valeur reste visible telle quelle, accolades comprises.
   Un trou béant dans l'aperçu se voit ; une chaîne vide ne se voit pas.
   Exception : les variables facultatives (la durée). Sans valeur, la ligne ou la
   phrase qui ne parle que d'elles est retirée.
"""

import html
import re
from functools import lru_cache
from pathlib import Path

from app.modules.newsletter.constants import VALEURS_COQUILLE, VARIABLES_FACULTATIVES

DOSSIER_TEMPLATES = Path(__file__).parent / "templates"

# `{{ nom }}` ou `{{nom}}` : les espaces intérieurs sont tolérés, parce qu'on
# les écrit sans y penser.
MOTIF_VARIABLE = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")

# Balises dont le contenu ne doit pas se retrouver dans la version texte.
MOTIF_BLOCS_MUETS = re.compile(r"<(script|style|head)[^>]*>.*?</\1>", re.S | re.I)
MOTIF_COMMENTAIRE = re.compile(r"<!--.*?-->", re.S)
MOTIF_BALISE = re.compile(r"<[^>]+>")
MOTIF_LIGNES_VIDES = re.compile(r"\n{3,}")

# Le pré-entête est suivi d'un rembourrage de caractères invisibles, qui empêche
# la boîte de réception d'afficher le début du message à sa suite. Invisible en
# HTML, il ressortirait tel quel dans la version texte.
MOTIF_REMBOURRAGE = re.compile(
    "[" + "".join(chr(c) for c in (0x034F, 0x200B, 0x200C, 0x200D, 0x00A0, 0xFEFF)) + "]+"
)


# Éléments retirables avec la mention qu'ils portent.
MOTIF_ELEMENT = re.compile(r"<(/?)(p|li|div|tr)\b[^>]*>", re.I)
# Au-delà, l'élément dit autre chose que la mention : on ne retire que la variable.
LONGUEUR_D_UNE_MENTION = 100


def _absentes(valeurs: dict[str, str]) -> list[str]:
    return [nom for nom in VARIABLES_FACULTATIVES if not str(valeurs.get(nom, "")).strip()]


def _motif_de(nom: str) -> str:
    return r"\{\{\s*" + re.escape(nom) + r"\s*\}\}"


def _elements(corps: str) -> list[tuple[int, int]]:
    """Début et fin de chaque paragraphe, élément de liste, bloc et ligne de tableau."""
    ouverts: list[tuple[str, int]] = []
    trouves: list[tuple[int, int]] = []
    for balise in MOTIF_ELEMENT.finditer(corps):
        nom = balise.group(2).lower()
        if not balise.group(1):
            ouverts.append((nom, balise.start()))
            continue
        for rang in range(len(ouverts) - 1, -1, -1):
            if ouverts[rang][0] == nom:
                trouves.append((ouverts[rang][1], balise.end()))
                del ouverts[rang:]
                break
    return trouves


def _texte_visible(fragment: str) -> str:
    sans_balises = MOTIF_BALISE.sub(" ", MOTIF_COMMENTAIRE.sub(" ", fragment))
    return " ".join(html.unescape(sans_balises).split())


def _passage_a_retirer(corps: str, debut: int, fin: int, nom: str) -> tuple[int, int] | None:
    """La ligne ou la phrase qui ne parle que de cette variable, si elle est isolée.

    On remonte de l'élément le plus proche vers l'extérieur, tant qu'il ne porte ni lien, ni
    autre variable, ni long texte. Le premier qui a des mots à lui (une phrase, ou le libellé
    d'une ligne) est le bon ; à défaut, le plus grand qui ne contient que la variable.
    """
    englobants = sorted(
        ((d, f) for d, f in _elements(corps) if d <= debut and fin <= f),
        key=lambda element: element[1] - element[0],
    )
    retenu = None
    for d, f in englobants:
        fragment = corps[d:f]
        visible = _texte_visible(fragment)
        if (
            re.search(r"<a\b", fragment, re.I)
            or set(variables_de(fragment)) - {nom}
            or len(visible) > LONGUEUR_D_UNE_MENTION
        ):
            break
        retenu = (d, f)
        if re.sub(_motif_de(nom), "", visible).strip(" .,:;()"):
            break
    return retenu


def retirer_les_mentions(corps: str, valeurs: dict[str, str]) -> str:
    """Retire du HTML ce qui ne parle que d'une variable facultative restée sans valeur."""
    for nom in _absentes(valeurs):
        while trouve := re.search(_motif_de(nom), corps):
            passage = _passage_a_retirer(corps, trouve.start(), trouve.end(), nom)
            debut, fin = passage or trouve.span()
            corps = corps[:debut] + corps[fin:]
    return corps


def sans_les_absentes(texte: str, valeurs: dict[str, str]) -> str:
    """Pour un objet ou un aperçu : la variable facultative sans valeur disparaît."""
    for nom in _absentes(valeurs):
        texte, retraits = re.subn(r"\s*\(?\s*" + _motif_de(nom) + r"\s*\)?", "", texte)
        if retraits:
            # Avec les tirets longs et demi-longs (U+2014, U+2013).
            texte = texte.strip().rstrip(" -:·," + chr(0x2014) + chr(0x2013))
    return texte


def composer_objet(objet: str, valeurs: dict[str, str]) -> str:
    """L'objet d'un message : un texte brut, jamais échappé."""
    return substituer(sans_les_absentes(objet, valeurs), valeurs, echapper=False)


@lru_cache(maxsize=1)
def coquille() -> str:
    """La coquille, lue une fois puis gardée en mémoire."""
    return (DOSSIER_TEMPLATES / "coquille.html").read_text(encoding="utf-8")


def corps_standard(fichier: str) -> str:
    """Le corps d'un modèle standard, lu dans `templates/corps/`."""
    chemin = (DOSSIER_TEMPLATES / "corps" / fichier).resolve()
    dossier = (DOSSIER_TEMPLATES / "corps").resolve()
    # Le nom vient de nos constantes, jamais d'une requête ; la vérification
    # coûte une ligne et interdit qu'un jour elle en vienne.
    if dossier not in chemin.parents:
        raise ValueError(f"Corps de modèle hors du dossier prévu : {fichier}")
    return chemin.read_text(encoding="utf-8")


def variables_de(*textes: str) -> list[str]:
    """Variables citées par ces textes, sans doublon, dans l'ordre d'apparition."""
    vues: list[str] = []
    for texte in textes:
        for nom in MOTIF_VARIABLE.findall(texte):
            if nom not in vues:
                vues.append(nom)
    return vues


def substituer(texte: str, valeurs: dict[str, str], *, echapper: bool = True) -> str:
    """Remplace les variables connues, laisse les autres en place.

    `echapper` protège ce qui entre dans du HTML. Un objet de message ou un texte affiché tel
    quel le coupe : « L'IA » ne doit pas y devenir « L&#x27;IA ».
    """

    def remplacer(trouve: re.Match[str]) -> str:
        nom = trouve.group(1)
        if nom not in valeurs:
            return trouve.group(0)
        valeur = str(valeurs[nom])
        return html.escape(valeur, quote=True) if echapper else valeur

    return MOTIF_VARIABLE.sub(remplacer, texte)


def rendre_html(corps: str, objet: str, preheader: str | None, valeurs: dict[str, str]) -> str:
    """Compose le message complet : coquille + corps, variables substituées.

    L'objet et le pré-entête entrent aussi dans la coquille — le pré-entête est
    ce que la boîte de réception affiche après l'objet, et il se rédige donc
    avec lui.
    """
    toutes: dict[str, str] = {**VALEURS_COQUILLE, **valeurs}
    corps_rendu = substituer(retirer_les_mentions(corps, toutes), toutes)
    complet = coquille().replace("{{contenu}}", corps_rendu)
    return substituer(
        complet,
        {
            **toutes,
            # Échappés une seule fois, par la substitution extérieure.
            "objet": composer_objet(objet, toutes),
            "preheader": composer_objet(preheader or objet, toutes),
        },
    )


def rendre_texte(html_rendu: str) -> str:
    """Version texte du message, pour les clients qui refusent le HTML.

    Ce n'est pas un convertisseur HTML complet et ça n'a pas à l'être : le but
    est qu'un message reste LISIBLE, pas qu'il reste beau. Les liens sont
    conservés en clair, puisque c'est tout ce que ce courriel demande de faire.
    """
    texte = MOTIF_BLOCS_MUETS.sub(" ", html_rendu)
    texte = MOTIF_COMMENTAIRE.sub(" ", texte)
    # Un lien devient « libellé (adresse) » : sans cela, le bouton principal
    # disparaîtrait purement et simplement de la version texte.
    texte = re.sub(
        r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
        lambda t: f"{MOTIF_BALISE.sub('', t.group(2)).strip()} ({t.group(1)})",
        texte,
        flags=re.S | re.I,
    )
    texte = re.sub(r"</(tr|div|p|table)>", "\n", texte, flags=re.I)
    texte = MOTIF_BALISE.sub("", texte)
    texte = html.unescape(texte)
    texte = MOTIF_REMBOURRAGE.sub(" ", texte)
    lignes = [ligne.strip() for ligne in texte.splitlines()]
    texte = "\n".join(ligne for ligne in lignes if ligne)
    return MOTIF_LIGNES_VIDES.sub("\n\n", texte).strip()
