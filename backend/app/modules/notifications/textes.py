"""Texte d'une notification : produit à l'affichage depuis le modèle du type, jamais stocké (D15).

C'est la seule fonction qui remplit les phrases. Une valeur absente est une erreur de l'émetteur :
on ne produit jamais un texte à trous. Les valeurs ne sont pas réinterprétées : des accolades
dans un titre restent des accolades.
"""

from collections.abc import Mapping
from string import Formatter


class ValeursManquantesError(ValueError):
    """Des variables du modèle n'ont pas de valeur."""

    def __init__(self, manquantes: list[str]) -> None:
        self.manquantes = manquantes
        super().__init__("Valeurs manquantes pour la notification : " + ", ".join(manquantes))


def variables(modele: str) -> list[str]:
    """Les variables citées par un modèle, dans l'ordre, sans doublon."""
    noms = [nom for _, nom, _, _ in Formatter().parse(modele) if nom]
    return list(dict.fromkeys(noms))


def _absentes(modele: str, valeurs: Mapping[str, object]) -> list[str]:
    return [
        nom
        for nom in variables(modele)
        if valeurs.get(nom) is None or not str(valeurs[nom]).strip()
    ]


def texte(modele: str, valeurs: Mapping[str, object]) -> str:
    """La phrase remplie.

    Raises:
        ValeursManquantesError: une variable du modèle n'a pas de valeur.
    """
    manquantes = _absentes(modele, valeurs)
    if manquantes:
        raise ValeursManquantesError(manquantes)
    return modele.format_map({nom: valeurs[nom] for nom in variables(modele)})


def corps(modele: str, valeurs: Mapping[str, object]) -> str:
    """La phrase, suivie des détails que l'émetteur ajoute (`details`, D37).

    Raises:
        ValeursManquantesError: une variable du modèle n'a pas de valeur.
    """
    phrase = texte(modele, valeurs)
    details = str(valeurs.get("details") or "").strip()
    if not details:
        return phrase
    ponctuation = "" if phrase.endswith((".", "!", "?")) else "."
    return f"{phrase}{ponctuation} {details}"


def adresse(route: str | None, valeurs: Mapping[str, object]) -> str | None:
    """L'écran à ouvrir, ou `None` : pas d'adresse, ou l'objet visé n'est plus connu."""
    if route is None or _absentes(route, valeurs):
        return None
    return texte(route, valeurs)
