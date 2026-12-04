"""Notifications, lot NT4 : chaque module livre ses avis."""

import io
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.ai_models.openrouter_client import ModeleMuetError
from app.modules.media import service as media_service
from app.modules.media.images import ImageTropGrandeError
from app.modules.newsletter import annonces, automatisation, envois
from app.modules.newsletter.models import NewsletterSend, NewsletterSendRecipient
from app.modules.notifications import service, veille
from app.modules.notifications.models import NotificationEvent
from app.modules.notifications.schemas import NotificationRead
from app.modules.social_accounts.models import SocialAccount
from tests.conftest import entete
from tests.faux_zoom import CLIENT_ID, CLIENT_SECRET, HOTE, FauxZoom
from tests.modules.generation.test_generation import APPEL, Ecran, ecran  # noqa: F401
from tests.modules.newsletter.test_lots import (
    NL,
    SMTP,
    Bureau,
    bureau,  # noqa: F401
    envois_de,
    envoyer,
    inscrire,
    smtp,
    webinaire,
)
from tests.modules.newsletter.test_newsletter import REFUSE
from tests.modules.publications.test_cycle_p2 import (  # noqa: F401
    Equipe,
    approuver,
    creer,
    equipe,
)

pytestmark = pytest.mark.asyncio

Fabrique = Callable[..., Awaitable[Any]]
Connexion = Callable[..., Awaitable[dict[str, str]]]


@pytest.fixture(autouse=True)
def reglages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les essais ne dépendent pas du `.env` du poste."""
    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", False)
    monkeypatch.setattr(get_settings(), "NEWSLETTER_SIMULATION", False)


async def recues(session: AsyncSession, id_users: int, *types: str) -> list[NotificationRead]:
    """Les notifications d'une personne, de la plus ancienne à la plus récente."""
    fiches = [lue.fiche for lue in await service._lire(session, id_users)]
    if types:
        fiches = [f for f in fiches if f.notification_type in types]
    return sorted(fiches, key=lambda f: f.id_notifications)


async def _moi(client: AsyncClient, entetes: dict[str, str]) -> int:
    return int((await client.get("/api/v1/auth/me", headers=entetes)).json()["id_users"])


# --- webinaires -------------------------------------------------------------


async def test_un_webinaire_cree_modifie_puis_annule(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,  # noqa: F811
    fabrique_utilisateur: Fabrique,
) -> None:
    collegue = await fabrique_utilisateur()
    fiche = await webinaire(client, bureau, timedelta(days=10))
    url = f"/api/v1/webinars/{fiche['id_webinars']}"

    [cree] = await recues(session, collegue.id_users)
    assert cree.notification_type == "WEBINAIRE_CREE"
    assert cree.body.startswith("Webinaire « Atelier données » créé le ")
    assert "Séance le " in cree.body and "(GMT+" in cree.body
    assert cree.action_url == f"/webinaires?fiche={fiche['id_webinars']}"

    # Le titre seul ne change ni la date ni le lien : rien à annoncer.
    await client.patch(url, headers=bureau.entetes, json={"title": "Atelier données II"})
    assert len(await recues(session, collegue.id_users)) == 1

    nouvelle = (datetime.now(UTC) + timedelta(days=12)).isoformat()
    reponse = await client.patch(url, headers=bureau.entetes, json={"starts_at": nouvelle})
    assert reponse.status_code == 200, reponse.text
    [modifie] = await recues(session, collegue.id_users, "WEBINAIRE_MODIFIE")
    assert "modifié : séance le " in modifie.body

    await client.post(f"{url}/cancel", headers=bureau.entetes, json={})
    [retire] = await recues(session, collegue.id_users, "WEBINAIRE_RETIRE")
    assert "0 publication(s) liée(s)" in retire.body
    # Déjà annoncé : l'archivage n'en refait pas un second.
    await client.delete(url, headers=bureau.entetes)
    assert len(await recues(session, collegue.id_users, "WEBINAIRE_RETIRE")) == 1


async def test_chaque_creation_zoom_ratee_previent_tout_le_monde(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Fabrique,
    connexion: Connexion,
    faux_zoom: FauxZoom,
) -> None:
    personne = await fabrique_utilisateur(
        droits=["manage_webinars", "create_zoom_meetings", "manage_zoom_accounts"]
    )
    h = entete(await connexion(personne.email))
    compte = await client.post(
        "/api/v1/zoom-accounts",
        headers=h,
        json={
            "label": "Datum",
            "host_email": HOTE,
            "external_zoom_account_id": "compte-essai",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
    )
    fiche = await client.post(
        "/api/v1/webinars",
        headers=h,
        json={
            "title": "Le RAG",
            "category_codes": ["ai_and_big_data"],
            "starts_at": (datetime.now(UTC) + timedelta(days=20)).isoformat(),
            "id_zoom_accounts": compte.json()["account"]["id_zoom_accounts"],
        },
    )
    assert fiche.status_code == 201, fiche.text
    faux_zoom.refus[("POST", f"/users/{HOTE}/meetings")] = (500, {"code": 0, "message": "panne"})
    url = f"/api/v1/webinars/{fiche.json()['id_webinars']}/schedule"

    for essai in (1, 2):
        assert (await client.post(url, headers=h)).status_code >= 400
        alertes = await recues(session, personne.id_users, "ZOOM_INJOIGNABLE")
        assert len(alertes) == essai  # D35 : une alerte à chaque essai
    assert alertes[0].body == "Création de la réunion Zoom impossible pour « Le RAG »"
    assert await recues(session, personne.id_users, "WEBINAIRE_CREE") == []


# --- comptes, droits, médias ------------------------------------------------


async def test_un_compte_raccorde_puis_retire_et_ce_qu_il_bloque(
    client: AsyncClient,
    session: AsyncSession,
    equipe: Equipe,  # noqa: F811
    fabrique_utilisateur: Fabrique,
    connexion: Connexion,
) -> None:
    admin = await fabrique_utilisateur(droits=["manage_social_accounts"])
    h = entete(await connexion(admin.email))
    ajout = await client.post(
        "/api/v1/social-accounts",
        headers=h,
        json={
            "platform_code": "facebook",
            "account_external_id": "NT4-1",
            "account_display_name": "Page NT4",
            "credential_mode": "own",
            "access_token": "jeton-d-essai-1234",
        },
    )
    assert ajout.status_code == 201, ajout.text
    [raccorde] = await recues(session, admin.id_users, "COMPTE_AJOUTE")
    assert raccorde.body == "Le compte Page NT4 (Facebook) a été raccordé"

    # Marie a une publication approuvée sur le compte Facebook de l'équipe.
    pub = await creer(client, equipe, reseaux=("facebook",))
    await approuver(client, equipe, pub["id_publications"])
    id_compte = equipe.comptes["facebook"]

    retrait = await client.post(f"/api/v1/social-accounts/{id_compte}/disconnect", headers=h)

    assert retrait.status_code == 200, retrait.text
    assert len(await recues(session, admin.id_users, "COMPTE_RETIRE")) == 1
    [bloquee] = await recues(session, equipe.marie.id_users, "PUBLICATIONS_BLOQUEES_COMPTE")
    assert bloquee.body.startswith("1 publication(s) prévue(s) sur ")
    assert bloquee.requires_action is True and bloquee.action_url == f"/reseaux/{id_compte}"
    assert await recues(session, admin.id_users, "PUBLICATIONS_BLOQUEES_COMPTE") == []


async def test_des_droits_changes_previennent_la_personne_seule(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Fabrique,
    connexion: Connexion,
) -> None:
    admin = await fabrique_utilisateur(droits=["manage_permissions"])
    marie = await fabrique_utilisateur(droits=["read_publications"])
    h = entete(await connexion(admin.email))
    url = f"/api/v1/users/{marie.id_users}/permissions"

    async def definir(*codes: str) -> None:
        reponse = await client.put(url, headers=h, json={"codes": list(codes)})
        assert reponse.status_code == 200, reponse.text

    await definir("create_publications")

    [change] = await recues(session, marie.id_users, "DROITS_MODIFIES")
    assert change.body.startswith("Vos droits ont changé : ajoutés : ")
    assert "retirés : " in change.body
    assert await recues(session, admin.id_users, "DROITS_MODIFIES") == []
    # Les mêmes droits renvoyés : rien n'a changé.
    await definir("create_publications")
    assert len(await recues(session, marie.id_users, "DROITS_MODIFIES")) == 1


async def test_un_import_refuse_previent_son_auteur(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Fabrique,
    connexion: Connexion,
) -> None:
    marie = await fabrique_utilisateur(droits=["manage_media"])
    h = entete(await connexion(marie.email))

    reponse = await client.post(
        "/api/v1/media", headers=h, files={"fichier": ("x.png", b"rien de connu", "image/png")}
    )

    assert reponse.status_code == 415, reponse.text
    [refus] = await recues(session, marie.id_users, "IMPORT_REFUSE")
    assert refus.body.startswith("Import de « ") and "refusé : " in refus.body
    assert refus.action_url == "/medias"


# --- génération --------------------------------------------------------------


async def test_propositions_pretes_puis_modele_muet(
    client: AsyncClient,
    session: AsyncSession,
    ecran: Ecran,  # noqa: F811
) -> None:
    moi = await _moi(client, ecran.entetes)
    demande = await ecran.ouvrir(platform_codes=["facebook"], subject="Cloud AWS")
    id_demande = demande["id_generation_requests"]

    reussite, _ = await ecran.textes(id_demande)

    assert reussite.status_code == 200, reussite.text
    [pretes] = await recues(session, moi, "PROPOSITIONS_PRETES")
    assert pretes.body == "3 propositions prêtes pour Facebook"

    muet = ModeleMuetError("openrouter_timeout", "Le modèle n'a pas répondu.", 504)
    with patch(APPEL, new=AsyncMock(side_effect=muet)):
        echec = await ecran.appeler("POST", f"/requests/{id_demande}/texts")

    assert echec.status_code == 504
    [rate] = await recues(session, moi, "GENERATION_ECHOUEE")
    assert rate.body == "La génération a échoué : Le modèle n'a pas répondu."
    [modele] = await recues(session, moi, "MODELE_IA_INDISPONIBLE")
    assert modele.body.endswith("ne répond plus")


# --- envois ------------------------------------------------------------------


async def test_confirmation_non_envoyee_apres_le_dernier_essai(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,  # noqa: F811
    fabrique_utilisateur: Fabrique,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    relecteur = await fabrique_utilisateur(droits=["review_publications"])
    fiche = await webinaire(client, bureau, timedelta(days=3))
    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", True)
    await inscrire(client, fiche, "aina@exemple.fr")

    with patch(SMTP, new=smtp((REFUSE,), (REFUSE,), (REFUSE,))):
        for minutes, attendu in ((0, 0), (10, 0), (60, 1), (120, 1)):
            await automatisation.traiter_les_dus(
                session, datetime.now(UTC) + timedelta(minutes=minutes)
            )
            alertes = await recues(session, relecteur.id_users, "CONFIRMATION_NON_ENVOYEE")
            assert len(alertes) == attendu, minutes  # D40 : après le dernier essai, une fois

    assert "de 1 inscrit(s)" in alertes[0].body
    assert alertes[0].action_url is not None and "/newsletter/envois?detail=" in (
        alertes[0].action_url
    )


async def test_un_rappel_depasse_et_un_envoi_a_la_main(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,  # noqa: F811
    fabrique_utilisateur: Fabrique,
) -> None:
    relecteur = await fabrique_utilisateur(droits=["review_publications"])
    fiche = await webinaire(client, bureau, timedelta(hours=2))
    await inscrire(client, fiche, "aina@exemple.fr", "bao@exemple.fr")
    await automatisation.planifier_rappels(session, datetime.now(UTC))
    [rappel] = await envois_de(session, id_webinars=fiche["id_webinars"])
    with patch(SMTP, new=smtp()):
        await envois.traiter(
            session,
            rappel.id_newsletter_sends,
            rappel.scheduled_at + timedelta(minutes=45),
        )
    [manque] = await recues(session, relecteur.id_users, "RAPPEL_NON_ENVOYE")
    assert manque.body.startswith("Rappel non envoyé à 2 inscrit(s)")

    with patch(SMTP, new=smtp()):
        reponse = await envoyer(client, bureau)
    assert reponse.status_code == 201, reponse.text
    [lot] = await recues(session, relecteur.id_users, "LOT_ENVOYE")
    assert lot.body.endswith("envoyé à 1 destinataires")
    envoi = reponse.json()["id_newsletter_sends"]
    assert lot.action_url == f"/newsletter/envois?detail={envoi}"
    assert (await client.get(f"{NL}/sends/{envoi}", headers=bureau.entetes)).status_code == 200


# --- veille ------------------------------------------------------------------


async def test_une_publication_non_validee_se_signale_une_fois(
    client: AsyncClient,
    session: AsyncSession,
    equipe: Equipe,  # noqa: F811
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))  # prévue demain
    pid = pub["id_publications"]
    echeance = datetime.fromisoformat(pub["targets"][0]["scheduled_at"])

    # Trop tôt : plus de 24 heures avant.
    await veille.passer(session, echeance - timedelta(hours=30))
    assert await recues(session, equipe.marie.id_users, "PUBLICATION_NON_VALIDEE") == []

    for _ in range(2):
        await veille.passer(session, echeance - timedelta(hours=12))

    [alerte] = await recues(session, equipe.marie.id_users, "PUBLICATION_NON_VALIDEE")
    assert "sans validation" in alerte.body and alerte.priority == "critical"
    assert re.search(r"est prévue à \d{1,2} h \d{2} le \w+ ", alerte.body), alerte.body
    await approuver(client, equipe, pid)
    [apres] = await recues(session, equipe.marie.id_users, "PUBLICATION_NON_VALIDEE")
    assert apres.is_read is True


async def test_des_donnees_qui_manquent_depuis_deux_jours(
    session: AsyncSession,
    equipe: Equipe,  # noqa: F811
    fabrique_utilisateur: Fabrique,
) -> None:
    compte = await session.get(SocialAccount, equipe.comptes["facebook"])
    assert compte is not None
    maintenant = datetime.now(UTC)
    ids = (
        await session.execute(select(SocialAccount).where(SocialAccount.id_social_accounts != 0))
    ).scalars()
    for autre in ids.all():
        autre.created_at = maintenant
    compte.created_at = maintenant - timedelta(days=3)
    await session.flush()
    personne = await fabrique_utilisateur()

    # Sans relevé automatique, l'absence de données est voulue.
    await veille.passer(session, maintenant)
    assert await recues(session, personne.id_users, "DONNEES_MANQUANTES") == []

    for _ in range(2):
        await veille.passer(session, maintenant, releves_actifs=True)

    [manque] = await recues(session, personne.id_users, "DONNEES_MANQUANTES")
    assert manque.body.startswith("Données Facebook non reçues depuis 3 jours. Compte : ")


async def test_reconnecter_le_parent_solde_les_avis_de_ses_emprunteurs(
    client: AsyncClient,
    session: AsyncSession,
    equipe: Equipe,  # noqa: F811
    fabrique_utilisateur: Fabrique,
    connexion: Connexion,
) -> None:
    admin = await fabrique_utilisateur(droits=["manage_social_accounts"])
    h = entete(await connexion(admin.email))
    parent, emprunteur = equipe.comptes["facebook"], equipe.comptes["instagram"]
    fille = await session.get(SocialAccount, emprunteur)
    assert fille is not None
    fille.credential_mode = "inherited"
    fille.id_social_accounts_parent = parent
    await session.flush()
    pub = await creer(client, equipe, reseaux=("instagram",))
    await approuver(client, equipe, pub["id_publications"])

    await client.post(f"/api/v1/social-accounts/{parent}/disconnect", headers=h)
    [bloquee] = await recues(session, equipe.marie.id_users, "PUBLICATIONS_BLOQUEES_COMPTE")
    assert bloquee.is_read is False

    reponse = await client.post(
        f"/api/v1/social-accounts/{parent}/reconnect",
        headers=h,
        json={"access_token": "nouveau-jeton-1234"},
    )

    assert reponse.status_code == 200, reponse.text
    [apres] = await recues(session, equipe.marie.id_users, "PUBLICATIONS_BLOQUEES_COMPTE")
    assert apres.is_read is True


async def test_un_envoi_encore_en_depart_n_est_pas_termine(
    session: AsyncSession, fabrique_utilisateur: Fabrique
) -> None:
    relecteur = await fabrique_utilisateur(droits=["review_publications"])
    envoi = NewsletterSend(id_newsletter_sends=None, subject="Essai", is_manual=True)
    envoi.is_registration_confirmation = False
    maintenant = datetime.now(UTC)
    remis = NewsletterSendRecipient(sent_at=maintenant, is_delivered=True, is_rejected=False)
    en_depart = NewsletterSendRecipient(
        sent_at=maintenant, is_delivered=False, is_rejected=False, sending_until=maintenant
    )

    await annonces.apres_depart(session, envoi, None, [remis, en_depart])

    assert await recues(session, relecteur.id_users, "LOT_ENVOYE") == []


async def test_une_image_trop_grande_par_adresse_previent_aussi(
    session: AsyncSession,
    stockage_de_test: Any,
    fabrique_utilisateur: Fabrique,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marie = await fabrique_utilisateur()
    monkeypatch.setattr(get_settings(), "MEDIA_MAX_PIXELS", 10)
    tampon = io.BytesIO()
    Image.new("RGB", (20, 20), "#000000").save(tampon, format="PNG")
    monkeypatch.setattr(
        media_service, "download_public_image", AsyncMock(return_value=tampon.getvalue())
    )

    with pytest.raises(ImageTropGrandeError):
        await media_service._import_image_from_url(
            session,
            stockage_de_test,
            "https://exemple.fr/grande.png",
            "grande",
            marie,
            transport=None,
            resolve=media_service.resolve_host,
        )

    [refus] = await recues(session, marie.id_users, "IMPORT_REFUSE")
    assert "grande.png" in refus.body


async def test_un_depart_abandonne_est_clos_et_l_avis_de_fin_part(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,  # noqa: F811
    fabrique_utilisateur: Fabrique,
) -> None:
    with patch(SMTP, new=smtp()):
        reponse = await envoyer(
            client,
            bureau,
            recipients=[
                {"email": "aina@exemple.fr", "display_name": "Aina"},
                {"email": "bao@exemple.fr", "display_name": "Bao"},
            ],
        )
    identifiant = reponse.json()["id_newsletter_sends"]
    relecteur = await fabrique_utilisateur(droits=["review_publications"])
    # Comme après un arrêt du serveur en plein départ : un message sans résultat.
    ligne = (
        await session.execute(
            select(NewsletterSendRecipient)
            .where(NewsletterSendRecipient.id_newsletter_sends == identifiant)
            .limit(1)
        )
    ).scalar_one()
    ligne.is_delivered = False
    ligne.sending_until = datetime.now(UTC) - timedelta(minutes=1)
    evenements = (
        await session.execute(
            select(NotificationEvent).where(NotificationEvent.id_newsletter_sends == identifiant)
        )
    ).scalars()
    for evenement in evenements.all():
        evenement.id_newsletter_sends = None  # l'avis du premier passage ne compte pas ici
    await session.flush()

    with patch(SMTP, new=(faux := smtp())):
        await automatisation.traiter_les_dus(session, datetime.now(UTC))

    assert faux.await_count == 0  # jamais renvoyé tout seul
    await session.refresh(ligne)
    assert ligne.sending_until is None
    [fin] = await recues(session, relecteur.id_users, "LOT_ENVOYE")
    assert fin.body.endswith("envoyé à 1 destinataires")
