"""Connecteurs d'envoi : un par réseau, derrière une même interface.

Le répartiteur (`dispatcher.py`) ne connaît pas Facebook : il demande un connecteur au
registre et lui passe le texte, les médias et le jeton. Ajouter un réseau, c'est écrire un
connecteur et l'inscrire dans `CONNECTEURS`. Seul Facebook est écrit pour l'instant ; pour
tout autre réseau, l'envoi échoue avec un message qui le dit, il n'est jamais simulé.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import SocialAccount
from app.modules.social_accounts.verifier import _traduire_erreur_meta

TIMEOUT_SECONDES = 30.0


class EnvoiError(Exception):
    """Un envoi qui n'a pas abouti. Le message est en français et s'affiche tel quel.

    `cause_code` est la cause dans notre vocabulaire, quand le réseau a répondu par une erreur.
    """

    def __init__(self, message: str, cause_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.cause_code = cause_code


class EnvoiIncertainError(EnvoiError):
    """Le réseau a peut-être reçu la publication : la requête est partie, la réponse manque.

    Ce n'est pas un échec : relancer pourrait publier deux fois. L'envoi est marqué « à
    vérifier » et n'est jamais retenté automatiquement.
    """


@dataclass(frozen=True)
class MediaAEnvoyer:
    """Un média, désigné par son adresse publique."""

    url: str
    kind: str  # image | video | document


@dataclass(frozen=True)
class DemandeEnvoi:
    texte: str
    medias: tuple[MediaAEnvoyer, ...]


@dataclass(frozen=True)
class ResultatEnvoi:
    external_id: str
    permalink: str | None


class Connecteur(Protocol):
    """Ce qu'un réseau sait faire."""

    async def publier(
        self,
        plateforme: SocialPlatform,
        compte: SocialAccount,
        jeton: str,
        demande: DemandeEnvoi,
    ) -> ResultatEnvoi: ...


ClientFactory = Callable[[], httpx.AsyncClient]


def _client_par_defaut() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT_SECONDES)


class ConnecteurFacebook:
    """Publication sur une Page Facebook, par la Graph API.

    Texte seul : `/feed`. Une image : `/photos`. Une vidéo : `/videos`. Plusieurs médias
    (carrousel) ne sont pas encore pris en charge : l'envoi échoue au lieu de n'en publier
    qu'une partie.
    """

    def __init__(self, client_factory: ClientFactory = _client_par_defaut) -> None:
        self._client_factory = client_factory

    async def publier(
        self,
        plateforme: SocialPlatform,
        compte: SocialAccount,
        jeton: str,
        demande: DemandeEnvoi,
    ) -> ResultatEnvoi:
        base = (plateforme.api_base_url or "https://graph.facebook.com").rstrip("/")
        version = (plateforme.api_version or "v26.0").strip("/")
        racine = f"{base}/{version}/{compte.account_external_id}"
        medias = demande.medias

        if len(medias) > 1:
            raise EnvoiError(
                "Facebook : l'envoi de plusieurs médias (carrousel) n'est pas encore pris en "
                "charge. Gardez un seul média ou publiez à la main."
            )
        if not medias:
            point, donnees = "feed", {"message": demande.texte}
        elif medias[0].kind == "image":
            point, donnees = "photos", {"url": medias[0].url, "caption": demande.texte}
        elif medias[0].kind == "video":
            point, donnees = "videos", {"file_url": medias[0].url, "description": demande.texte}
        else:
            raise EnvoiError("Facebook : ce type de fichier ne peut pas être publié tel quel.")

        donnees = {**donnees, "access_token": jeton}
        try:
            async with self._client_factory() as client:
                reponse = await client.post(f"{racine}/{point}", data=donnees)
        except (httpx.ReadTimeout, httpx.WriteTimeout) as err:
            # La requête est partie : Facebook a peut-être créé la publication.
            raise EnvoiIncertainError(
                "Facebook n'a pas répondu dans le délai imparti : la publication a peut-être "
                "paru. Vérifiez la Page avant de relancer."
            ) from err
        except httpx.TimeoutException as err:
            raise EnvoiError("Impossible de joindre Facebook pour le moment.") from err
        except httpx.HTTPError as err:
            raise EnvoiError("Impossible de joindre Facebook pour le moment.") from err

        try:
            corps = reponse.json()
        except ValueError:
            corps = {}
        if not isinstance(corps, dict):
            corps = {}
        if reponse.status_code >= 400 or "error" in corps:
            erreur = corps.get("error")
            message = erreur.get("message") if isinstance(erreur, dict) else erreur
            detail = (
                (message if isinstance(message, str) and message else None)
                or reponse.text[:300]
                or f"HTTP {reponse.status_code}"
            )
            code, sous_code = (
                (erreur.get("code"), erreur.get("error_subcode"))
                if isinstance(erreur, dict)
                else (None, None)
            )
            raise EnvoiError(
                f"Facebook a refusé la publication : {detail}",
                cause_code=_traduire_erreur_meta(code, sous_code)[0],
            )

        identifiant = str(corps.get("post_id") or corps.get("id") or "")
        if not identifiant:
            # Accepté (2xx) mais sans identifiant : la publication existe peut-être.
            raise EnvoiIncertainError(
                "Facebook a répondu sans identifiant de publication : vérifiez la Page "
                "avant de relancer."
            )
        return ResultatEnvoi(
            external_id=identifiant,
            permalink=f"https://www.facebook.com/{identifiant}",
        )


CONNECTEURS: dict[str, Connecteur] = {"facebook": ConnecteurFacebook()}


def connecteur_pour(code_reseau: str) -> Connecteur | None:
    """Le connecteur d'un réseau, ou `None` s'il n'est pas écrit."""
    return CONNECTEURS.get(code_reseau)
