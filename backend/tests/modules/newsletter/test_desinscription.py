"""Newsletters, lot N0 : une adresse désabonnée ne reçoit plus rien."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.newsletter import desinscription, envois
from app.modules.newsletter.constants import MANAGE_MAIL_TEMPLATES, SEND_NEWSLETTERS
from app.modules.newsletter.models import NewsletterUnsubscription
from tests.conftest import entete
from tests.modules.newsletter.test_newsletter import (
    ACCEPTE,
    VALEURS_REELLES,
    compte_d_envoi,
)

pytestmark = pytest.mark.asyncio

PUBLIC = "/api/v1/public/unsubscribe"


@pytest.fixture
async def expediteur(
    client: AsyncClient,
    fabrique_utilisateur: Any,
    connexion: Any,
) -> tuple[dict[str, str], int, int]:
    """Entête, identifiant d'un modèle publié et d'un compte d'envoi."""
    personne = await fabrique_utilisateur(
        droits=[MANAGE_MAIL_TEMPLATES, SEND_NEWSLETTERS, "manage_email_accounts"]
    )
    jetons = await connexion(personne.email)
    compte = await compte_d_envoi(client, jetons)
    modeles = await client.post(
        "/api/v1/newsletter/mail-templates/install-standards", headers=entete(jetons)
    )
    return entete(jetons), int(modeles.json()[0]["id_mail_templates"]), compte


async def envoyer(
    client: AsyncClient, expediteur: tuple[dict[str, str], int, int], *adresses: str
) -> tuple[Any, AsyncMock]:
    entetes, modele, compte = expediteur
    faux = AsyncMock(side_effect=lambda _, messages: [ACCEPTE] * len(messages))
    with patch("app.modules.email_accounts.smtp_client.send_messages", new=faux):
        reponse = await client.post(
            "/api/v1/newsletter/sends",
            headers=entetes,
            json={
                "id_mail_templates": modele,
                "id_email_accounts": compte,
                "recipients": [{"email": a, "display_name": "Aina"} for a in adresses],
                "variables": VALEURS_REELLES,
            },
        )
    return reponse, faux


async def test_le_lien_du_message_desabonne_puis_l_adresse_ne_recoit_plus_rien(
    client: AsyncClient,
    session: AsyncSession,
    expediteur: tuple[dict[str, str], int, int],
) -> None:
    reponse, faux = await envoyer(client, expediteur, "aina@exemple.fr", "bao@exemple.fr")
    assert reponse.status_code == 201, reponse.text
    messages = faux.await_args.args[1]
    html = messages[0].get_body(("html",)).get_content()
    adresse_du_lien = desinscription.lien("aina@exemple.fr")
    assert adresse_du_lien in html
    assert messages[0]["List-Unsubscribe"] == f"<{adresse_du_lien}>"
    assert "aina" not in adresse_du_lien

    jeton = adresse_du_lien.rsplit("/", 1)[1]
    assert (await client.get(f"{PUBLIC}/{jeton}")).json() == {"is_unsubscribed": False}
    assert (await client.post(f"{PUBLIC}/{jeton}")).json() == {"is_unsubscribed": True}
    assert (await client.post(f"{PUBLIC}/{jeton}")).status_code == 200

    gardees = (await session.execute(select(NewsletterUnsubscription))).scalars().all()
    assert len(gardees) == 1 and "aina" not in gardees[0].email_fingerprint

    reponse, faux = await envoyer(client, expediteur, "Aina@Exemple.fr", "bao@exemple.fr")
    assert reponse.json()["excluded_unsubscribed"] == 1
    assert [m["To"].addresses[0].addr_spec for m in faux.await_args.args[1]] == ["bao@exemple.fr"]

    seule, faux = await envoyer(client, expediteur, "aina@exemple.fr")
    assert seule.status_code == 422
    assert seule.json()["error"]["code"] == "all_unsubscribed"
    faux.assert_not_awaited()

    assert (await client.post(f"{PUBLIC}/{jeton}/resubscribe")).json() == {"is_unsubscribed": False}
    reponse, _ = await envoyer(client, expediteur, "aina@exemple.fr")
    assert reponse.status_code == 201, reponse.text


async def test_un_jeton_falsifie_est_refuse(client: AsyncClient) -> None:
    bon = desinscription.jeton("aina@exemple.fr")
    autre = desinscription.jeton("bao@exemple.fr")
    melange = bon.split(".")[0] + "." + autre.split(".")[1]
    for mauvais in (melange, bon.split(".")[0], "abc.def", "abc.é", bon.upper()):
        assert (await client.get(f"{PUBLIC}/{mauvais}")).status_code == 404, mauvais


async def test_le_formulaire_ne_reabonne_pas_sans_le_titulaire_de_l_adresse(
    client: AsyncClient,
    session: AsyncSession,
    expediteur: tuple[dict[str, str], int, int],
) -> None:
    """Quiconque connaît une adresse peut remplir le formulaire : il ne réabonne rien."""
    adresse = "aina@exemple.fr"
    jeton = desinscription.jeton(adresse)
    await client.post(f"{PUBLIC}/{jeton}")

    faux = AsyncMock(side_effect=lambda _, messages: [ACCEPTE] * len(messages))
    with patch("app.modules.email_accounts.smtp_client.send_messages", new=faux):
        await envois.envoyer_lien_de_reabonnement(session, adresse)
        await envois.envoyer_lien_de_reabonnement(session, adresse)  # pas deux dans l'heure
        await envois.envoyer_lien_de_reabonnement(session, "jamais.desabonnee@exemple.fr")
    assert faux.await_count == 1
    [message] = faux.await_args.args[1]
    assert message["To"].addresses[0].addr_spec == adresse
    assert desinscription.lien(adresse) in message.get_body(("html",)).get_content()
    # Toujours désabonnée tant que le lien n'a pas servi.
    assert (await client.get(f"{PUBLIC}/{jeton}")).json() == {"is_unsubscribed": True}
    await client.post(f"{PUBLIC}/{jeton}/resubscribe")
    assert (await client.get(f"{PUBLIC}/{jeton}")).json() == {"is_unsubscribed": False}

