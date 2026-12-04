"""Prévenir les inscrits d'un report ou d'une annulation (WEB-9 à WEB-11)."""

# ruff: noqa: F401, F811  (les fixtures `bureau` et `reglages_par_defaut` viennent de test_lots)

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.newsletter.constants import MODELES_STANDARDS
from app.modules.webinars.constants import STATUS_CANCELLED
from app.modules.webinars.models import Webinar
from app.modules.webinars.service import id_statut
from tests.conftest import entete
from tests.modules.newsletter.test_lots import (
    NL,
    SMTP,
    Bureau,
    bureau,
    inscrire,
    partis,
    reglages_par_defaut,
    smtp,
    webinaire,
)

pytestmark = pytest.mark.asyncio


async def laisser_passer_le_temps(session: AsyncSession) -> None:
    """Recule d'une heure ce qui est déjà écrit : la suite arrive « après ».

    Toute la suite d'un essai tient dans une transaction, donc au même `now()`. Le journal est
    en ajout seul : son déclencheur est suspendu le temps de l'essai, qui est annulé.
    """
    await session.execute(
        text("ALTER TABLE history_webinars DISABLE TRIGGER trg_history_webinars_ajout_seul")
    )
    for table, colonne in (
        ("history_webinars", "created_at"),
        ("webinar_registrations", "registered_at"),
        ("newsletter_sends", "created_at"),
    ):
        await session.execute(text(f"UPDATE {table} SET {colonne} = {colonne} - interval '1 hour'"))


async def avis(client: AsyncClient, bureau: Bureau, id_webinars: int) -> dict[str, Any]:
    reponse = await client.get(f"{NL}/webinar-notice/{id_webinars}", headers=bureau.entetes)
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


async def reporter(
    client: AsyncClient, bureau: Bureau, session: AsyncSession, id_webinars: int, quand: datetime
) -> None:
    """Une date changée sans annonce, comme lorsqu'elle est reprise de zoom.us (D45).

    Depuis WEB-13, un report fait dans IAGORA s'annonce à l'enregistrement : seul ce chemin
    laisse encore quelque chose à proposer.
    """
    await laisser_passer_le_temps(session)
    fiche = await session.get(Webinar, id_webinars)
    assert fiche is not None
    fiche.journal_commentaire = "motif interne"
    fiche.starts_at = quand
    await session.flush()


async def annuler(
    client: AsyncClient, bureau: Bureau, session: AsyncSession, id_webinars: int
) -> None:
    """Une annulation restée sans annonce (antérieure à WEB-13)."""
    await laisser_passer_le_temps(session)
    fiche = await session.get(Webinar, id_webinars)
    assert fiche is not None
    fiche.id_webinar_statuses = await id_statut(session, STATUS_CANCELLED)
    await session.flush()


async def prevenir(
    client: AsyncClient, bureau: Bureau, session: AsyncSession, fiche: dict[str, Any]
) -> list[Any]:
    """Envoie le message tel que l'écran le préremplit. Renvoie les courriels partis."""
    await laisser_passer_le_temps(session)
    propose = await avis(client, bureau, fiche["id_webinars"])
    faux = smtp()
    with patch(SMTP, faux):
        reponse = await client.post(
            f"{NL}/sends",
            headers=bureau.entetes,
            json={
                "id_mail_templates": propose["id_mail_templates"],
                "id_email_accounts": bureau.compte,
                "id_webinars": fiche["id_webinars"],
                "webinar_audience": True,
                "variables": propose["variables"],
            },
        )
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["status_code"] == "sent", reponse.text
    return partis(faux)


async def nom_du_modele(client: AsyncClient, bureau: Bureau, identifiant: int) -> str:
    reponse = await client.get(f"{NL}/mail-templates/{identifiant}", headers=bureau.entetes)
    return str(reponse.json()["name"])


async def preparer(
    client: AsyncClient, bureau: Bureau, *adresses: str
) -> tuple[dict[str, Any], datetime]:
    debut = (datetime.now(UTC) + timedelta(days=5)).replace(minute=0, second=0, microsecond=0)
    fiche = await webinaire(
        client, bureau, timedelta(days=5), starts_at=debut.isoformat(), timezone="UTC"
    )
    await inscrire(client, fiche, *adresses)
    return fiche, debut


def heure(quand: datetime) -> str:
    return f"{quand.hour} h {quand.minute:02d}"


async def test_un_report_se_propose_avec_l_ancienne_date_puis_disparait_une_fois_annonce(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr", "b@exemple.fr")
    idw = fiche["id_webinars"]
    assert (await avis(client, bureau, idw))["kind"] is None

    await reporter(client, bureau, session, idw, debut + timedelta(days=1, hours=2))
    propose = await avis(client, bureau, idw)

    assert (propose["kind"], propose["recipient_count"]) == ("reschedule", 2)
    assert propose["variables"]["ancienne_date"].endswith(f"{debut.year} à {heure(debut)}")
    assert f" {debut.day} " in propose["variables"]["ancienne_date"]
    # Le motif saisi pour l'historique est interne : il ne part pas chez les inscrits.
    assert "motif interne" not in str(propose["variables"])
    nom = await nom_du_modele(client, bureau, propose["id_mail_templates"])
    assert nom == "Modification ou annulation — séance"

    courriels = await prevenir(client, bureau, session, fiche)
    assert len(courriels) == 2
    assert (await avis(client, bureau, idw))["kind"] is None


async def test_l_ancienne_date_est_celle_que_les_inscrits_connaissent(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    deuxieme, troisieme = debut + timedelta(days=1), debut + timedelta(days=2)

    # Deux reports sans rien annoncer : l'inscrit connaît toujours la première date.
    await reporter(client, bureau, session, idw, deuxieme)
    await reporter(client, bureau, session, idw, troisieme)
    assert f" {debut.day} " in (await avis(client, bureau, idw))["variables"]["ancienne_date"]

    await prevenir(client, bureau, session, fiche)
    await reporter(client, bureau, session, idw, debut + timedelta(days=3))
    assert f" {troisieme.day} " in (await avis(client, bureau, idw))["variables"]["ancienne_date"]


async def test_revenir_a_la_date_connue_ne_laisse_rien_a_annoncer(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await reporter(client, bureau, session, idw, debut + timedelta(days=1))
    await reporter(client, bureau, session, idw, debut)

    assert (await avis(client, bureau, idw))["kind"] is None


async def test_une_date_corrigee_avant_la_premiere_inscription_ne_demande_rien(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    debut = datetime.now(UTC) + timedelta(days=5)
    fiche = await webinaire(client, bureau, timedelta(days=5), starts_at=debut.isoformat())
    idw = fiche["id_webinars"]
    await reporter(client, bureau, session, idw, debut + timedelta(days=1))
    await laisser_passer_le_temps(session)
    await inscrire(client, fiche, "a@exemple.fr")

    assert (await avis(client, bureau, idw))["kind"] is None


async def test_un_essai_a_une_adresse_saisie_ne_vaut_pas_annonce(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await reporter(client, bureau, session, idw, debut + timedelta(days=1))
    propose = await avis(client, bureau, idw)
    await laisser_passer_le_temps(session)
    with patch(SMTP, smtp()):
        reponse = await client.post(
            f"{NL}/sends",
            headers=bureau.entetes,
            json={
                "id_mail_templates": propose["id_mail_templates"],
                "id_email_accounts": bureau.compte,
                "id_webinars": idw,
                "recipients": [{"email": "essai@exemple.fr", "display_name": "Essai"}],
                "variables": propose["variables"],
            },
        )
    assert reponse.status_code == 201, reponse.text

    assert (await avis(client, bureau, idw))["kind"] == "reschedule"


async def test_une_annulation_propose_son_propre_modele(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await annuler(client, bureau, session, idw)

    propose = await avis(client, bureau, idw)
    assert propose["kind"] == "cancellation"
    assert "ancienne_date" not in propose["variables"]
    assert await nom_du_modele(client, bureau, propose["id_mail_templates"]) == (
        "Annulation — séance"
    )

    courriel = (await prevenir(client, bureau, session, fiche))[0]
    texte = str(courriel)
    assert "nouvelle s" not in texte and "{{" not in texte
    assert (await avis(client, bureau, idw))["kind"] is None


async def test_sans_inscrit_ou_en_brouillon_il_n_y_a_rien_a_annoncer(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    sans_inscrit = await webinaire(client, bureau, timedelta(days=5))
    await annuler(client, bureau, session, sans_inscrit["id_webinars"])
    brouillon = await client.post(
        "/api/v1/webinars",
        headers=bureau.entetes,
        json={
            "title": "Brouillon",
            "starts_at": (datetime.now(UTC) + timedelta(days=5)).isoformat(),
            "link_mode": "manual",
            "registration_mode": "iagora_form",
        },
    )
    await annuler(client, bureau, session, brouillon.json()["id_webinars"])

    for idw in (sans_inscrit["id_webinars"], brouillon.json()["id_webinars"]):
        assert (await avis(client, bureau, idw))["kind"] is None


async def test_le_modele_d_annulation_s_installe_seul_dans_une_bibliotheque_plus_ancienne(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    await annuler(client, bureau, session, fiche["id_webinars"])
    liste = (await client.get(f"{NL}/mail-templates?size=100", headers=bureau.entetes)).json()
    ids = {m["name"]: m["id_mail_templates"] for m in liste["items"]}
    for nom in ("Annulation — séance", "Compte rendu — après la séance"):
        retrait = await client.delete(f"{NL}/mail-templates/{ids[nom]}", headers=bureau.entetes)
        assert retrait.status_code == 204, retrait.text
    assert (await avis(client, bureau, fiche["id_webinars"]))["id_mail_templates"] is None

    installes = await client.post(
        f"{NL}/mail-templates/install-cancellation", headers=bureau.entetes
    )

    # Seul le modèle d'annulation revient : un autre standard retiré reste retiré.
    assert [m["name"] for m in installes.json()] == ["Annulation — séance"]
    apres = (await client.get(f"{NL}/mail-templates?size=100", headers=bureau.entetes)).json()
    assert apres["total"] == len(MODELES_STANDARDS) - 1
    assert (await avis(client, bureau, fiche["id_webinars"]))["id_mail_templates"] is not None


async def test_l_avis_demande_le_droit_d_envoyer(
    client: AsyncClient, bureau: Bureau, fabrique_utilisateur: Any, connexion: Any
) -> None:
    fiche = await webinaire(client, bureau, timedelta(days=5))
    sans_droit = await fabrique_utilisateur(droits=["manage_webinars"])
    jetons = await connexion(sans_droit.email)

    reponse = await client.get(
        f"{NL}/webinar-notice/{fiche['id_webinars']}", headers=entete(jetons)
    )

    assert reponse.status_code == 403


async def test_une_apostrophe_reste_une_apostrophe_dans_l_objet_et_l_apercu(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    reponse = await client.patch(
        f"/api/v1/webinars/{fiche['id_webinars']}",
        headers=bureau.entetes,
        json={"title": "L'IA <en> pratique"},
    )
    assert reponse.status_code == 200, reponse.text
    await annuler(client, bureau, session, fiche["id_webinars"])

    courriel = (await prevenir(client, bureau, session, fiche))[0]

    assert courriel["Subject"] == "Annulation : « L'IA <en> pratique »"
    page = courriel.get_body(preferencelist=("html",)).get_content()
    # Dans la page, la valeur est protégée, et une seule fois.
    assert "L&#x27;IA &lt;en&gt; pratique" in page
    assert "&amp;#x27;" not in page and "<en>" not in page
    envois = (await client.get(f"{NL}/sends", headers=bureau.entetes)).json()["items"]
    assert envois[0]["subject"] == "Annulation : « L'IA <en> pratique »"
