"""Appels HTTP à LinkedIn : autorisation OAuth et lecture de la Community Management API.

Aucune règle métier ni accès à la base ici. Toute panne sort sous la forme d'une
`LinkedinError`, déjà traduite dans les causes d'IAGORA.

Référence : https://learn.microsoft.com/en-us/linkedin/marketing/community-management/
"""

import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from app.core.config import get_settings
from app.modules.platforms.models import SocialPlatform

API_PAR_DEFAUT = "https://api.linkedin.com"
# Version mensuelle de l'API. LinkedIn garantit chacune au moins un an : à relever avant
# novembre 2027, ou à surcharger dans `social_platforms.api_version`.
VERSION_PAR_DEFAUT = "202611"
URL_AUTORISATION = "https://www.linkedin.com/oauth/v2/authorization"
URL_JETON = "https://www.linkedin.com/oauth/v2/accessToken"
URL_INTROSPECTION = "https://www.linkedin.com/oauth/v2/introspectToken"
TIMEOUT_SECONDES = 15.0
# Garde-fou des recherches paginées : au-delà, on s'arrête plutôt que d'épuiser le quota.
PAGES_MAXIMUM = 10

# Seul ce rôle ouvre à la fois les statistiques et les publications d'une Page.
ROLE_ADMINISTRATEUR = "ADMINISTRATOR"

# Causes que le temps répare : le compte n'est pas en faute.
CAUSES_PASSAGERES = ("rate_limited", "platform_unavailable")


class LinkedinError(Exception):
    """Un appel à LinkedIn qui n'a pas abouti.

    `cause_code` est la cause dans le vocabulaire d'IAGORA, `message` la phrase à afficher,
    `brut` le détail conservé pour le diagnostic.
    """

    def __init__(self, cause_code: str, message: str, brut: str | None = None) -> None:
        super().__init__(message)
        self.cause_code = cause_code
        self.message = message
        self.brut = brut or message

    @property
    def passagere(self) -> bool:
        return self.cause_code in CAUSES_PASSAGERES


@dataclass(frozen=True)
class Delivrance:
    """Les clés remises par LinkedIn, à l'autorisation ou au renouvellement."""

    access_token: str
    access_expires_at: datetime | None
    refresh_token: str | None
    refresh_expires_at: datetime | None
    scopes: list[str]


def nouveau_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT_SECONDES)


def numero_organisation(identifiant: str) -> str:
    """Le numéro seul, que l'identifiant ait été saisi nu ou sous forme d'URN."""
    return identifiant.strip().removeprefix("urn:li:organization:")


def urn_organisation(identifiant: str) -> str:
    return f"urn:li:organization:{numero_organisation(identifiant)}"


def encoder(urn: str) -> str:
    """Un URN tel que Rest.li l'attend dans une adresse."""
    return quote(urn, safe="")


def liste_restli(urns: Iterable[str]) -> str:
    """`List(a,b)` : les parenthèses et les virgules restent en clair, les URN sont encodés."""
    return "List(" + ",".join(encoder(u) for u in urns) + ")"


def separer_scopes(valeur: Any) -> list[str]:
    """Selon le point d'accès, LinkedIn les sépare par des espaces ou par des virgules."""
    if not isinstance(valeur, str):
        return []
    return [s for s in re.split(r"[\s,]+", valeur) if s]


def _racine(plateforme: SocialPlatform) -> str:
    return (plateforme.api_base_url or API_PAR_DEFAUT).rstrip("/")


def _version(plateforme: SocialPlatform) -> str:
    saisie = (plateforme.api_version or "").strip()
    return saisie if re.fullmatch(r"\d{6}", saisie) else VERSION_PAR_DEFAUT


def _corps(reponse: httpx.Response) -> dict[str, Any]:
    try:
        corps = reponse.json()
    except ValueError:
        return {}
    return corps if isinstance(corps, dict) else {}


def _erreur_api(reponse: httpx.Response) -> LinkedinError:
    detail = str(_corps(reponse).get("message") or reponse.text[:300])
    brut = f"LinkedIn HTTP {reponse.status_code} : {detail}"
    statut = reponse.status_code
    if statut == 401:
        cause = "token_revoked" if "revoked" in detail.lower() else "token_expired"
        return LinkedinError(cause, "LinkedIn refuse le jeton d'accès de ce compte.", brut)
    if statut == 403:
        return LinkedinError(
            "permission_missing",
            "LinkedIn refuse l'accès : il manque une permission ou le rôle d'administrateur.",
            brut,
        )
    if statut == 429:
        return LinkedinError(
            "rate_limited", "Quota d'appels LinkedIn atteint. Réessayez plus tard.", brut
        )
    if statut == 426:
        # La version demandée a été retirée : c'est à IAGORA de changer, pas au compte.
        return LinkedinError(
            "platform_unavailable",
            "La version de l'API LinkedIn utilisée par IAGORA n'est plus acceptée.",
            brut,
        )
    if statut >= 500:
        return LinkedinError(
            "platform_unavailable", "Erreur temporaire côté LinkedIn. Réessayez plus tard.", brut
        )
    return LinkedinError("unknown", f"LinkedIn a refusé la demande : {detail}", brut)


async def _envoyer(
    client: httpx.AsyncClient, methode: str, url: str, **options: Any
) -> httpx.Response:
    try:
        return await client.request(methode, url, **options)
    except httpx.TimeoutException as err:
        raise LinkedinError(
            "platform_unavailable", "LinkedIn n'a pas répondu dans le délai imparti."
        ) from err
    except httpx.HTTPError as err:
        raise LinkedinError(
            "platform_unavailable", "Impossible de joindre LinkedIn pour le moment.", str(err)
        ) from err


async def lire(
    client: httpx.AsyncClient,
    plateforme: SocialPlatform,
    chemin: str,
    jeton: str,
    *,
    methode_restli: str | None = None,
) -> dict[str, Any]:
    """`GET /rest/{chemin}`. `chemin` porte sa propre chaîne de requête, déjà encodée."""
    entetes = {
        "Authorization": f"Bearer {jeton}",
        "LinkedIn-Version": _version(plateforme),
        "X-Restli-Protocol-Version": "2.0.0",
    }
    if methode_restli:
        entetes["X-RestLi-Method"] = methode_restli
    reponse = await _envoyer(client, "GET", f"{_racine(plateforme)}/rest/{chemin}", headers=entetes)
    if reponse.status_code >= 400:
        raise _erreur_api(reponse)
    return _corps(reponse)


def _a_une_suite(corps: dict[str, Any], recus: int, taille: int) -> bool:
    """LinkedIn annonce la suite par un lien `next`, parfois après une page incomplète."""
    liens = (corps.get("paging") or {}).get("links") or []
    if any(isinstance(lien, dict) and lien.get("rel") == "next" for lien in liens):
        return recus > 0
    return recus >= taille


async def parcourir(
    client: httpx.AsyncClient,
    plateforme: SocialPlatform,
    chemin: str,
    jeton: str,
    *,
    taille: int,
    methode_restli: str | None = None,
) -> AsyncIterator[list[Any]]:
    """Les `elements` d'une recherche, page après page, dans la limite de `PAGES_MAXIMUM`."""
    for numero in range(PAGES_MAXIMUM):
        corps = await lire(
            client,
            plateforme,
            f"{chemin}&start={numero * taille}&count={taille}",
            jeton,
            methode_restli=methode_restli,
        )
        elements = corps.get("elements") or []
        yield elements
        if not _a_une_suite(corps, len(elements), taille):
            return


async def lire_tout(
    client: httpx.AsyncClient, plateforme: SocialPlatform, chemin: str, jeton: str, *, taille: int
) -> list[Any]:
    return [
        element
        async for page in parcourir(client, plateforme, chemin, jeton, taille=taille)
        for element in page
    ]


# --- autorisation ----------------------------------------------------------------


def _identifiants() -> tuple[str, str]:
    reglages = get_settings()
    secret = reglages.LINKEDIN_CLIENT_SECRET
    return reglages.LINKEDIN_CLIENT_ID, secret.get_secret_value() if secret else ""


def url_autorisation(etat: str) -> str:
    """La page de LinkedIn où la personne accorde l'accès."""
    reglages = get_settings()
    parametres = {
        "response_type": "code",
        "client_id": reglages.LINKEDIN_CLIENT_ID,
        "redirect_uri": reglages.linkedin_redirect_uri,
        "state": etat,
        "scope": " ".join(separer_scopes(reglages.LINKEDIN_SCOPES)),
    }
    return f"{URL_AUTORISATION}?{urlencode(parametres, quote_via=quote)}"


async def _demander_jeton(client: httpx.AsyncClient, donnees: dict[str, str]) -> Delivrance:
    identifiant, secret = _identifiants()
    reponse = await _envoyer(
        client,
        "POST",
        URL_JETON,
        data={**donnees, "client_id": identifiant, "client_secret": secret},
    )
    corps = _corps(reponse)
    if reponse.status_code >= 500:
        raise LinkedinError(
            "platform_unavailable", "Erreur temporaire côté LinkedIn. Réessayez plus tard."
        )
    jeton = corps.get("access_token")
    if reponse.status_code >= 400 or not isinstance(jeton, str) or not jeton:
        detail = str(corps.get("error_description") or corps.get("error") or reponse.text[:300])
        brut = f"LinkedIn HTTP {reponse.status_code} : {detail}"
        # 400 : le code ou le jeton de renouvellement est refusé. Sinon (401 sur le secret,
        # par exemple), c'est notre configuration qui est en cause, jamais le compte.
        if reponse.status_code == 400:
            raise LinkedinError(
                "token_expired", f"LinkedIn refuse de délivrer un jeton : {detail}", brut
            )
        raise LinkedinError(
            "configuration",
            "LinkedIn refuse les identifiants de l'application (client id ou secret).",
            brut,
        )

    maintenant = datetime.now(UTC)

    def echeance(champ: str) -> datetime | None:
        secondes = corps.get(champ)
        if isinstance(secondes, int) and secondes > 0:
            return maintenant + timedelta(seconds=secondes)
        return None

    renouvellement = corps.get("refresh_token")
    return Delivrance(
        access_token=jeton,
        access_expires_at=echeance("expires_in"),
        refresh_token=renouvellement if isinstance(renouvellement, str) else None,
        refresh_expires_at=echeance("refresh_token_expires_in"),
        scopes=separer_scopes(corps.get("scope")),
    )


async def echanger_code(client: httpx.AsyncClient, code: str) -> Delivrance:
    return await _demander_jeton(
        client,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": get_settings().linkedin_redirect_uri,
        },
    )


async def renouveler(client: httpx.AsyncClient, refresh_token: str) -> Delivrance:
    return await _demander_jeton(
        client, {"grant_type": "refresh_token", "refresh_token": refresh_token}
    )


async def introspecter(client: httpx.AsyncClient, jeton: str) -> dict[str, Any] | None:
    """État du jeton vu par LinkedIn, ou `None` quand on ne peut pas le demander."""
    identifiant, secret = _identifiants()
    if not identifiant or not secret:
        return None
    try:
        reponse = await _envoyer(
            client,
            "POST",
            URL_INTROSPECTION,
            data={"client_id": identifiant, "client_secret": secret, "token": jeton},
        )
    except LinkedinError:
        return None
    if reponse.status_code != 200:
        return None
    corps = _corps(reponse)
    return corps if "active" in corps else None


# --- Pages -----------------------------------------------------------------------


async def roles_sur_les_pages(
    client: httpx.AsyncClient, plateforme: SocialPlatform, jeton: str
) -> dict[str, set[str]]:
    """Numéro de Page → rôles approuvés de la personne qui a donné le jeton."""
    elements = await lire_tout(
        client, plateforme, "organizationAcls?q=roleAssignee&state=APPROVED", jeton, taille=100
    )
    roles: dict[str, set[str]] = {}
    for element in elements:
        if not isinstance(element, dict):
            continue
        # La documentation emploie les deux noms de champ.
        urn = element.get("organization") or element.get("organizationTarget")
        role = element.get("role")
        if isinstance(urn, str) and isinstance(role, str):
            roles.setdefault(numero_organisation(urn), set()).add(role)
    return roles


async def fiche_page(
    client: httpx.AsyncClient, plateforme: SocialPlatform, numero: str, jeton: str
) -> dict[str, Any]:
    return await lire(client, plateforme, f"organizations/{quote(numero, safe='')}", jeton)


def nom_de_page(fiche: dict[str, Any], numero: str) -> str:
    nom = fiche.get("localizedName")
    return nom if isinstance(nom, str) and nom else f"Page LinkedIn {numero}"


def adresse_de_page(fiche: dict[str, Any]) -> str | None:
    nom = fiche.get("vanityName")
    return f"https://www.linkedin.com/company/{nom}/" if isinstance(nom, str) and nom else None
