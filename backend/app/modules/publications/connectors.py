"""Connecteurs d'envoi : un par réseau, derrière une même interface.

Le répartiteur (`cycle_envoi.py`) ne connaît pas les plateformes : il demande un connecteur au
registre et lui passe le texte, les médias et le jeton. Ajouter un réseau, c'est écrire un
connecteur et l'inscrire dans `CONNECTEURS`. Facebook et Instagram sont pris en charge ; pour
tout autre réseau, l'envoi échoue avec un message qui le dit, il n'est jamais simulé.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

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


def _extraire_erreur_meta(reponse: httpx.Response, reseau: str) -> EnvoiError:
    """Traduit une réponse d'erreur Meta (Facebook / Instagram) en `EnvoiError`."""
    try:
        corps: Any = reponse.json()
    except ValueError:
        corps = {}
    if not isinstance(corps, dict):
        corps = {}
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
    return EnvoiError(
        f"{reseau} a refusé la publication : {detail}",
        cause_code=_traduire_erreur_meta(code, sous_code)[0],
    )


def _json_dict(reponse: httpx.Response) -> dict[str, Any]:
    try:
        corps = reponse.json()
    except ValueError:
        return {}
    return corps if isinstance(corps, dict) else {}


class ConnecteurInstagram:
    """Publication sur un compte Instagram professionnel, par la Graph API Meta.

    Enchaîne la création du conteneur (`/{ig_id}/media`), l'attente de son traitement
    (`status_code == FINISHED`) puis sa publication (`/{ig_id}/media_publish`). Prend en
    charge une image, une vidéo (Reel) ou un carrousel de 2 à 10 médias.
    """

    def __init__(
        self,
        client_factory: ClientFactory = _client_par_defaut,
        *,
        delai_attente: float = 2.0,
        max_attentes: int = 15,
    ) -> None:
        self._client_factory = client_factory
        self._delai_attente = delai_attente
        self._max_attentes = max_attentes

    async def _post_meta(
        self,
        client: httpx.AsyncClient,
        url: str,
        donnees: dict[str, str],
        *,
        incertain_si_timeout: bool = False,
    ) -> dict[str, Any]:
        try:
            reponse = await client.post(url, data=donnees)
        except (httpx.ReadTimeout, httpx.WriteTimeout) as err:
            if incertain_si_timeout:
                raise EnvoiIncertainError(
                    "Instagram n'a pas répondu dans le délai imparti : la publication a peut-être "
                    "paru. Vérifiez le compte avant de relancer."
                ) from err
            raise EnvoiError("Impossible de joindre Instagram pour le moment.") from err
        except (httpx.TimeoutException, httpx.HTTPError) as err:
            raise EnvoiError("Impossible de joindre Instagram pour le moment.") from err

        corps = _json_dict(reponse)
        if reponse.status_code >= 400 or "error" in corps:
            raise _extraire_erreur_meta(reponse, "Instagram")
        return corps

    async def _attendre_conteneur(
        self, client: httpx.AsyncClient, racine_api: str, creation_id: str, jeton: str
    ) -> None:
        """Attend que Meta termine le traitement du conteneur avant de le publier."""
        url = f"{racine_api}/{creation_id}"
        for essai in range(self._max_attentes):
            try:
                reponse = await client.get(
                    url, params={"fields": "status_code,status", "access_token": jeton}
                )
            except (httpx.TimeoutException, httpx.HTTPError) as err:
                raise EnvoiError(
                    "Impossible de vérifier l'état du média chez Instagram."
                ) from err
            corps = _json_dict(reponse)
            if reponse.status_code >= 400 or "error" in corps:
                raise _extraire_erreur_meta(reponse, "Instagram")
            statut = str(corps.get("status_code") or "").upper()
            if statut in ("FINISHED", "PUBLISHED", ""):
                return
            if statut in ("ERROR", "EXPIRED"):
                detail = str(corps.get("status") or statut)
                raise EnvoiError(
                    f"Instagram n'a pas pu traiter le média ({detail}). Vérifiez que l'image ou "
                    "la vidéo est accessible publiquement et dans un format pris en charge."
                )
            if essai + 1 < self._max_attentes and self._delai_attente > 0:
                await asyncio.sleep(self._delai_attente)
        raise EnvoiError(
            "Instagram met trop de temps à traiter le média : réessayez dans quelques instants."
        )

    async def _creer_conteneur_media(
        self,
        client: httpx.AsyncClient,
        racine_compte: str,
        jeton: str,
        media: MediaAEnvoyer,
        *,
        legende: str | None = None,
        est_carrousel: bool = False,
    ) -> str:
        donnees: dict[str, str] = {"access_token": jeton}
        if media.kind == "image":
            donnees["image_url"] = media.url
        elif media.kind == "video":
            donnees["media_type"] = "VIDEO" if est_carrousel else "REELS"
            donnees["video_url"] = media.url
        else:
            raise EnvoiError("Instagram : ce type de fichier ne peut pas être publié.")
        if est_carrousel:
            donnees["is_carousel_item"] = "true"
        elif legende:
            donnees["caption"] = legende

        corps = await self._post_meta(client, f"{racine_compte}/media", donnees)
        creation_id = str(corps.get("id") or "")
        if not creation_id:
            raise EnvoiError("Instagram n'a pas renvoyé d'identifiant de conteneur média.")
        return creation_id

    async def _lire_permalink(
        self, client: httpx.AsyncClient, racine_api: str, media_id: str, jeton: str
    ) -> str | None:
        try:
            reponse = await client.get(
                f"{racine_api}/{media_id}",
                params={"fields": "permalink", "access_token": jeton},
            )
            if reponse.status_code < 400:
                lien = _json_dict(reponse).get("permalink")
                if isinstance(lien, str) and lien:
                    return lien
        except (httpx.TimeoutException, httpx.HTTPError):
            pass
        return None

    async def publier(
        self,
        plateforme: SocialPlatform,
        compte: SocialAccount,
        jeton: str,
        demande: DemandeEnvoi,
    ) -> ResultatEnvoi:
        medias = demande.medias
        if not medias:
            raise EnvoiError("Instagram exige au moins une image ou une vidéo.")
        if len(medias) > 10:
            raise EnvoiError("Instagram accepte au plus 10 médias par carrousel.")

        base = (plateforme.api_base_url or "https://graph.facebook.com").rstrip("/")
        version = (plateforme.api_version or "v26.0").strip("/")
        racine_api = f"{base}/{version}"
        racine_compte = f"{racine_api}/{compte.account_external_id}"

        async with self._client_factory() as client:
            if len(medias) == 1:
                creation_id = await self._creer_conteneur_media(
                    client, racine_compte, jeton, medias[0], legende=demande.texte
                )
                await self._attendre_conteneur(client, racine_api, creation_id, jeton)
            else:
                enfants: list[str] = []
                for media in medias:
                    id_enfant = await self._creer_conteneur_media(
                        client, racine_compte, jeton, media, est_carrousel=True
                    )
                    await self._attendre_conteneur(client, racine_api, id_enfant, jeton)
                    enfants.append(id_enfant)
                donnees_parent: dict[str, str] = {
                    "media_type": "CAROUSEL",
                    "children": ",".join(enfants),
                    "access_token": jeton,
                }
                if demande.texte:
                    donnees_parent["caption"] = demande.texte
                corps_parent = await self._post_meta(
                    client, f"{racine_compte}/media", donnees_parent
                )
                creation_id = str(corps_parent.get("id") or "")
                if not creation_id:
                    raise EnvoiError("Instagram n'a pas renvoyé d'identifiant de carrousel.")
                await self._attendre_conteneur(client, racine_api, creation_id, jeton)

            corps_pub = await self._post_meta(
                client,
                f"{racine_compte}/media_publish",
                {"creation_id": creation_id, "access_token": jeton},
                incertain_si_timeout=True,
            )
            identifiant = str(corps_pub.get("id") or "")
            if not identifiant:
                raise EnvoiIncertainError(
                    "Instagram a répondu sans identifiant de publication : vérifiez le compte "
                    "avant de relancer."
                )
            permalink = await self._lire_permalink(client, racine_api, identifiant, jeton)

        return ResultatEnvoi(external_id=identifiant, permalink=permalink)


CONNECTEURS: dict[str, Connecteur] = {
    "facebook": ConnecteurFacebook(),
    "instagram": ConnecteurInstagram(),
}


def connecteur_pour(code_reseau: str) -> Connecteur | None:
    """Le connecteur d'un réseau, ou `None` s'il n'est pas écrit."""
    return CONNECTEURS.get(code_reseau)
