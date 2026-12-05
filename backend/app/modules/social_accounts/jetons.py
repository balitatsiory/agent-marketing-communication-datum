"""Le jeton de Page, que Meta exige pour tout ce qui agit au nom d'une Page."""

import httpx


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
    try:
        reponse = await client.get(
            f"{base}/{version}/me/accounts",
            params={"fields": "access_token,instagram_business_account", "limit": 100},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        pages = reponse.json().get("data") if reponse.status_code == 200 else None
        for page in pages if isinstance(pages, list) else []:
            lie = page.get("instagram_business_account") or {}
            if str(lie.get("id")) == compte_instagram and page.get("access_token"):
                return str(page["access_token"])
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    return access_token
