"""Les appels à Meta de la messagerie : répondre, et connaître le nom d'un contact.

Un refus et une incertitude ne se traitent pas pareil : après un refus, rien n'est parti et on
peut relancer ; sans réponse de Meta, le message est peut-être parti.
"""

from dataclasses import dataclass

import httpx

from app.modules.messages import constants as c
from app.modules.social_accounts.jetons import jeton_de_page, jeton_pour_instagram

DELAI_SECONDES = 20.0
INCERTAIN = "Résultat inconnu : vérifiez sur le réseau avant de relancer."


class EnvoiRefuseError(Exception):
    """Rien n'est parti."""


class EnvoiIncertainError(Exception):
    """Meta n'a pas confirmé : le message est peut-être parti."""


@dataclass(frozen=True)
class Compte:
    """Ce qu'il faut savoir du compte raccordé pour parler en son nom."""

    reseau: str
    id_externe: str
    jeton: str
    base: str
    version: str


@dataclass(frozen=True)
class Cible:
    """À qui l'on répond."""

    canal: str
    fil: str
    contact: str | None
    publication: str | None


async def _jeton(client: httpx.AsyncClient, compte: Compte) -> str:
    derive = jeton_de_page if compte.reseau == "facebook" else jeton_pour_instagram
    return await derive(client, compte.base, compte.version, compte.id_externe, compte.jeton)


def _motif(reponse: httpx.Response) -> str:
    try:
        erreur = reponse.json().get("error")
    except (ValueError, AttributeError):
        erreur = None
    if not isinstance(erreur, dict):
        erreur = {}
    code, detail = erreur.get("code"), erreur.get("error_subcode")
    if code == 190:
        return "Le jeton du compte n'est plus valable : reconnectez le compte."
    if detail == 2018278 or detail == 2534022:
        return "La fenêtre de réponse de 24 heures est fermée."
    if code in (10, 200, 294):
        return "Meta refuse : il manque un droit au jeton du compte."
    return str(erreur.get("message") or f"Meta refuse (HTTP {reponse.status_code}).")[:500]


def _requete(compte: Compte, cible: Cible, texte: str) -> tuple[str, dict[str, object]]:
    racine = f"{compte.base}/{compte.version}"
    if cible.canal == c.CANAL_PRIVE:
        return f"{racine}/me/messages", {
            "json": {
                "recipient": {"id": cible.contact},
                "messaging_type": "RESPONSE",
                "message": {"text": texte},
            }
        }
    if compte.reseau == "instagram" and cible.canal == c.CANAL_MENTION:
        donnees = {"media_id": cible.publication, "message": texte}
        if cible.fil != cible.publication:
            donnees["comment_id"] = cible.fil
        return f"{racine}/{compte.id_externe}/mentions", {"data": donnees}
    suite = "replies" if compte.reseau == "instagram" else "comments"
    return f"{racine}/{cible.fil}/{suite}", {"data": {"message": texte}}


async def envoyer(client: httpx.AsyncClient, compte: Compte, cible: Cible, texte: str) -> str:
    """Envoie la réponse et renvoie l'identifiant que Meta lui donne.

    Raises:
        EnvoiRefuseError: rien n'est parti.
        EnvoiIncertainError: on ne sait pas.
    """
    jeton = await _jeton(client, compte)
    adresse, contenu = _requete(compte, cible, texte)
    try:
        reponse = await client.post(
            adresse,
            headers={"Authorization": f"Bearer {jeton}"},
            **contenu,  # type: ignore[arg-type]
        )
    except (httpx.ConnectError, httpx.ConnectTimeout) as erreur:
        raise EnvoiRefuseError("Meta est injoignable : rien n'est parti.") from erreur
    except httpx.RequestError as erreur:
        raise EnvoiIncertainError(INCERTAIN) from erreur
    if reponse.status_code >= 500:
        raise EnvoiIncertainError(INCERTAIN)
    if reponse.status_code >= 400:
        raise EnvoiRefuseError(_motif(reponse))
    try:
        corps = reponse.json()
        identifiant = corps.get("message_id") or corps.get("id")
    except (ValueError, AttributeError) as erreur:
        raise EnvoiIncertainError(INCERTAIN) from erreur
    if not identifiant:
        raise EnvoiIncertainError(INCERTAIN)
    return str(identifiant)


async def nom_du_contact(client: httpx.AsyncClient, compte: Compte, contact: str) -> str | None:
    """Le nom d'une personne qui a écrit en privé, ou `None` si Meta ne le donne pas."""
    jeton = await _jeton(client, compte)
    champs = "name,username" if compte.reseau == "instagram" else "first_name,last_name"
    try:
        reponse = await client.get(
            f"{compte.base}/{compte.version}/{contact}",
            params={"fields": champs},
            headers={"Authorization": f"Bearer {jeton}"},
        )
        if reponse.status_code != 200:
            return None
        corps = reponse.json()
        entier = " ".join(
            str(corps[champ]) for champ in ("first_name", "last_name") if corps.get(champ)
        )
        return str(corps.get("name") or corps.get("username") or entier or "") or None
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
