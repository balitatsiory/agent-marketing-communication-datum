"""Le jeton de Page, que Meta exige pour tout ce qui agit au nom d'une Page."""

import httpx
from sqlalchemy import and_, case

from app.modules.social_accounts.models import SocialAccount

# Liste des Pages d'un jeton : au plus ce nombre de lots de 100.
LOTS_MAX = 20

# Un compte qui hérite n'a pas de jeton à lui : c'est celui de son parent qui parle.
ID_DETENTEUR_DU_JETON = case(
    (
        and_(
            SocialAccount.credential_mode == "inherited",
            SocialAccount.id_social_accounts_parent.is_not(None),
        ),
        SocialAccount.id_social_accounts_parent,
    ),
    else_=SocialAccount.id_social_accounts,
)


def id_detenteur_du_jeton(compte: SocialAccount) -> int:
    """La même règle, pour un compte déjà chargé."""
    if compte.credential_mode == "inherited" and compte.id_social_accounts_parent:
        return compte.id_social_accounts_parent
    return compte.id_social_accounts


async def jeton_de_page(
    client: httpx.AsyncClient,
    base: str,
    version: str,
    page_id: str,
    access_token: str,
) -> str:
    """Dérive le jeton de Page si le jeton enregistré est un jeton utilisateur ou système.

    `GET /{page_id}?fields=access_token` renvoie alors le jeton de la Page. Si c'est déjà un
    jeton de Page, ou si Meta ne le donne pas, on garde celui qu'on a : l'appel suivant dira
    pourquoi il est refusé. Le jeton part dans l'en-tête, jamais dans l'adresse.
    """
    try:
        reponse = await client.get(
            f"{base}/{version}/{page_id}",
            params={"fields": "access_token"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if reponse.status_code == 200:
            corps = reponse.json()
            if isinstance(corps, dict):
                derive = corps.get("access_token")
                if isinstance(derive, str) and derive:
                    return derive
    except (httpx.HTTPError, ValueError):
        pass
    return access_token


async def jeton_pour_instagram(
    client: httpx.AsyncClient,
    base: str,
    version: str,
    compte_instagram: str,
    access_token: str,
) -> str:
    """Le jeton de la Page liée au compte Instagram, qu'exigent les messages privés.

    Un jeton utilisateur ou système liste ses Pages ; si la liste n'est pas donnée, le jeton
    enregistré est déjà celui d'une Page, et on le garde.
    """
    apres: str | None = None
    try:
        for _ in range(LOTS_MAX):
            filtres = {"fields": "access_token,instagram_business_account", "limit": "100"}
            if apres:
                filtres["after"] = apres
            reponse = await client.get(
                f"{base}/{version}/me/accounts",
                params=filtres,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if reponse.status_code != 200:
                break
            corps = reponse.json()
            for page in corps.get("data") or []:
                lie = page.get("instagram_business_account") or {}
                if str(lie.get("id")) == compte_instagram and page.get("access_token"):
                    return str(page["access_token"])
            # Le curseur, pas l'adresse `next` : elle porte le jeton.
            suite = corps.get("paging") or {}
            apres = (suite.get("cursors") or {}).get("after")
            if not suite.get("next") or not apres:
                break
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        pass
    return access_token
