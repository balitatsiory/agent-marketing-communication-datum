"""Abonne les Pages Facebook raccordées à l'application Meta (webhook).

    python -m app.outils.abonner_page_meta            montre l'abonnement actuel
    python -m app.outils.abonner_page_meta --abonner  abonne aux messages

Le jeton enregistré (de Page ou utilisateur) doit porter `pages_messaging` et
`pages_manage_metadata`. Les champs à
recevoir se cochent aussi dans le tableau de bord de l'application Meta.
"""

import argparse
import asyncio
import sys
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory
from app.core.errors import ApiError
from app.core.security import decrypt_token
from app.modules.messages.constants import CHAMPS_PAGE
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.jetons import ID_DETENTEUR_DU_JETON, jeton_de_page
from app.modules.social_accounts.models import SocialAccount, SocialAccountToken

# Messages privés (et ceux écrits depuis Meta), commentaires et mentions.
CHAMPS = ",".join(CHAMPS_PAGE)


async def pages(session: AsyncSession) -> list[tuple[SocialAccount, SocialPlatform, str]]:
    """Les Pages Facebook raccordées, avec leur jeton actif."""
    lignes = await session.execute(
        select(SocialAccount, SocialPlatform, SocialAccountToken.access_token_encrypted)
        .join(
            SocialPlatform,
            SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
        )
        .join(
            SocialAccountToken,
            SocialAccountToken.id_social_accounts == ID_DETENTEUR_DU_JETON,
        )
        .where(
            SocialPlatform.code == "facebook",
            SocialAccount.deleted_at.is_(None),
            SocialAccountToken.superseded_at.is_(None),
            SocialAccountToken.revoked_at.is_(None),
        )
        .order_by(SocialAccount.id_social_accounts)
    )
    return [(compte, reseau, decrypt_token(jeton)) for compte, reseau, jeton in lignes.all()]


async def abonnement(
    client: httpx.AsyncClient,
    compte: SocialAccount,
    reseau: SocialPlatform,
    jeton: str,
    *,
    abonner: bool,
) -> tuple[bool, Any]:
    """Lit l'abonnement de la Page, ou l'abonne. Le jeton part dans le corps ou l'en-tête."""
    base = (reseau.api_base_url or "https://graph.facebook.com").rstrip("/")
    version = (reseau.api_version or "v22.0").strip("/")
    adresse = f"{base}/{version}/{compte.account_external_id}/subscribed_apps"
    # Meta n'accepte ici qu'un jeton de Page ; celui enregistré peut être un jeton utilisateur.
    jeton = await jeton_de_page(client, base, version, compte.account_external_id, jeton)
    entetes = {"Authorization": f"Bearer {jeton}"}
    if abonner:
        reponse = await client.post(adresse, headers=entetes, data={"subscribed_fields": CHAMPS})
    else:
        reponse = await client.get(adresse, headers=entetes)
    try:
        corps = reponse.json()
    except ValueError:
        corps = reponse.text[:300]
    return reponse.status_code < 400, corps


async def traiter(
    client: httpx.AsyncClient,
    trouvees: list[tuple[SocialAccount, SocialPlatform, str]],
    *,
    abonner: bool,
) -> bool:
    """Chaque Page à son tour : une panne sur l'une n'empêche pas les suivantes.

    Returns:
        Vrai si toutes les Pages ont réussi.
    """
    tout_reussi = True
    for compte, reseau, jeton in trouvees:
        try:
            reussi, corps = await abonnement(client, compte, reseau, jeton, abonner=abonner)
            etat = "ok" if reussi else "REFUSÉ"
        except httpx.RequestError as erreur:
            reussi, etat = False, "ÉCHEC"
            corps = f"Meta injoignable ({type(erreur).__name__})."
        tout_reussi &= reussi
        print(f"{compte.account_display_name} : {etat} · {corps}")
    return tout_reussi


async def _executer(abonner: bool) -> int:
    async with SessionFactory() as session:
        try:
            trouvees = await pages(session)
        except ApiError:
            print(
                "Jeton de Page illisible : TOKEN_ENCRYPTION_KEY doit être la même que sur le "
                "poste d'où vient la base.",
                file=sys.stderr,
            )
            return 1
    if not trouvees:
        print("Aucune Page Facebook raccordée avec un jeton actif.", file=sys.stderr)
        return 1
    async with httpx.AsyncClient(timeout=20) as client:
        return 0 if await traiter(client, trouvees, abonner=abonner) else 1


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__)
    parseur.add_argument("--abonner", action="store_true", help="abonner (sinon : montrer)")
    sys.exit(asyncio.run(_executer(parseur.parse_args().abonner)))


if __name__ == "__main__":
    main()
