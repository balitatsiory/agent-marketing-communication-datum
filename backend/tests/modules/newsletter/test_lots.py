"""Newsletters, lots N1 à N3 : versions, programmation, rappels, relances et confirmations."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ConflictError
from app.modules.newsletter import automatisation, envois
from app.modules.newsletter.constants import MANAGE_MAIL_TEMPLATES, SEND_NEWSLETTERS
from app.modules.newsletter.models import NewsletterSend, NewsletterSendRecipient
from app.modules.users.models import User
from app.modules.webinars.models import Webinar, WebinarRegistration
from tests.conftest import entete
from tests.modules.newsletter.test_newsletter import (
    ACCEPTE,
    REFUSE,
    VALEURS_REELLES,
    compte_d_envoi,
)

pytestmark = pytest.mark.asyncio

NL = "/api/v1/newsletter"
SMTP = "app.modules.email_accounts.smtp_client.send_messages"


@dataclass
class Bureau:
    entetes: dict[str, str]
    compte: int
    modeles: dict[str, int]


@pytest.fixture(autouse=True)
def reglages_par_defaut(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les essais ne dépendent pas du `.env` du poste : chacun active ce qu'il éprouve."""
    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", False)
    monkeypatch.setattr(get_settings(), "NEWSLETTER_SIMULATION", False)


@pytest.fixture
async def bureau(client: AsyncClient, fabrique_utilisateur: Any, connexion: Any) -> Bureau:
    personne = await fabrique_utilisateur(
        droits=[
            MANAGE_MAIL_TEMPLATES,
            SEND_NEWSLETTERS,
            "manage_email_accounts",
            "manage_webinars",
        ]
    )
    jetons = await connexion(personne.email)
    compte = await compte_d_envoi(client, jetons)
    reponse = await client.post(f"{NL}/mail-templates/install-standards", headers=entete(jetons))
    modeles = {m["category_code"]: m["id_mail_templates"] for m in reponse.json()}
    return Bureau(entete(jetons), compte, modeles)


def smtp(*resultats: Any) -> AsyncMock:
    """Un faux serveur : tout est accepté, sauf si des résultats sont donnés."""
    if resultats:
        return AsyncMock(side_effect=[list(r) for r in resultats])
    return AsyncMock(side_effect=lambda _, messages: [ACCEPTE] * len(messages))


def partis(faux: AsyncMock) -> list[Any]:
    return [message for appel in faux.await_args_list for message in appel.args[1]]


async def envoyer(client: AsyncClient, bureau: Bureau, **champs: Any) -> Any:
    corps: dict[str, Any] = {
        "id_mail_templates": bureau.modeles["registration_confirmation"],
        "id_email_accounts": bureau.compte,
        "recipients": [{"email": "aina@exemple.fr", "display_name": "Aina"}],
        "variables": VALEURS_REELLES,
    }
    corps.update(champs)
    return await client.post(f"{NL}/sends", headers=bureau.entetes, json=corps)


async def webinaire(
    client: AsyncClient, bureau: Bureau, dans: timedelta, **champs: Any
) -> dict[str, Any]:
    """Un webinaire programmé, au lien fourni et au formulaire IAGORA."""
    fiche = await client.post(
        "/api/v1/webinars",
        headers=bureau.entetes,
        json={
            "title": "Atelier données",
            "category_codes": ["ai_and_big_data"],
            "starts_at": (datetime.now(UTC) + dans).isoformat(),
            "duration_minutes": 60,
            "link_mode": "manual",
            "join_url": "https://visio.example.com/salle",
            "registration_mode": "iagora_form",
            **champs,
        },
    )
    assert fiche.status_code == 201, fiche.text
    valide = await client.post(
        f"/api/v1/webinars/{fiche.json()['id_webinars']}/schedule", headers=bureau.entetes
    )
    assert valide.status_code == 200, valide.text
    return dict(valide.json())


async def inscrire(client: AsyncClient, fiche: dict[str, Any], *adresses: str) -> None:
    for adresse in adresses:
        reponse = await client.post(
            f"/api/v1/public/registration-pages/{fiche['form_slug']}/registrations",
            json={"email": adresse, "first_name": "Aina", "last_name": "Ra"},
        )
        assert reponse.status_code == 201, reponse.text


async def envois_de(session: AsyncSession, **filtres: Any) -> list[NewsletterSend]:
    requete = select(NewsletterSend).order_by(NewsletterSend.scheduled_at)
    for nom, valeur in filtres.items():
        requete = requete.where(getattr(NewsletterSend, nom) == valeur)
    lignes = await session.execute(requete.execution_options(populate_existing=True))
    return list(lignes.scalars())


async def statut(client: AsyncClient, bureau: Bureau, identifiant: int) -> dict[str, Any]:
    reponse = await client.get(f"{NL}/sends/{identifiant}", headers=bureau.entetes)
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


# --- N1 : versions et langues -----------------------------------------------


async def test_modifier_ne_change_rien_tant_que_la_version_n_est_pas_en_service(
    client: AsyncClient, bureau: Bureau
) -> None:
    modele = bureau.modeles["registration_confirmation"]
    adresse = f"{NL}/mail-templates/{modele}"
    modifie = await client.patch(
        adresse, headers=bureau.entetes, json={"subject": "Nouvel objet {{titre_webinaire}}"}
    )
    assert modifie.status_code == 200, modifie.text
    assert (modifie.json()["latest_version"], modifie.json()["in_service_version"]) == (2, 1)
    assert modifie.json()["subject"] == "Nouvel objet {{titre_webinaire}}"

    with patch(SMTP, new=(faux := smtp())):
        avant = await envoyer(client, bureau)
    assert avant.status_code == 201, avant.text
    assert partis(faux)[0]["Subject"].startswith("Votre inscription")
    assert avant.json()["template_version"] == "v1"

    active = await client.post(f"{adresse}/versions/2/activate", headers=bureau.entetes)
    assert active.json()["in_service_version"] == 2
    with patch(SMTP, new=(faux := smtp())):
        apres = await envoyer(client, bureau)
    assert partis(faux)[0]["Subject"] == "Nouvel objet Piloter sa donnée"
    assert apres.json()["template_version"] == "v2"

    versions = (await client.get(f"{adresse}/versions", headers=bureau.entetes)).json()
    assert [(v["version_number"], v["is_in_service"]) for v in versions] == [(2, True), (1, False)]


async def test_une_langue_s_ajoute_sans_toucher_au_francais(
    client: AsyncClient, bureau: Bureau
) -> None:
    modele = bureau.modeles["registration_confirmation"]
    adresse = f"{NL}/mail-templates/{modele}"
    incomplet = await client.patch(
        adresse, headers=bureau.entetes, json={"language_code": "en", "subject": "Registered"}
    )
    assert incomplet.status_code == 422
    ajout = await client.patch(
        adresse,
        headers=bureau.entetes,
        json={"language_code": "en", "subject": "Registered", "body_html": "<p>Hello</p>"},
    )
    assert ajout.status_code == 200, ajout.text
    assert ajout.json()["languages"] == ["en", "fr"]
    francais = (await client.get(adresse, headers=bureau.entetes)).json()
    assert francais["subject"].startswith("Votre inscription")
    anglais = (await client.get(f"{adresse}?language=en", headers=bureau.entetes)).json()
    assert anglais["subject"] == "Registered"


async def test_une_version_ne_se_reecrit_pas(session: AsyncSession, bureau: Bureau) -> None:
    for requete in (
        "UPDATE mail_template_version_texts SET subject = 'x'",
        "UPDATE mail_template_versions SET change_note = 'x'",
    ):
        with pytest.raises(DBAPIError):
            async with session.begin_nested():
                await session.execute(text(requete))


# --- N2 : programmation, annulation, rappels, simulation ---------------------


async def test_un_envoi_programme_part_a_son_heure(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    quand = datetime.now(UTC) + timedelta(hours=2)
    with patch(SMTP, new=(faux := smtp())):
        passe = await envoyer(client, bureau, scheduled_at="2020-01-01T10:00:00Z")
        assert passe.status_code == 422
        prevu = await envoyer(client, bureau, scheduled_at=quand.isoformat())
        assert prevu.status_code == 201, prevu.text
        assert prevu.json()["status_code"] == "scheduled"
        await automatisation.passer(session, datetime.now(UTC))
        assert faux.await_count == 0
        await automatisation.passer(session, quand + timedelta(minutes=1))
        assert faux.await_count == 1
        await automatisation.passer(session, quand + timedelta(minutes=5))
        assert faux.await_count == 1  # jamais deux fois
    fiche = await statut(client, bureau, prevu.json()["id_newsletter_sends"])
    assert fiche["status_code"] == "sent"
    assert [h["status_code"] for h in fiche["history"]] == ["scheduled", "in_progress", "sent"]


async def test_un_envoi_programme_s_annule_avant_son_heure(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    quand = datetime.now(UTC) + timedelta(hours=2)
    with patch(SMTP, new=(faux := smtp())):
        prevu = await envoyer(client, bureau, scheduled_at=quand.isoformat())
        identifiant = prevu.json()["id_newsletter_sends"]
        annule = await client.post(
            f"{NL}/sends/{identifiant}/cancel",
            headers=bureau.entetes,
            json={"comment": "Erreur de date"},
        )
        assert annule.status_code == 200, annule.text
        assert annule.json()["status_code"] == "cancelled"
        assert annule.json()["history"][-1]["comment"] == "Erreur de date"
        await automatisation.passer(session, quand + timedelta(minutes=1))
        assert faux.await_count == 0
    encore = await client.post(f"{NL}/sends/{identifiant}/cancel", headers=bureau.entetes, json={})
    assert encore.status_code == 409


async def test_les_rappels_suivent_la_seance(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche = await webinaire(client, bureau, timedelta(days=3))
    await inscrire(client, fiche, "aina@exemple.fr", "bao@exemple.fr")
    maintenant = datetime.now(UTC)

    await automatisation.planifier_rappels(session, maintenant)
    await automatisation.planifier_rappels(session, maintenant)
    prevus = await envois_de(session, id_webinars=fiche["id_webinars"])
    debut = datetime.fromisoformat(fiche["starts_at"])
    assert [debut - e.scheduled_at for e in prevus] == [
        timedelta(minutes=1440),
        timedelta(minutes=60),
    ]

    # La veille est annulée à la main : elle n'est pas recréée.
    veille, heure = (e.id_newsletter_sends for e in prevus)
    await client.post(f"{NL}/sends/{veille}/cancel", headers=bureau.entetes, json={})
    await automatisation.planifier_rappels(session, maintenant)
    assert len(await envois_de(session, id_webinars=fiche["id_webinars"])) == 2

    # Report : le rappel encore prévu suit ; la veille, annulée pour l'ancienne date, revient.
    nouveau = debut + timedelta(days=1)
    with patch(SMTP, new=smtp()):
        reporte = await client.patch(
            f"/api/v1/webinars/{fiche['id_webinars']}",
            headers=bureau.entetes,
            json={"starts_at": nouveau.isoformat(), "notice": {}},
        )
    assert reporte.status_code == 200, reporte.text
    await automatisation.planifier_rappels(session, maintenant)
    apres = {e.id_newsletter_sends: e for e in await envois_de(session)}
    assert apres[heure].scheduled_at == nouveau - timedelta(minutes=60)
    assert len(apres) == 4  # les trois rappels, et l'annonce du report

    # À son heure, le rappel part aux inscrits, avec le mot du délai.
    with patch(SMTP, new=(faux := smtp())):
        await automatisation.passer(session, nouveau - timedelta(minutes=59))
    messages = partis(faux)
    assert [m["To"].addresses[0].addr_spec for m in messages] == [
        "aina@exemple.fr",
        "bao@exemple.fr",
    ]
    assert messages[0]["Subject"].startswith("Dans une heure")

    # Le webinaire annulé, plus aucun rappel ne reste prévu.
    with patch(SMTP, new=smtp()):
        annule = await client.post(
            f"/api/v1/webinars/{fiche['id_webinars']}/cancel",
            headers=bureau.entetes,
            json={"notice": {}},
        )
    assert annule.status_code == 200, annule.text
    await automatisation.planifier_rappels(session, maintenant)
    restants = [
        await statut(client, bureau, e.id_newsletter_sends) for e in await envois_de(session)
    ]
    assert not [r for r in restants if r["status_code"] == "scheduled"]


async def test_un_rappel_dont_l_heure_est_passee_n_est_pas_envoye(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche = await webinaire(client, bureau, timedelta(hours=2))
    await inscrire(client, fiche, "aina@exemple.fr")
    await automatisation.planifier_rappels(session, datetime.now(UTC))
    prevus = await envois_de(session, id_webinars=fiche["id_webinars"])
    assert len(prevus) == 1  # la veille est déjà passée

    # Serveur arrêté pendant l'heure du rappel : il est annulé, pas envoyé en retard.
    with patch(SMTP, new=(faux := smtp())):
        await envois.traiter(
            session,
            prevus[0].id_newsletter_sends,
            prevus[0].scheduled_at + timedelta(minutes=45),
        )
    assert faux.await_count == 0
    fiche_envoi = await statut(client, bureau, prevus[0].id_newsletter_sends)
    assert fiche_envoi["status_code"] == "cancelled"


async def test_la_simulation_ecrit_les_messages_sans_rien_envoyer(
    client: AsyncClient,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(get_settings(), "NEWSLETTER_SIMULATION", True)
    monkeypatch.setattr(get_settings(), "NEWSLETTER_SIMULATION_DIR", str(tmp_path))
    with patch(SMTP, new=(faux := smtp())):
        reponse = await envoyer(client, bureau)
    assert reponse.json()["status_code"] == "sent", reponse.text
    assert faux.await_count == 0
    [fichier] = tmp_path.glob("*.eml")
    assert "aina" not in fichier.name
    assert b"aina@exemple.fr" in fichier.read_bytes()
    reglages = (await client.get(f"{NL}/settings", headers=bureau.entetes)).json()
    assert reglages["simulation"] is True and reglages["automatic_sending"] is False


# --- N3 : essais, relance, confirmation -------------------------------------


async def test_la_relance_ne_renvoie_qu_aux_echecs(client: AsyncClient, bureau: Bureau) -> None:
    destinataires = [
        {"email": "aina@exemple.fr", "display_name": "Aina"},
        {"email": "bao@exemple.fr", "display_name": "Bao"},
    ]
    with patch(SMTP, new=smtp((ACCEPTE, REFUSE))):
        partiel = await envoyer(client, bureau, recipients=destinataires)
    fiche = partiel.json()
    assert fiche["status_code"] == "partial" and fiche["can_retry"] is True
    echec = next(r for r in fiche["recipients"] if not r["is_delivered"])
    assert (echec["attempts"], echec["retry_after"]) == (1, None)

    with patch(SMTP, new=(faux := smtp())):
        relance = await client.post(
            f"{NL}/sends/{fiche['id_newsletter_sends']}/retry", headers=bureau.entetes
        )
    assert relance.status_code == 200, relance.text
    assert [m["To"].addresses[0].addr_spec for m in partis(faux)] == ["bao@exemple.fr"]
    assert relance.json()["status_code"] == "sent"
    assert {r["email"]: r["attempts"] for r in relance.json()["recipients"]} == {
        "aina@exemple.fr": 1,
        "bao@exemple.fr": 2,
    }


async def test_les_nouveaux_essais_sont_automatiques_et_limites(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", True)
    with patch(SMTP, new=(faux := smtp((REFUSE,), (REFUSE,), (REFUSE,)))):
        reponse = await envoyer(client, bureau)
        identifiant = reponse.json()["id_newsletter_sends"]
        for minutes in (6, 40, 120):
            await automatisation.traiter_les_dus(
                session, datetime.now(UTC) + timedelta(minutes=minutes)
            )
    assert faux.await_count == 3
    ligne = (await statut(client, bureau, identifiant))["recipients"][0]
    assert (ligne["attempts"], ligne["is_rejected"], ligne["retry_after"]) == (3, True, None)


async def test_la_confirmation_part_avec_le_lien_et_seulement_si_activee(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fiche = await webinaire(client, bureau, timedelta(days=3))
    await inscrire(client, fiche, "avant@exemple.fr")
    assert await envois_de(session, is_registration_confirmation=True) == []

    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", True)
    await inscrire(client, fiche, "aina@exemple.fr", "bao@exemple.fr")
    [lot] = await envois_de(session, is_registration_confirmation=True)
    assert lot.id_mail_template_versions is not None  # version figée à la création

    with patch(SMTP, new=(faux := smtp())):
        await automatisation.traiter_les_dus(session, datetime.now(UTC))
    messages = partis(faux)
    assert [m["To"].addresses[0].addr_spec for m in messages] == [
        "aina@exemple.fr",
        "bao@exemple.fr",
    ]
    assert "https://visio.example.com/salle" in messages[0].get_body(("html",)).get_content()
    ouvert = await statut(client, bureau, lot.id_newsletter_sends)
    assert ouvert["status_code"] == "in_progress" and ouvert["can_cancel"] is False

    # Au début de la séance, le lot se ferme.
    debut = datetime.fromisoformat(fiche["starts_at"])
    with patch(SMTP, new=smtp()):
        await automatisation.traiter_les_dus(session, debut + timedelta(minutes=1))
    assert (await statut(client, bureau, lot.id_newsletter_sends))["status_code"] == "sent"

    # L'effacement d'un inscrit efface aussi sa trace dans les envois.
    inscription = (
        await session.execute(
            select(WebinarRegistration).where(WebinarRegistration.email == "aina@exemple.fr")
        )
    ).scalar_one()
    efface = await client.delete(
        f"/api/v1/webinars/{fiche['id_webinars']}/registrations/"
        f"{inscription.id_webinar_registrations}",
        headers=bureau.entetes,
    )
    assert efface.status_code in (200, 204), efface.text
    adresses = (await session.execute(select(NewsletterSendRecipient.email))).scalars().all()
    assert "aina@exemple.fr" not in adresses and "bao@exemple.fr" in adresses


async def test_zoom_confirme_ou_non(session: AsyncSession) -> None:
    fiche = Webinar(zoom_snapshot_json={"settings": {"registrants_email_notification": True}})
    inscrit = WebinarRegistration(external_zoom_registrant_id="abc")
    assert automatisation.zoom_confirme(fiche, inscrit)
    fiche.zoom_snapshot_json = {"settings": {"registrants_email_notification": False}}
    assert not automatisation.zoom_confirme(fiche, inscrit)
    fiche.zoom_snapshot_json = None
    fiche.meeting_settings_json = {"email_notification": True}
    assert automatisation.zoom_confirme(fiche, inscrit)
    # Inscription refusée par Zoom : Zoom n'enverra rien.
    inscrit.external_zoom_registrant_id = None
    assert not automatisation.zoom_confirme(fiche, inscrit)


# --- remarques de relecture (PR 61) -----------------------------------------


async def _utilisateur(session: AsyncSession) -> User:
    return (await session.execute(select(User).order_by(User.id_users.desc()))).scalars().first()


async def test_une_relance_pendant_le_depart_ne_double_rien(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    quand = datetime.now(UTC) + timedelta(hours=1)
    prevu = await envoyer(client, bureau, scheduled_at=quand.isoformat())
    identifiant = prevu.json()["id_newsletter_sends"]
    par = await _utilisateur(session)
    refus: list[str] = []

    async def serveur(_: Any, messages: list[Any]) -> list[Any]:
        # Pendant que le serveur d'envoi travaille, quelqu'un clique « Relancer ».
        try:
            await envois.relancer(session, identifiant, par)
        except ConflictError as erreur:
            refus.append(erreur.message)
        return [ACCEPTE] * len(messages)

    with patch(SMTP, new=(faux := AsyncMock(side_effect=serveur))):
        await envois.traiter(session, identifiant, quand + timedelta(minutes=1))
    assert faux.await_count == 1
    assert refus and "en cours" in refus[0]


async def test_un_resultat_tardif_ne_defait_pas_l_annulation(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", True)
    quand = datetime.now(UTC) + timedelta(hours=1)
    prevu = await envoyer(client, bureau, scheduled_at=quand.isoformat())
    identifiant = prevu.json()["id_newsletter_sends"]
    par = await _utilisateur(session)

    async def serveur(_: Any, messages: list[Any]) -> list[Any]:
        await envois.annuler(session, identifiant, par, "Trop tard")
        return [REFUSE] * len(messages)

    with patch(SMTP, new=(faux := AsyncMock(side_effect=serveur))):
        await envois.traiter(session, identifiant, quand + timedelta(minutes=1))
        await automatisation.traiter_les_dus(session, quand + timedelta(hours=3))
    assert faux.await_count == 1
    fiche = await statut(client, bureau, identifiant)
    assert fiche["status_code"] == "cancelled"
    assert fiche["recipients"][0]["retry_after"] is None
    assert fiche["recipients"][0]["sending_until"] is None


async def test_une_langue_desactivee_n_empeche_pas_de_modifier_le_francais(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    adresse = f"{NL}/mail-templates/{bureau.modeles['registration_confirmation']}"
    await client.patch(
        adresse,
        headers=bureau.entetes,
        json={"language_code": "en", "subject": "Registered", "body_html": "<p>Hi</p>"},
    )
    await session.execute(text("UPDATE languages SET is_enabled = false WHERE code = 'en'"))
    modifie = await client.patch(adresse, headers=bureau.entetes, json={"subject": "Bonjour"})
    assert modifie.status_code == 200, modifie.text
    assert modifie.json()["languages"] == ["en", "fr"]


async def test_la_liste_suit_la_version_affichee(client: AsyncClient, bureau: Bureau) -> None:
    modele = bureau.modeles["registration_confirmation"]
    adresse = f"{NL}/mail-templates"
    avant = (await client.get(f"{adresse}/{modele}", headers=bureau.entetes)).json()
    assert avant["uses_first_name"] is True
    apres = await client.patch(
        f"{adresse}/{modele}",
        headers=bureau.entetes,
        json={"subject": "Objet tout neuf", "body_html": "<p>Sans prénom</p>"},
    )
    # La version en service salue encore par le prénom, pas le brouillon.
    assert apres.json()["uses_first_name"] is True

    async def trouves(**parametres: str) -> list[int]:
        reponse = await client.get(adresse, headers=bureau.entetes, params=parametres)
        return [m["id_mail_templates"] for m in reponse.json()["items"]]

    assert modele in await trouves(search="tout neuf")
    assert modele not in await trouves(search="est confirmée")
    assert await trouves(status="publshed") == []


async def test_la_liste_se_limite_aux_envois_d_un_webinaire(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    premier = await webinaire(client, bureau, timedelta(days=3))
    second = await webinaire(client, bureau, timedelta(days=4))
    demain = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    for fiche in (premier, second):
        reponse = await envoyer(
            client, bureau, id_webinars=fiche["id_webinars"], scheduled_at=demain
        )
        assert reponse.status_code == 201, reponse.text
    # Un envoi sans webinaire ne se rattache à aucune fiche.
    with patch(SMTP, smtp()):
        assert (await envoyer(client, bureau)).status_code == 201

    liste = (
        await client.get(
            f"{NL}/sends", headers=bureau.entetes, params={"id_webinars": premier["id_webinars"]}
        )
    ).json()

    assert liste["total"] == 1
    assert [e["id_webinars"] for e in liste["items"]] == [premier["id_webinars"]]
    assert liste["items"][0]["status_code"] == "scheduled"
    assert (await client.get(f"{NL}/sends", headers=bureau.entetes)).json()["total"] == 3
