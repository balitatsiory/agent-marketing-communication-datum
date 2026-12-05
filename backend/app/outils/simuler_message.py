"""Fait comme si Meta annonçait un message, pour essayer la messagerie sur un poste.

    python -m app.outils.simuler_message --nom "Hery" --texte "Quels sont les tarifs ?"
    python -m app.outils.simuler_message --reseau instagram --canal comment --nom "Lova" \\
        --texte "Intéressée !"
    python -m app.outils.simuler_message --nom "Rado" --texte "Bonjour" --il-y-a 21

`--il-y-a` recule le message d'autant d'heures : de quoi essayer la fenêtre de 24 h. Le même
`--nom` en message privé continue la même conversation. Refusé sur un serveur de production.
"""

import argparse
import asyncio
import sys
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

# Lancé seul, l'outil doit connaître toutes les tables : les avis en désignent beaucoup.
from app.api import v1 as _modeles  # noqa: F401
from app.core.config import get_settings
from app.core.database import SessionFactory
from app.modules.messages import constants as c
from app.modules.messages import veille
from app.modules.messages.models import Conversation
from app.modules.messages.traitement import nommer, traiter_en_attente
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import SocialAccount
from app.modules.webhooks import service as webhooks
from app.modules.webhooks.models import WebhookEvent


def _cle(nom: str) -> str:
    sans_accent = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return veille.CONTACT_D_ESSAI + ("".join(x for x in sans_accent.lower() if x.isalnum()) or "x")


def charge(
    reseau: str, canal: str, compte: str, nom: str, texte: str, quand: datetime
) -> dict[str, Any]:
    """Un appel de la forme de ceux de Meta."""
    contact, unique = _cle(nom), uuid.uuid4().hex[:12]
    objet = "page" if reseau == "facebook" else "instagram"
    if canal == c.CANAL_PRIVE:
        entree: dict[str, Any] = {
            "messaging": [
                {
                    "sender": {"id": contact},
                    "recipient": {"id": compte},
                    "timestamp": int(quand.timestamp() * 1000),
                    "message": {"mid": f"essai-{unique}", "text": texte},
                }
            ]
        }
    elif canal == c.CANAL_MENTION:
        valeur = (
            {
                "item": "post",
                "verb": "add",
                "post_id": f"essai-post-{unique}",
                "sender_id": contact,
                "sender_name": nom,
                "message": texte,
                "created_time": int(quand.timestamp()),
            }
            if reseau == "facebook"
            else {"media_id": f"essai-media-{unique}"}
        )
        champ = "mention" if reseau == "facebook" else "mentions"
        entree = {"changes": [{"field": champ, "value": valeur}]}
    elif reseau == "facebook":
        entree = {
            "changes": [
                {
                    "field": "feed",
                    "value": {
                        "item": "comment",
                        "verb": "add",
                        "comment_id": f"essai-com-{unique}",
                        "post_id": "essai-publication",
                        "parent_id": "essai-publication",
                        "from": {"id": contact, "name": nom},
                        "message": texte,
                        "created_time": int(quand.timestamp()),
                    },
                }
            ]
        }
    else:
        entree = {
            "changes": [
                {
                    "field": "comments",
                    "value": {
                        "id": f"essai-com-{unique}",
                        "text": texte,
                        "from": {"id": contact, "username": nom},
                        "media": {"id": "essai-publication"},
                    },
                }
            ]
        }
    return {"object": objet, "entry": [{"id": compte, "time": 0, **entree}]}


async def simuler(
    session: AsyncSession,
    *,
    reseau: str,
    canal: str,
    nom: str,
    texte: str,
    il_y_a: float = 0,
) -> None:
    """Enregistre et traite le message comme un appel de Meta. Ne valide pas la transaction.

    Raises:
        ValueError: aucun compte du réseau n'est raccordé, ou message non traité.
    """
    compte = (
        await session.execute(
            select(SocialAccount)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(SocialPlatform.code == reseau, SocialAccount.deleted_at.is_(None))
            .order_by(SocialAccount.id_social_accounts)
            .limit(1)
        )
    ).scalar_one_or_none()
    if compte is None:
        raise ValueError(f"Aucun compte {reseau} n'est raccordé dans cette base.")
    quand = datetime.now(UTC) - timedelta(hours=il_y_a)
    # Le message simulé seulement : un arriéré ne doit pas le laisser de côté.
    avant = await session.scalar(select(func.max(WebhookEvent.id_webhook_events)))
    await webhooks.enregistrer(
        session, charge(reseau, canal, compte.account_external_id, nom, texte, quand)
    )
    if not await traiter_en_attente(session, apres=int(avant or 0)):
        raise ValueError("Message enregistré mais non traité : voir le journal.")
    if canal == c.CANAL_PRIVE:
        # Meta ne donne pas le nom dans un message privé ; il le fait à la demande.
        conversation = await session.scalar(
            select(Conversation).where(
                Conversation.id_social_accounts == compte.id_social_accounts,
                Conversation.channel == canal,
                Conversation.external_thread_id == _cle(nom),
            )
        )
        if conversation is not None and conversation.contact_name is None:
            await nommer(session, conversation, nom)


async def _executer(options: argparse.Namespace) -> int:
    if get_settings().ENVIRONMENT == "production":
        print("Refusé : cet outil n'écrit pas dans une base de production.", file=sys.stderr)
        return 1
    async with SessionFactory() as session:
        try:
            await simuler(
                session,
                reseau=options.reseau,
                canal=options.canal,
                nom=options.nom,
                texte=options.texte,
                il_y_a=options.il_y_a,
            )
        except ValueError as erreur:
            print(erreur, file=sys.stderr)
            return 1
        # La veille, tout de suite : avis de fenêtre sans attendre son prochain passage.
        await veille.signaler_les_fenetres(session, datetime.now(UTC))
        await session.commit()
    print("Message simulé : actualisez l'écran Messagerie.")
    return 0


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__)
    parseur.add_argument("--reseau", choices=c.RESEAUX, default="facebook")
    parseur.add_argument("--canal", choices=c.CANAUX, default=c.CANAL_PRIVE)
    parseur.add_argument("--nom", required=True)
    parseur.add_argument("--texte", required=True)
    parseur.add_argument("--il-y-a", type=float, default=0, help="heures dans le passé")
    sys.exit(asyncio.run(_executer(parseur.parse_args())))


if __name__ == "__main__":
    main()
