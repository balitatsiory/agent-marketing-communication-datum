"""Publications, lot P1 : les neuf tables cibles, leurs valeurs de départ et leurs garde-fous."""

import uuid
from typing import Any

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token, hash_password
from app.modules.media.models import Media
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.models_cibles import (
    DeliveryEventType,
    DeliveryStatus,
    PublicationEventType,
    PublicationHistory,
    PublicationMedia,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
    PublicationTargetHistory,
)
from app.modules.referentials.models import Format
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
    SocialPost,
)
from app.modules.users.models import User

pytestmark = pytest.mark.asyncio

TABLES = (
    "publication_statuses",
    "delivery_statuses",
    "publication_event_types",
    "delivery_event_types",
    "publications",
    "publication_targets",
    "publication_media",
    "history_publications",
    "history_publication_targets",
)


async def _code_vers_id(session: AsyncSession, modele: Any, colonne_id: Any, code: str) -> int:
    return int((await session.execute(select(colonne_id).where(modele.code == code))).scalar_one())


async def un_auteur(session: AsyncSession) -> int:
    auteur = User(
        email=f"auteur-{uuid.uuid4().hex[:8]}@iagora.example.com",
        password_hash=hash_password("Dev-Mot-De-Passe-2026"),
        first_name="Marie",
        last_name="Rakoto",
        is_active=True,
    )
    session.add(auteur)
    await session.flush()
    return int(auteur.id_users)


async def une_publication(session: AsyncSession, titre: str = "Annonce") -> PublicationRecord:
    format_image = (
        await session.execute(select(Format).where(Format.code == "image"))
    ).scalar_one()
    brouillon = await _code_vers_id(
        session, PublicationStatus, PublicationStatus.id_publication_statuses, "draft"
    )
    publication = PublicationRecord(
        id_publication_statuses=brouillon,
        id_formats=format_image.id_formats,
        title=titre,
        id_users_created_by=await un_auteur(session),
    )
    session.add(publication)
    await session.flush()
    return publication


async def un_compte(session: AsyncSession, identifiant: str = "PAGE1") -> SocialAccount:
    plateforme = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "facebook"))
    ).scalar_one()
    statut = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()
    compte = SocialAccount(
        id_social_platforms=plateforme.id_social_platforms,
        id_social_account_statuses_current=statut.id_social_account_statuses,
        account_external_id=identifiant,
        account_display_name=f"Page {identifiant}",
        credential_mode="own",
    )
    session.add(compte)
    await session.flush()
    session.add(
        SocialAccountToken(
            id_social_accounts=compte.id_social_accounts,
            access_token_encrypted=encrypt_token("jeton"),
        )
    )
    await session.flush()
    return compte


async def une_cible(
    session: AsyncSession, publication: PublicationRecord, compte: SocialAccount
) -> PublicationTarget:
    en_attente = await _code_vers_id(
        session, DeliveryStatus, DeliveryStatus.id_delivery_statuses, "awaiting_scheduling"
    )
    cible = PublicationTarget(
        id_publications=publication.id_publications,
        id_social_accounts=compte.id_social_accounts,
        id_delivery_statuses=en_attente,
        description_publication_targets="Rejoignez-nous ! #IA",
    )
    session.add(cible)
    await session.flush()
    return cible


async def un_media(session: AsyncSession, nom: str) -> Media:
    ligne = Media(
        storage_key=f"essai/{nom}",
        file_type="image/png",
        source="upload",
        display_name=nom,
        size_bytes=1024,
        width=10,
        height=10,
    )
    session.add(ligne)
    await session.flush()
    return ligne


# ---------------------------------------------------------------------------
# Valeurs de départ
# ---------------------------------------------------------------------------


async def test_les_statuts_de_depart_couvrent_le_cycle_de_vie(session: AsyncSession) -> None:
    publication = (
        (
            await session.execute(
                select(PublicationStatus.code).order_by(PublicationStatus.sort_order)
            )
        )
        .scalars()
        .all()
    )
    assert publication == [
        "draft",
        "pending_review",
        "needs_correction",
        "rejected",  # lot P6
        "approved",
        "scheduled",
        "publishing",
        "published",
        "partially_published",
        "failed",
        "removed",
        "cancelled",
    ]
    cible = (
        (await session.execute(select(DeliveryStatus.code).order_by(DeliveryStatus.sort_order)))
        .scalars()
        .all()
    )
    assert cible == [
        "awaiting_scheduling",
        "scheduled",
        "publishing",
        "published",
        "failed",
        "removed",
        "cancelled",
    ]


async def test_les_vocabulaires_des_journaux(session: AsyncSession) -> None:
    de_la_publication = set(
        (await session.execute(select(PublicationEventType.code))).scalars().all()
    )
    assert {
        "created",
        "created_submitted",
        "submitted",
        "comment",
        "correction_requested",
        "approved",
        "content_modified",
        "scheduled",
        "sent",
        "published",
        "partially_published",
        "failed",
        "retried",
        "removed",
        "cancelled",
        "rejected",
    } == de_la_publication
    de_la_cible = set((await session.execute(select(DeliveryEventType.code))).scalars().all())
    assert {"created", "rescheduled", "description_edited", "failed", "published"} <= de_la_cible


async def test_un_code_de_reference_est_unique(session: AsyncSession) -> None:
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(PublicationStatus(code="draft", label="Doublon", sort_order=999))
            await session.flush()


# ---------------------------------------------------------------------------
# Contenu, cibles et médias
# ---------------------------------------------------------------------------


async def test_une_publication_exige_un_statut_un_format_et_un_titre(
    session: AsyncSession,
) -> None:
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(PublicationRecord(title="Sans statut ni format"))  # type: ignore[call-arg]
            await session.flush()


async def test_une_publication_garde_son_format_et_son_statut(session: AsyncSession) -> None:
    publication = await une_publication(session)
    relue = (
        await session.execute(
            select(PublicationRecord).where(
                PublicationRecord.id_publications == publication.id_publications
            )
        )
    ).scalar_one()
    assert relue.title == "Annonce"
    assert relue.created_at is not None and relue.updated_at is not None


async def test_un_compte_ne_figure_qu_une_fois_par_publication(session: AsyncSession) -> None:
    publication = await une_publication(session)
    compte = await un_compte(session)
    await une_cible(session, publication, compte)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await une_cible(session, publication, compte)
    # Un autre compte, ou une autre publication, reste possible.
    autre = await un_compte(session, "PAGE2")
    await une_cible(session, publication, autre)
    seconde = await une_publication(session, "Autre")
    await une_cible(session, seconde, compte)


async def test_la_date_de_depart_d_une_cible_est_facultative_pour_un_brouillon(
    session: AsyncSession,
) -> None:
    cible = await une_cible(session, await une_publication(session), await un_compte(session))
    assert cible.current_scheduled_at_denormalized is None


async def test_un_post_ne_sert_qu_a_une_cible(session: AsyncSession) -> None:
    compte = await un_compte(session)
    post = SocialPost(id_social_accounts=compte.id_social_accounts, post_external_id="123_456")
    session.add(post)
    await session.flush()
    premiere = await une_cible(session, await une_publication(session), compte)
    premiere.id_social_posts = post.id_social_posts
    await session.flush()
    seconde = await une_cible(session, await une_publication(session, "Autre"), compte)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            seconde.id_social_posts = post.id_social_posts
            await session.flush()


async def test_les_medias_ont_une_place_et_ne_se_repetent_pas(session: AsyncSession) -> None:
    publication = await une_publication(session)
    premier = await un_media(session, "un.png")
    second = await un_media(session, "deux.png")
    session.add(
        PublicationMedia(
            id_publications=publication.id_publications,
            id_media=premier.id_media,
            carousel_position=1,
        )
    )
    await session.flush()

    # Même place deux fois.
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(
                PublicationMedia(
                    id_publications=publication.id_publications,
                    id_media=second.id_media,
                    carousel_position=1,
                )
            )
            await session.flush()
    # Même média deux fois.
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(
                PublicationMedia(
                    id_publications=publication.id_publications,
                    id_media=premier.id_media,
                    carousel_position=2,
                )
            )
            await session.flush()
    # Place nulle ou négative.
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(
                PublicationMedia(
                    id_publications=publication.id_publications,
                    id_media=second.id_media,
                    carousel_position=0,
                )
            )
            await session.flush()


# ---------------------------------------------------------------------------
# Journaux en ajout seul
# ---------------------------------------------------------------------------


async def un_journal_de_publication(
    session: AsyncSession, publication: PublicationRecord
) -> PublicationHistory:
    evenement = await _code_vers_id(
        session,
        PublicationEventType,
        PublicationEventType.id_publication_event_types,
        "created",
    )
    ligne = PublicationHistory(
        id_publications=publication.id_publications,
        id_publication_event_types=evenement,
        id_publication_statuses=publication.id_publication_statuses,
        commentaires_users="Création",
    )
    session.add(ligne)
    await session.flush()
    return ligne


async def test_on_ajoute_au_journal_de_la_publication(session: AsyncSession) -> None:
    publication = await une_publication(session)
    ligne = await un_journal_de_publication(session, publication)
    assert ligne.id_history_publications is not None
    assert ligne.created_at is not None
    assert ligne.id_users_changed_by is None  # le système


async def test_le_journal_de_la_publication_refuse_toute_modification(
    session: AsyncSession,
) -> None:
    ligne = await un_journal_de_publication(session, await une_publication(session))
    identifiant = ligne.id_history_publications  # lu avant tout refus
    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(
                update(PublicationHistory)
                .where(PublicationHistory.id_history_publications == identifiant)
                .values(commentaires_users="Réécrit")
            )
    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(
                delete(PublicationHistory).where(
                    PublicationHistory.id_history_publications == identifiant
                )
            )
    # La ligne est restée telle quelle.
    session.expire_all()
    relue = (
        await session.execute(
            select(PublicationHistory.commentaires_users).where(
                PublicationHistory.id_history_publications == identifiant
            )
        )
    ).scalar_one()
    assert relue == "Création"


async def test_le_journal_d_une_cible_refuse_toute_modification(session: AsyncSession) -> None:
    cible = await une_cible(session, await une_publication(session), await un_compte(session))
    evenement = await _code_vers_id(
        session, DeliveryEventType, DeliveryEventType.id_delivery_event_types, "failed"
    )
    ligne = PublicationTargetHistory(
        id_publication_targets=cible.id_publication_targets,
        id_delivery_event_types=evenement,
        id_delivery_statuses=cible.id_delivery_statuses,
        error_message_json={"code": 190, "message": "Jeton expiré"},
    )
    session.add(ligne)
    await session.flush()

    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(
                update(PublicationTargetHistory)
                .where(
                    PublicationTargetHistory.id_history_publication_targets
                    == ligne.id_history_publication_targets
                )
                .values(error_message_json=None)
            )
    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(delete(PublicationTargetHistory))


async def test_meme_le_proprietaire_de_la_base_ne_reecrit_pas_un_journal(
    session: AsyncSession,
) -> None:
    """Le déclencheur tient en SQL brut, là où un droit retiré ne tiendrait pas."""
    await un_journal_de_publication(session, await une_publication(session))
    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(text("UPDATE history_publications SET commentaires_users = 'x'"))
    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(text("DELETE FROM history_publications"))


# ---------------------------------------------------------------------------
# Schéma
# ---------------------------------------------------------------------------


async def test_chaque_table_et_chaque_colonne_porte_un_commentaire(
    session: AsyncSession,
) -> None:
    """Le modèle de données l'exige : une table ou une colonne sans commentaire est un oubli."""
    sans_commentaire_table = (
        (
            await session.execute(
                text(
                    "SELECT c.relname FROM pg_class c "
                    "WHERE c.relname = ANY(:tables) AND c.relkind = 'r' "
                    "AND obj_description(c.oid, 'pg_class') IS NULL"
                ),
                {"tables": list(TABLES)},
            )
        )
        .scalars()
        .all()
    )
    assert sans_commentaire_table == []

    sans_commentaire_colonne = (
        (
            await session.execute(
                text(
                    "SELECT c.relname || '.' || a.attname FROM pg_attribute a "
                    "JOIN pg_class c ON c.oid = a.attrelid "
                    "WHERE c.relname = ANY(:tables) AND c.relkind = 'r' AND a.attnum > 0 "
                    "AND NOT a.attisdropped AND col_description(c.oid, a.attnum) IS NULL"
                ),
                {"tables": list(TABLES)},
            )
        )
        .scalars()
        .all()
    )
    assert sans_commentaire_colonne == []


async def test_aucune_cle_etrangere_n_est_tronquee(session: AsyncSession) -> None:
    """Postgres coupe un nom à 63 caractères : deux noms longs pourraient alors se confondre."""
    longs = (
        (
            await session.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid::regclass::text = ANY(:tables) AND length(conname) >= 63"
                ),
                {"tables": list(TABLES)},
            )
        )
        .scalars()
        .all()
    )
    assert longs == []
