"""Réception des webhooks Meta : vérifier la signature, enregistrer, ne rien perdre.

Meta signe chaque appel avec le secret de l'application et réessaie tant qu'il n'a pas reçu 200 ;
après une heure d'échecs, il désabonne la Page. On enregistre donc l'événement et on répond tout
de suite ; le traitement vient après (lot M2) et peut être rejoué. Le contenu des messages
n'est jamais écrit dans les journaux.
"""

import hashlib
import hmac
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.webhooks.models import WebhookEvent

SOURCE_META = "meta"
PREFIXE_SIGNATURE = "sha256="
# Listes d'une entrée Meta : messages (et mode « veille » d'une autre application), changements.
_LISTES = ("messaging", "standby", "changes")


def signature_valide(corps: bytes, entete: str | None, secret: str) -> bool:
    """`X-Hub-Signature-256` : HMAC-SHA256 du corps reçu, tel quel, avec le secret."""
    if not entete or not entete.startswith(PREFIXE_SIGNATURE):
        return False
    attendue = hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendue.encode(), entete[len(PREFIXE_SIGNATURE) :].encode())


def evenements(charge: dict[str, Any]) -> Iterator[tuple[str | None, dict[str, Any]]]:
    """Découpe un appel en événements : (compte concerné, contenu à garder).

    Un appel peut en porter plusieurs ; chacun est dédoublonné séparément. L'heure de
    l'enveloppe, qui change d'un nouvel envoi à l'autre, n'en fait pas partie.
    """
    entrees = charge.get("entry")
    for entree in entrees if isinstance(entrees, list) else []:
        if not isinstance(entree, dict):
            continue
        compte = str(entree["id"])[:64] if entree.get("id") is not None else None
        trouve = False
        for liste in _LISTES:
            contenu = entree.get(liste)
            for element in contenu if isinstance(contenu, list) else []:
                trouve = True
                yield compte, {"kind": liste, "data": element}
        if not trouve:
            reste = {cle: valeur for cle, valeur in entree.items() if cle not in ("id", "time")}
            if reste:
                yield compte, {"kind": "entry", "data": reste}


def _empreinte(objet: str, compte: str | None, contenu: dict[str, Any]) -> str:
    canonique = json.dumps(
        [objet, compte, contenu], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonique.encode()).hexdigest()


async def enregistrer(session: AsyncSession, charge: dict[str, Any]) -> int:
    """Enregistre les événements nouveaux d'un appel dont la signature est vérifiée.

    Ne valide pas la transaction. Renvoie le nombre d'événements ajoutés.
    """
    objet = str(charge.get("object") or "inconnu")[:40]
    lignes = {
        _empreinte(objet, compte, contenu): {
            "source": SOURCE_META,
            "object_type": objet,
            "account_external_id": compte,
            "payload_json": contenu,
        }
        for compte, contenu in evenements(charge)
    }
    if not lignes:
        return 0
    ajoutes = await session.execute(
        insert(WebhookEvent)
        .values([{**ligne, "event_key": cle} for cle, ligne in lignes.items()])
        .on_conflict_do_nothing(index_elements=["event_key"])
        .returning(WebhookEvent.id_webhook_events)
    )
    return len(ajoutes.all())


async def purger(session: AsyncSession, jours: int, maintenant: datetime | None = None) -> int:
    """Efface les événements plus vieux que `jours` : ils portent des messages de personnes."""
    limite = (maintenant or datetime.now(UTC)) - timedelta(days=jours)
    effaces = await session.execute(
        delete(WebhookEvent)
        .where(WebhookEvent.received_at < limite)
        .returning(WebhookEvent.id_webhook_events)
    )
    return len(effaces.all())
