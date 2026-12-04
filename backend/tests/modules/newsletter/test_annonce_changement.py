"""Report et annulation annoncés à l'enregistrement (WEB-13 ; D32, D43 à D46)."""

# ruff: noqa: F401, F811  (les fixtures `bureau` et `reglages_par_defaut` viennent de test_lots)

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.modules.newsletter import envois
from app.modules.webinars.models import Webinar
from tests.conftest import entete
from tests.modules.newsletter.test_avis import laisser_passer_le_temps
from tests.modules.newsletter.test_lots import (
    NL,
    SMTP,
    Bureau,
    bureau,
    envois_de,
    inscrire,
    partis,
    reglages_par_defaut,
    smtp,
    webinaire,
)
from tests.modules.newsletter.test_newsletter import REFUSE

pytestmark = pytest.mark.asyncio

WEB = "/api/v1/webinars"


async def preparer(
    client: AsyncClient, bureau: Bureau, *adresses: str
) -> tuple[dict[str, Any], datetime]:
    debut = (datetime.now(UTC) + timedelta(days=5)).replace(minute=0, second=0, microsecond=0)
    fiche = await webinaire(
        client, bureau, timedelta(days=5), starts_at=debut.isoformat(), timezone="UTC"
    )
    if adresses:
        await inscrire(client, fiche, *adresses)
    return fiche, debut


async def lire(client: AsyncClient, bureau: Bureau, idw: int) -> dict[str, Any]:
    return dict((await client.get(f"{WEB}/{idw}", headers=bureau.entetes)).json())


async def preparation(
    client: AsyncClient, bureau: Bureau, idw: int, **parametres: str
) -> dict[str, Any]:
    reponse = await client.get(
        f"{WEB}/{idw}/change-notice", headers=bureau.entetes, params=parametres
    )
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


async def test_un_report_ne_s_enregistre_pas_sans_son_annonce(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr", "b@exemple.fr")
    idw = fiche["id_webinars"]
    nouveau = (debut + timedelta(days=1)).isoformat()

    pret = await preparation(client, bureau, idw, kind="reschedule", starts_at=nouveau)
    assert pret["required"] is True and pret["recipient_count"] == 2
    assert pret["blockers"] == [] and pret["template_name"] and pret["sender"]
    assert str(debut.day) in pret["variables"]["ancienne_date"]

    refus = await client.patch(f"{WEB}/{idw}", headers=bureau.entetes, json={"starts_at": nouveau})
    assert refus.status_code == 409
    assert refus.json()["error"]["code"] == "notice_required"
    assert datetime.fromisoformat((await lire(client, bureau, idw))["starts_at"]) == debut

    with patch(SMTP, new=(faux := smtp())):
        ok = await client.patch(
            f"{WEB}/{idw}",
            headers=bureau.entetes,
            json={
                "starts_at": nouveau,
                "notice": {
                    "variables": {
                        "detail_du_changement": "Salle indisponible.",
                        # Une saisie ne remplace pas la date que les inscrits connaissent.
                        "ancienne_date": "jamais",
                    }
                },
            },
        )
    assert ok.status_code == 200, ok.text
    courriels = partis(faux)
    assert len(courriels) == 2
    corps = str(courriels[0].get_body(preferencelist=("html",)).get_content())
    assert "Salle indisponible." in corps and "jamais" not in corps
    # Annoncé : plus rien à proposer sur la fiche.
    avis = (await client.get(f"{NL}/webinar-notice/{idw}", headers=bureau.entetes)).json()
    assert avis["kind"] is None


async def test_une_simple_correction_s_annonce_aussi_mais_pas_le_reste(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    url = f"{WEB}/{fiche['id_webinars']}"

    # Le titre, ou la même date renvoyée par le formulaire : rien à annoncer.
    for corps in ({"title": "Autre titre"}, {"starts_at": debut.isoformat()}):
        assert (await client.patch(url, headers=bureau.entetes, json=corps)).status_code == 200

    # D44 : un quart d'heure de correction prévient aussi.
    corrige = {"starts_at": (debut + timedelta(minutes=15)).isoformat()}
    refus = await client.patch(url, headers=bureau.entetes, json=corrige)
    assert refus.json()["error"]["code"] == "notice_required"
    effacee = await client.patch(url, headers=bureau.entetes, json={"starts_at": None})
    assert effacee.status_code == 409


async def test_une_annulation_part_avec_son_message_et_l_archivage_attend(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    url = f"{WEB}/{fiche['id_webinars']}"

    # D46 : archiver retirerait la séance sans rien dire.
    archive = await client.delete(url, headers=bureau.entetes)
    assert archive.status_code == 409 and "annulez-le" in archive.json()["error"]["message"]
    refus = await client.post(f"{url}/cancel", headers=bureau.entetes, json={})
    assert refus.json()["error"]["code"] == "notice_required"

    with patch(SMTP, new=(faux := smtp())):
        ok = await client.post(f"{url}/cancel", headers=bureau.entetes, json={"notice": {}})

    assert ok.status_code == 200, ok.text
    assert ok.json()["status_code"] == "cancelled"
    assert len(partis(faux)) == 1
    [envoi] = await envois_de(session, id_webinars=fiche["id_webinars"])
    assert envoi.is_webinar_audience is True and envoi.is_manual is True
    assert (await client.delete(url, headers=bureau.entetes)).status_code == 204


async def test_sans_inscrit_rien_n_est_exige(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau)
    url = f"{WEB}/{fiche['id_webinars']}"
    pret = await preparation(client, bureau, fiche["id_webinars"], kind="cancellation")
    assert pret["required"] is False

    reporte = await client.patch(
        url, headers=bureau.entetes, json={"starts_at": (debut + timedelta(days=1)).isoformat()}
    )
    assert reporte.status_code == 200, reporte.text
    assert (await client.post(f"{url}/cancel", headers=bureau.entetes, json={})).status_code == 200


async def test_ce_qui_empeche_l_envoi_empeche_le_changement(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    fabrique_utilisateur: Any,
    connexion: Any,
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    url = f"{WEB}/{idw}/cancel"

    # Qui n'a pas le droit d'envoyer ne peut pas annuler une séance attendue.
    sans_droit = await fabrique_utilisateur(droits=["manage_webinars"])
    h = entete(await connexion(sans_droit.email))
    refus = await client.post(url, headers=h, json={"notice": {}})
    assert refus.status_code == 409, refus.text
    assert refus.json()["error"]["code"] == "send_right_missing"

    # D43 : sans modèle en service, rien ne s'enregistre.
    liste = (await client.get(f"{NL}/mail-templates?size=100", headers=bureau.entetes)).json()
    modele = next(m for m in liste["items"] if m["name"] == "Annulation — séance")
    await client.delete(
        f"{NL}/mail-templates/{modele['id_mail_templates']}", headers=bureau.entetes
    )
    pret = await preparation(client, bureau, idw, kind="cancellation")
    assert [b["code"] for b in pret["blockers"]] == ["template_missing"]
    bloque = await client.post(url, headers=bureau.entetes, json={"notice": {}})
    assert bloque.json()["error"]["code"] == "template_missing"
    assert (await lire(client, bureau, idw))["status_code"] == "scheduled"


async def test_un_message_refuse_est_dit_et_reste_a_envoyer(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await laisser_passer_le_temps(session)

    with patch(SMTP, new=smtp((REFUSE,))):
        reponse = await client.post(
            f"{WEB}/{idw}/cancel", headers=bureau.entetes, json={"notice": {}}
        )

    assert reponse.status_code == 502, reponse.text
    erreur = reponse.json()["error"]
    assert erreur["code"] == "notice_not_delivered" and "1 message(s) sur 1" in erreur["message"]
    assert (await lire(client, bureau, idw))["status_code"] == "cancelled"
    avis = (await client.get(f"{NL}/webinar-notice/{idw}", headers=bureau.entetes)).json()
    assert avis["kind"] == "cancellation"


async def test_une_panne_de_messagerie_n_est_pas_prise_pour_un_succes(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    url = f"{WEB}/{fiche['id_webinars']}"
    await laisser_passer_le_temps(session)

    with patch(SMTP, new=AsyncMock(side_effect=OSError("serveur injoignable"))):
        reponse = await client.patch(
            url,
            headers=bureau.entetes,
            json={"starts_at": (debut + timedelta(days=1)).isoformat(), "notice": {}},
        )

    assert reponse.status_code == 502, reponse.text
    assert reponse.json()["error"]["code"] == "notice_not_delivered"
    avis = await client.get(f"{NL}/webinar-notice/{fiche['id_webinars']}", headers=bureau.entetes)
    assert avis.json()["kind"] == "reschedule"


async def test_la_date_annoncee_est_celle_que_les_inscrits_connaissent(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    # Date changée sans annonce, comme lorsqu'elle est reprise de zoom.us.
    await laisser_passer_le_temps(session)
    webinaire_ = await session.get(Webinar, idw)
    assert webinaire_ is not None
    webinaire_.starts_at = debut + timedelta(days=1)
    await session.flush()

    pret = await preparation(
        client,
        bureau,
        idw,
        kind="reschedule",
        starts_at=(debut + timedelta(days=2)).isoformat(),
    )
    assert f" {debut.day} " in pret["variables"]["ancienne_date"]

    # En revenant à la date connue, on cite celle qui est sur la fiche.
    retour = await preparation(client, bureau, idw, kind="reschedule", starts_at=debut.isoformat())
    assert f" {(debut + timedelta(days=1)).day} " in retour["variables"]["ancienne_date"]


async def test_un_premier_lot_en_panne_laisse_l_annonce_a_faire(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Deux inscrits et des lots d'un seul : le second destinataire reste en attente.
    monkeypatch.setattr(envois, "DESTINATAIRES_MAX", 1)
    fiche, _ = await preparer(client, bureau, "a@exemple.fr", "b@exemple.fr")
    idw = fiche["id_webinars"]
    await laisser_passer_le_temps(session)

    with patch(SMTP, new=AsyncMock(side_effect=OSError("serveur injoignable"))):
        reponse = await client.post(
            f"{WEB}/{idw}/cancel", headers=bureau.entetes, json={"notice": {}}
        )

    assert reponse.status_code == 502, reponse.text
    [envoi] = await envois_de(session, id_webinars=idw)
    assert envoi.delivered_count == 0
    avis_ = (await client.get(f"{NL}/webinar-notice/{idw}", headers=bureau.entetes)).json()
    assert avis_["kind"] == "cancellation"


async def test_une_date_intermediaire_passee_ne_fait_pas_oublier_la_date_connue(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await laisser_passer_le_temps(session)
    webinaire_ = await session.get(Webinar, idw)
    assert webinaire_ is not None
    # Reprise sans annonce, à une date désormais passée.
    webinaire_.starts_at = datetime.now(UTC) - timedelta(days=1)
    await session.flush()

    pret = await preparation(
        client,
        bureau,
        idw,
        kind="reschedule",
        starts_at=(debut + timedelta(days=5)).isoformat(),
    )

    assert pret["required"] is True
    assert f" {debut.day} " in pret["variables"]["ancienne_date"]
    # Les inscrits l'attendent encore : l'annuler les prévient aussi.
    assert (await preparation(client, bureau, idw, kind="cancellation"))["required"] is True


async def test_un_compte_d_envoi_perdu_avant_le_depart_laisse_l_annonce_a_faire(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fiche, _ = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await laisser_passer_le_temps(session)
    reel = envois.compte_expediteur
    appels: list[int] = []

    async def archive_entre_temps(*arguments: Any) -> Any:
        appels.append(1)
        if len(appels) > 1:  # il existait à l'enregistrement, plus au départ
            raise ApiError("email_account_missing", "Compte archivé.", 409)
        return await reel(*arguments)

    monkeypatch.setattr(envois, "compte_expediteur", archive_entre_temps)

    reponse = await client.post(f"{WEB}/{idw}/cancel", headers=bureau.entetes, json={"notice": {}})

    assert reponse.status_code == 502, reponse.text
    assert reponse.json()["error"]["code"] == "notice_not_delivered"
    avis_ = (await client.get(f"{NL}/webinar-notice/{idw}", headers=bureau.entetes)).json()
    assert avis_["kind"] == "cancellation"


async def test_une_annulation_cite_la_seance_que_les_inscrits_attendent(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    idw = fiche["id_webinars"]
    await laisser_passer_le_temps(session)
    webinaire_ = await session.get(Webinar, idw)
    assert webinaire_ is not None
    # Date reprise sans annonce : les inscrits attendent toujours la première.
    reprise = debut + timedelta(days=3)
    webinaire_.starts_at = reprise
    await session.flush()

    pret = await preparation(client, bureau, idw, kind="cancellation")
    assert f" {debut.day} " in pret["variables"]["date"]
    assert pret["variables"]["heure"].startswith(f"{debut.hour} h")

    with patch(SMTP, new=(faux := smtp())):
        reponse = await client.post(
            f"{WEB}/{idw}/cancel",
            headers=bureau.entetes,
            # Une saisie ne remplace pas la date connue.
            json={"notice": {"variables": {"date": "jamais"}}},
        )

    assert reponse.status_code == 200, reponse.text
    [message] = partis(faux)
    texte = str(message["Subject"]) + str(message.get_body(preferencelist=("html",)).get_content())
    assert "jamais" not in texte
    assert f" {debut.day} " in texte and f" {reprise.day} " not in texte


async def test_une_saisie_ne_remplace_jamais_les_dates_de_la_fiche(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    # Aucune date reprise sans annonce : le message tient ses dates de la fiche.
    fiche, debut = await preparer(client, bureau, "a@exemple.fr")
    url = f"{WEB}/{fiche['id_webinars']}"
    nouveau = debut + timedelta(days=2)
    saisie = {"date": "jamais", "heure": "jamais", "fuseau": "jamais"}

    with patch(SMTP, new=(faux := smtp())):
        reporte = await client.patch(
            url,
            headers=bureau.entetes,
            json={"starts_at": nouveau.isoformat(), "notice": {"variables": saisie}},
        )
        annule = await client.post(
            f"{url}/cancel", headers=bureau.entetes, json={"notice": {"variables": saisie}}
        )

    assert (reporte.status_code, annule.status_code) == (200, 200), annule.text
    messages = partis(faux)
    assert len(messages) == 2
    for message in messages:
        texte = str(message["Subject"]) + str(
            message.get_body(preferencelist=("html",)).get_content()
        )
        assert "jamais" not in texte and f" {nouveau.day} " in texte
