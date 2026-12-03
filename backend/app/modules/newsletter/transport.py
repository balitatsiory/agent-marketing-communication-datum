"""Départ des messages : par SMTP, ou en simulation.

En simulation (`NEWSLETTER_SIMULATION=true`), rien ne quitte le poste : chaque message est écrit
dans un fichier `.eml` du dossier de simulation, qu'on ouvre avec un logiciel de messagerie.
"""

import uuid
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.email_accounts import service as comptes_envoi
from app.modules.email_accounts.smtp_client import SmtpResult


def dossier_de_simulation() -> Path:
    return Path(get_settings().NEWSLETTER_SIMULATION_DIR).resolve()


async def envoyer(
    session: AsyncSession, id_email_accounts: int, messages: list[EmailMessage]
) -> list[SmtpResult]:
    """Un résultat par message, dans l'ordre."""
    if not get_settings().NEWSLETTER_SIMULATION:
        return await comptes_envoi.envoyer_messages(session, id_email_accounts, messages)
    dossier = dossier_de_simulation()
    dossier.mkdir(parents=True, exist_ok=True)
    resultats = []
    for message in messages:
        # Pas d'adresse dans le nom du fichier : elle est dans le message.
        nom = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.eml"
        (dossier / nom).write_bytes(message.as_bytes())
        resultats.append(SmtpResult(ok=True, message=f"Simulation : {nom}", latency_ms=0))
    return resultats
