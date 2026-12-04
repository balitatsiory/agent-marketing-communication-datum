"""Règles métier du module Génération de contenu.

Tout ce que fait l'écran « Générer une publication » est écrit ici, au fil des
étapes : le brief, chaque appel au modèle, les textes proposés, les visuels. La
demande peut ainsi être reprise, relue dans l'historique et facturée.

Les appels au modèle passent par `ai_models.service`, qui compose les prompts ;
ce module décide quoi envoyer à partir du brief et range ce qui revient.
"""

import asyncio
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, distinct, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, ConflictError, NotFoundError
from app.core.pagination import Page, PageParams
from app.core.storage import Stockage
from app.modules.ai_models import service as ai_service
from app.modules.ai_models.schemas import (
    PublicationTextGenerationRequest,
    PublicationVisualGenerationRequest,
)
from app.modules.generation.constants import (
    DEFAULT_ASPECT_RATIO,
    OBJECT_TYPE_PUBLICATION,
    REQUEST_STATUS_COMPLETED,
    REQUEST_STATUS_IN_PROGRESS,
    REVIEW_PUBLICATIONS,
    RUN_KIND_TEXT,
    RUN_KIND_VISUAL,
    RUN_STATUS_DONE,
    RUN_STATUS_FAILED,
    RUN_STATUS_RUNNING,
    VISUAL_ORIGIN_AI,
    VISUAL_ORIGIN_IMPORTED,
)
from app.modules.generation.models import (
    GenerationObjectType,
    GenerationProposal,
    GenerationRequest,
    GenerationRun,
    GenerationVisual,
    RequestMediaReference,
    RequestPlatform,
    RunStatus,
    TextAngle,
    Tone,
)
from app.modules.generation.schemas import (
    AngleRead,
    GenerationOptionsRead,
    GenerationRequestCreate,
    GenerationRequestRead,
    GenerationRequestSummaryRead,
    GenerationRequestUpdate,
    LanguageChoiceRead,
    PlatformChoiceRead,
    ProposalRead,
    ProposalUpdate,
    PublicationFromRequestInput,
    PublicationTypeChoiceRead,
    RunDetailRead,
    RunRead,
    ToneRead,
    VisualGenerationInput,
    VisualPreviewRead,
    VisualRead,
    WebinarChoiceRead,
)
from app.modules.media.models import Media, MediaReference
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import (
    GENERATION_ECHOUEE,
    MODELE_IA_INDISPONIBLE,
    PROPOSITIONS_PRETES,
)
from app.modules.platforms import service as platforms_service
from app.modules.platforms.models import SocialPlatform
from app.modules.publications import cycle_service
from app.modules.publications.cycle_schemas import (
    MAX_CIBLES,
    CibleCreate,
    PublicationCycleCreate,
)
from app.modules.referentials import service as referentials_service
from app.modules.social_accounts.models import SocialAccount, SocialAccountStatus
from app.modules.users.deps import codes_de
from app.modules.users.models import User
from app.modules.webinars.models import Webinar

logger = logging.getLogger(__name__)

_MOIS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _nom(utilisateur: User | None) -> str | None:
    if utilisateur is None:
        return None
    return f"{utilisateur.first_name} {utilisateur.last_name}".strip() or utilisateur.email


def _date_en_francais(quand: datetime) -> str:
    """« mardi 12 janvier 2027 à 18h30 » ; l'heure est omise si elle vaut minuit.

    L'heure est celle saisie à l'écran : elle est enregistrée telle quelle, sans
    conversion de fuseau.
    """
    texte = f"{_JOURS[quand.weekday()]} {quand.day} {_MOIS[quand.month - 1]} {quand.year}"
    if quand.hour or quand.minute:
        texte += f" à {quand.hour}h{quand.minute:02d}"
    return texte


# ---------------------------------------------------------------------------
# Listes de choix
# ---------------------------------------------------------------------------


async def obtenir_options(session: AsyncSession) -> GenerationOptionsRead:
    """Tons, angles, langues, types de publication, réseaux et webinaires proposés."""
    tons = (
        (
            await session.execute(
                select(Tone).where(Tone.is_enabled.is_(True)).order_by(Tone.sort_order)
            )
        )
        .scalars()
        .all()
    )
    angles = (
        (
            await session.execute(
                select(TextAngle)
                .where(TextAngle.is_enabled.is_(True))
                .order_by(TextAngle.sort_order)
            )
        )
        .scalars()
        .all()
    )
    langues = [la for la in await referentials_service.list_languages(session) if la.is_enabled]
    types = [t for t in await referentials_service.list_publication_types(session) if t.is_enabled]

    plateformes = [p for p in await platforms_service.list_platforms(session) if p.is_enabled]
    comptes = (
        await session.execute(
            select(SocialAccount.id_social_platforms, SocialAccount.account_display_name)
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(SocialAccount.deleted_at.is_(None), SocialAccountStatus.code != "disconnected")
            .order_by(SocialAccount.id_social_accounts)
        )
    ).all()
    noms_par_reseau: dict[int, list[str]] = {}
    for id_reseau, nom in comptes:
        noms_par_reseau.setdefault(id_reseau, []).append(nom)

    webinaires = (
        (
            await session.execute(
                select(Webinar)
                .where(Webinar.deleted_at.is_(None))
                .order_by(Webinar.starts_at.desc())
            )
        )
        .scalars()
        .all()
    )

    return GenerationOptionsRead(
        tones=[ToneRead(id_tones=t.id_tones, code=t.code, label=t.label) for t in tons],
        angles=[
            AngleRead(
                id_generation_text_angles=a.id_generation_text_angles, code=a.code, label=a.label
            )
            for a in angles
        ],
        languages=[
            LanguageChoiceRead(id_languages=la.id_languages, code=la.code, label=la.label)
            for la in langues
        ],
        publication_types=[
            PublicationTypeChoiceRead(
                id_publication_types=t.id_publication_types,
                code=t.code,
                label=t.label,
                description=t.description,
                requires_event_dates=t.requires_event_dates,
                requires_registration_url=t.requires_registration_url,
            )
            for t in types
        ],
        platforms=[
            PlatformChoiceRead(
                code=p.code,
                label=p.label,
                account_names=noms_par_reseau.get(p.id_social_platforms, []),
            )
            for p in plateformes
        ],
        webinars=[
            WebinarChoiceRead(
                id_webinars=w.id_webinars,
                title=w.title,
                starts_at=w.starts_at,
                registration_url=w.registration_url,
            )
            for w in webinaires[:200]
        ],
    )


# ---------------------------------------------------------------------------
# Accès aux demandes
# ---------------------------------------------------------------------------


async def _peut_lire_toutes(session: AsyncSession, utilisateur: User) -> bool:
    return REVIEW_PUBLICATIONS in await codes_de(session, utilisateur.id_users)


async def _demande(
    session: AsyncSession, id_demande: int, utilisateur: User, *, ecriture: bool = False
) -> GenerationRequest:
    """La demande, si l'utilisateur peut la lire (ou la modifier : son auteur seulement)."""
    demande = (
        await session.execute(
            select(GenerationRequest).where(
                GenerationRequest.id_generation_requests == id_demande,
                GenerationRequest.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if demande is None:
        raise NotFoundError("Génération introuvable.")
    est_auteur = demande.id_users_created_by == utilisateur.id_users
    if not est_auteur and (ecriture or not await _peut_lire_toutes(session, utilisateur)):
        raise NotFoundError("Génération introuvable.")
    if ecriture and demande.status == REQUEST_STATUS_COMPLETED:
        raise ConflictError(
            "Cette génération est terminée : sa publication est créée. Lancez-en une nouvelle."
        )
    return demande


async def _plateformes_de(session: AsyncSession, id_demande: int) -> list[str]:
    codes = (
        (
            await session.execute(
                select(RequestPlatform.id_social_platforms)
                .where(RequestPlatform.id_generation_requests == id_demande)
                .order_by(RequestPlatform.id_generation_request_platforms)
            )
        )
        .scalars()
        .all()
    )
    par_id = {
        p.id_social_platforms: p.code for p in await platforms_service.list_platforms(session)
    }
    return [par_id[i] for i in codes if i in par_id]


async def _id_plateformes(session: AsyncSession, codes: list[str]) -> dict[str, int]:
    connues = {
        p.code: p.id_social_platforms for p in await platforms_service.list_platforms(session)
    }
    inconnus = [c for c in codes if c not in connues]
    if inconnus:
        raise ApiError(
            "validation_error", f"Réseau inconnu : {', '.join(inconnus)}.", status_code=422
        )
    return {c: connues[c] for c in codes}


# ---------------------------------------------------------------------------
# Lecture d'une demande
# ---------------------------------------------------------------------------


def _essai_to_read(
    run: GenerationRun,
    statuts: dict[int, RunStatus],
    auteurs: dict[int, User],
    prompts: dict[int, str],
) -> RunRead:
    statut = statuts[run.id_generation_run_statuses]
    return RunRead(
        id_generation_runs=run.id_generation_runs,
        run_kind=run.run_kind,
        run_number=run.run_number,
        status_code=statut.code,
        status_label=statut.label,
        model_id=run.model_id,
        reasoning_effort=run.reasoning_effort,
        system_prompt_label=prompts.get(run.id_ai_prompts_system or 0),
        template_prompt_label=prompts.get(run.id_ai_prompts_template or 0),
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        total_tokens=run.total_tokens,
        cost_usd=run.cost_usd,
        latency_ms=run.latency_ms,
        error_message=run.error_message,
        created_by_name=_nom(auteurs.get(run.id_users_created_by)),
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


async def _libelles_prompts(session: AsyncSession, runs: list[GenerationRun]) -> dict[int, str]:
    ids = {r.id_ai_prompts_system for r in runs if r.id_ai_prompts_system} | {
        r.id_ai_prompts_template for r in runs if r.id_ai_prompts_template
    }
    if not ids:
        return {}
    from app.modules.ai_models.models import AiPrompt  # lecture seule, pour un libellé

    lignes = (
        await session.execute(select(AiPrompt).where(AiPrompt.id_ai_prompts.in_(ids)))
    ).scalars()
    return {p.id_ai_prompts: f"v{p.version_number} · {p.title}" for p in lignes}


async def _statuts_essais(session: AsyncSession) -> dict[int, RunStatus]:
    lignes = (await session.execute(select(RunStatus))).scalars().all()
    return {s.id_generation_run_statuses: s for s in lignes}


async def _utilisateurs(session: AsyncSession, ids: set[int]) -> dict[int, User]:
    if not ids:
        return {}
    lignes = (await session.execute(select(User).where(User.id_users.in_(ids)))).scalars().all()
    return {u.id_users: u for u in lignes}


async def _detail(
    session: AsyncSession,
    demande: GenerationRequest,
    utilisateur: User,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Assemble la demande complète : brief, essais, textes et visuels."""
    id_demande = demande.id_generation_requests
    codes_par_id = {
        p.id_social_platforms: p.code for p in await platforms_service.list_platforms(session)
    }

    refs = (
        (
            await session.execute(
                select(RequestMediaReference.id_media_references)
                .where(RequestMediaReference.id_generation_requests == id_demande)
                .order_by(RequestMediaReference.sort_order)
            )
        )
        .scalars()
        .all()
    )

    essais = (
        (
            await session.execute(
                select(GenerationRun)
                .where(GenerationRun.id_generation_requests == id_demande)
                .order_by(GenerationRun.id_generation_runs)
            )
        )
        .scalars()
        .all()
    )
    statuts = await _statuts_essais(session)
    auteurs = await _utilisateurs(
        session, {r.id_users_created_by for r in essais} | {demande.id_users_created_by}
    )
    prompts = await _libelles_prompts(session, list(essais))

    propositions = (
        (
            await session.execute(
                select(GenerationProposal)
                .where(GenerationProposal.id_generation_requests == id_demande)
                .order_by(
                    GenerationProposal.proposal_batch_number.desc(),
                    GenerationProposal.slot_number,
                    GenerationProposal.id_generation_proposals,
                )
            )
        )
        .scalars()
        .all()
    )
    angles = {
        a.id_generation_text_angles: a.label
        for a in (await session.execute(select(TextAngle))).scalars()
    }

    visuels = (
        await session.execute(
            select(GenerationVisual, Media)
            .join(Media, Media.id_media == GenerationVisual.id_media)
            .where(GenerationVisual.id_generation_requests == id_demande)
            .order_by(GenerationVisual.version_number.desc())
        )
    ).all()

    webinaire_titre: str | None = None
    if demande.id_webinars is not None:
        webinaire = await session.get(Webinar, demande.id_webinars)
        webinaire_titre = webinaire.title if webinaire else None

    total = sum((r.cost_usd or Decimal(0) for r in essais), Decimal(0))

    return GenerationRequestRead(
        id_generation_requests=id_demande,
        status=demande.status,
        current_step=demande.current_step,
        id_users_created_by=demande.id_users_created_by,
        created_by_name=_nom(auteurs.get(demande.id_users_created_by)),
        format_code=demande.format_code,
        platform_codes=await _plateformes_de(session, id_demande),
        reference_media_ids=list(refs),
        id_publication_types=demande.id_publication_types,
        id_tones=demande.id_tones,
        id_languages=demande.id_languages,
        id_webinars=demande.id_webinars,
        webinar_title=webinaire_titre,
        subject=demande.subject,
        visual_description=demande.visual_description,
        hashtags_min=demande.hashtags_min,
        hashtags_max=demande.hashtags_max,
        event_name=demande.event_name,
        event_starts_at=demande.event_starts_at,
        registration_url=demande.registration_url,
        target_audience=demande.target_audience,
        duration_text=demande.duration_text,
        schedule_mode=demande.schedule_mode,
        scheduled_at=demande.scheduled_at,
        text_model_id=demande.text_model_id,
        text_reasoning_effort=demande.text_reasoning_effort,
        image_model_id=demande.image_model_id,
        image_reasoning_effort=demande.image_reasoning_effort,
        id_publications=demande.id_publications,
        completed_at=demande.completed_at,
        created_at=demande.created_at,
        updated_at=demande.updated_at,
        can_edit=(
            demande.status == REQUEST_STATUS_IN_PROGRESS
            and demande.id_users_created_by == utilisateur.id_users
        ),
        total_cost_usd=total,
        runs=[_essai_to_read(r, statuts, auteurs, prompts) for r in essais],
        proposals=[
            ProposalRead(
                id_generation_proposals=p.id_generation_proposals,
                platform_code=codes_par_id.get(p.id_social_platforms, "?"),
                id_generation_runs=p.id_generation_runs,
                angle_label=angles.get(p.id_generation_text_angles or 0),
                proposal_batch_number=p.proposal_batch_number,
                slot_number=p.slot_number,
                title=p.title,
                initial_content=p.initial_content,
                edited_content=p.edited_content,
                content=p.edited_content or p.initial_content,
                hashtags=list(p.hashtags_json),
                is_selected=p.is_selected,
                is_copy=p.id_generation_proposals_copied_from is not None,
            )
            for p in propositions
        ],
        visuals=[
            VisualRead(
                id_generation_visuals=v.id_generation_visuals,
                id_media=v.id_media,
                url=stockage.url_publique(m.storage_key) if stockage else m.storage_key,
                width=m.width,
                height=m.height,
                origin=v.origin,
                version_number=v.version_number,
                visual_batch_number=v.visual_batch_number,
                slot_number=v.slot_number,
                id_generation_visuals_parent=v.id_generation_visuals_parent,
                id_generation_runs=v.id_generation_runs,
                retouch_prompt=v.retouch_prompt,
                is_selected=v.is_selected,
                created_at=v.created_at,
            )
            for v, m in visuels
        ],
    )


async def obtenir_demande(
    session: AsyncSession, id_demande: int, utilisateur: User, stockage: Stockage | None
) -> GenerationRequestRead:
    demande = await _demande(session, id_demande, utilisateur)
    return await _detail(session, demande, utilisateur, stockage)


async def obtenir_essai(session: AsyncSession, id_essai: int, utilisateur: User) -> RunDetailRead:
    """Un essai avec les prompts tels qu'envoyés."""
    essai = await session.get(GenerationRun, id_essai)
    if essai is None:
        raise NotFoundError("Essai introuvable.")
    await _demande(session, essai.id_generation_requests, utilisateur)
    statuts = await _statuts_essais(session)
    auteurs = await _utilisateurs(session, {essai.id_users_created_by})
    prompts = await _libelles_prompts(session, [essai])
    base = _essai_to_read(essai, statuts, auteurs, prompts)
    return RunDetailRead(
        **base.model_dump(),
        rendered_system_prompt=essai.rendered_system_prompt,
        rendered_user_prompt=essai.rendered_user_prompt,
        variables_values=essai.variables_values_json,
    )


# ---------------------------------------------------------------------------
# Historique
# ---------------------------------------------------------------------------


async def lister_demandes(
    session: AsyncSession,
    utilisateur: User,
    params: PageParams,
    *,
    toutes: bool,
    statut: str | None,
    recherche: str | None,
    format_code: str | None,
) -> Page[GenerationRequestSummaryRead]:
    """Historique des générations : les siennes, ou celles de tous pour qui relit."""
    if toutes and not await _peut_lire_toutes(session, utilisateur):
        raise ApiError(
            "permission_denied",
            "Voir les générations des autres demande le droit de relire les publications.",
            status_code=403,
        )
    # Une demande restée vierge n'est pas une génération : elle n'entre pas dans l'historique.
    filtres: list[Any] = [
        GenerationRequest.deleted_at.is_(None),
        or_(GenerationRequest.subject != "", ~and_(*_sans_trace())),
    ]
    if not toutes:
        filtres.append(GenerationRequest.id_users_created_by == utilisateur.id_users)
    if statut:
        filtres.append(GenerationRequest.status == statut)
    if format_code:
        filtres.append(GenerationRequest.format_code == format_code)
    if recherche and recherche.strip():
        filtres.append(GenerationRequest.subject.ilike(f"%{recherche.strip()}%"))

    total = (
        await session.execute(select(func.count()).select_from(GenerationRequest).where(*filtres))
    ).scalar_one()
    lignes = (
        (
            await session.execute(
                select(GenerationRequest)
                .where(*filtres)
                .order_by(
                    GenerationRequest.updated_at.desc(),
                    GenerationRequest.id_generation_requests.desc(),
                )
                .offset(params.offset)
                .limit(params.size)
            )
        )
        .scalars()
        .all()
    )
    ids = [d.id_generation_requests for d in lignes]

    agregats: dict[int, tuple[int, int, Decimal, list[str]]] = {}
    textes: set[int] = set()
    visuels: set[int] = set()
    plateformes: dict[int, list[str]] = {}
    if ids:
        for ligne in (
            await session.execute(
                select(
                    GenerationRun.id_generation_requests,
                    func.count(),
                    func.count().filter(GenerationRun.error_message.is_not(None)),
                    func.coalesce(func.sum(GenerationRun.cost_usd), 0),
                    func.array_agg(distinct(GenerationRun.model_id)),
                )
                .where(GenerationRun.id_generation_requests.in_(ids))
                .group_by(GenerationRun.id_generation_requests)
            )
        ).all():
            modeles = sorted(m for m in (ligne[4] or []) if m)
            agregats[ligne[0]] = (ligne[1], ligne[2], Decimal(str(ligne[3] or 0)), modeles)
        textes = set(
            (
                await session.execute(
                    select(GenerationProposal.id_generation_requests)
                    .where(GenerationProposal.id_generation_requests.in_(ids))
                    .distinct()
                )
            )
            .scalars()
            .all()
        )
        visuels = set(
            (
                await session.execute(
                    select(GenerationVisual.id_generation_requests)
                    .where(GenerationVisual.id_generation_requests.in_(ids))
                    .distinct()
                )
            )
            .scalars()
            .all()
        )
        par_id = {
            p.id_social_platforms: p.code for p in await platforms_service.list_platforms(session)
        }
        for id_demande, id_reseau in (
            await session.execute(
                select(RequestPlatform.id_generation_requests, RequestPlatform.id_social_platforms)
                .where(RequestPlatform.id_generation_requests.in_(ids))
                .order_by(RequestPlatform.id_generation_request_platforms)
            )
        ).all():
            if id_reseau in par_id:
                plateformes.setdefault(id_demande, []).append(par_id[id_reseau])

    auteurs = await _utilisateurs(session, {d.id_users_created_by for d in lignes})
    items = []
    for d in lignes:
        nombre, echecs, cout, modeles = agregats.get(
            d.id_generation_requests, (0, 0, Decimal(0), [])
        )
        items.append(
            GenerationRequestSummaryRead(
                id_generation_requests=d.id_generation_requests,
                status=d.status,
                current_step=d.current_step,
                subject=d.subject,
                format_code=d.format_code,
                platform_codes=plateformes.get(d.id_generation_requests, []),
                id_users_created_by=d.id_users_created_by,
                created_by_name=_nom(auteurs.get(d.id_users_created_by)),
                created_at=d.created_at,
                updated_at=d.updated_at,
                runs_count=nombre,
                failed_runs_count=echecs,
                total_cost_usd=cout,
                models=modeles,
                has_texts=d.id_generation_requests in textes,
                has_visual=d.id_generation_requests in visuels,
                id_publications=d.id_publications,
                can_resume=(
                    d.status == REQUEST_STATUS_IN_PROGRESS
                    and d.id_users_created_by == utilisateur.id_users
                ),
            )
        )
    return Page.build(items, total, params)


# ---------------------------------------------------------------------------
# Création et modification du brief
# ---------------------------------------------------------------------------


def _sans_trace() -> list[Any]:
    """Conditions d'une demande sans essai, sans texte et sans visuel."""
    return [
        ~exists().where(
            GenerationRun.id_generation_requests == GenerationRequest.id_generation_requests
        ),
        ~exists().where(
            GenerationProposal.id_generation_requests == GenerationRequest.id_generation_requests
        ),
        ~exists().where(
            GenerationVisual.id_generation_requests == GenerationRequest.id_generation_requests
        ),
    ]


async def _remplacer_plateformes(session: AsyncSession, id_demande: int, codes: list[str]) -> None:
    ids = await _id_plateformes(session, list(dict.fromkeys(codes)))
    existants = set(
        (
            await session.execute(
                select(RequestPlatform.id_social_platforms).where(
                    RequestPlatform.id_generation_requests == id_demande
                )
            )
        )
        .scalars()
        .all()
    )
    voulus = set(ids.values())
    for id_reseau in existants - voulus:
        ligne = (
            await session.execute(
                select(RequestPlatform).where(
                    RequestPlatform.id_generation_requests == id_demande,
                    RequestPlatform.id_social_platforms == id_reseau,
                )
            )
        ).scalar_one()
        await session.delete(ligne)
    for id_reseau in ids.values():
        if id_reseau not in existants:
            session.add(
                RequestPlatform(id_generation_requests=id_demande, id_social_platforms=id_reseau)
            )
    await session.flush()


async def _verifier_references(session: AsyncSession, ids_references: list[int]) -> None:
    uniques = list(dict.fromkeys(ids_references))
    if not uniques:
        return
    valides = set(
        (
            await session.execute(
                select(MediaReference.id_media_references).where(
                    MediaReference.id_media_references.in_(uniques),
                    MediaReference.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    if any(i not in valides for i in uniques):
        raise ApiError(
            "validation_error", "Un média de référence est introuvable.", status_code=422
        )


async def _remplacer_references(
    session: AsyncSession, id_demande: int, ids_references: list[int]
) -> None:
    await _verifier_references(session, ids_references)
    uniques = list(dict.fromkeys(ids_references))
    for ligne in (
        (
            await session.execute(
                select(RequestMediaReference).where(
                    RequestMediaReference.id_generation_requests == id_demande
                )
            )
        )
        .scalars()
        .all()
    ):
        await session.delete(ligne)
    await session.flush()
    for rang, id_reference in enumerate(uniques):
        session.add(
            RequestMediaReference(
                id_generation_requests=id_demande,
                id_media_references=id_reference,
                sort_order=rang,
            )
        )
    await session.flush()


async def creer_demande(
    session: AsyncSession,
    utilisateur: User,
    donnees: GenerationRequestCreate,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Ouvre une demande : le brief existe dès la première étape et se complète ensuite.

    Ouvrir l'écran sans rien saisir reprend la demande vierge restée ouverte, au lieu
    d'en empiler une nouvelle à chaque visite.
    """
    if not donnees.subject and not donnees.platform_codes and donnees.format_code == "image":
        vierge = (
            await session.execute(
                select(GenerationRequest)
                .where(
                    GenerationRequest.id_users_created_by == utilisateur.id_users,
                    GenerationRequest.status == REQUEST_STATUS_IN_PROGRESS,
                    GenerationRequest.deleted_at.is_(None),
                    GenerationRequest.subject == "",
                    *_sans_trace(),
                )
                .order_by(GenerationRequest.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if vierge is not None:
            return await _detail(session, vierge, utilisateur, stockage)
    langue = referentials_service.find_language(
        await referentials_service.list_languages(session),
        referentials_service.DEFAULT_LANGUAGE_CODE,
    )
    ton = (
        await session.execute(
            select(Tone).where(Tone.is_enabled.is_(True)).order_by(Tone.sort_order).limit(1)
        )
    ).scalar_one_or_none()
    await referentials_service.exiger_format(session, donnees.format_code)
    type_publication = (
        await session.execute(
            select(GenerationObjectType).where(GenerationObjectType.code == OBJECT_TYPE_PUBLICATION)
        )
    ).scalar_one()
    demande = GenerationRequest(
        id_users_created_by=utilisateur.id_users,
        id_generation_object_types=type_publication.id_generation_object_types,
        format_code=donnees.format_code,
        subject=donnees.subject,
        visual_description="",
        id_languages=langue.id_languages if langue else None,
        id_tones=ton.id_tones if ton else None,
    )
    session.add(demande)
    await session.flush()
    if donnees.platform_codes:
        await _remplacer_plateformes(
            session, demande.id_generation_requests, donnees.platform_codes
        )
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


async def _appliquer_webinaire(session: AsyncSession, demande: GenerationRequest) -> None:
    """Un webinaire lié renseigne l'événement, sans écraser ce qui est déjà saisi."""
    if demande.id_webinars is None:
        return
    webinaire = await session.get(Webinar, demande.id_webinars)
    if webinaire is None:
        raise ApiError("validation_error", "Webinaire introuvable.", status_code=422)
    if not demande.event_name:
        demande.event_name = webinaire.title[:255]
    if demande.event_starts_at is None and webinaire.starts_at is not None:
        fuseau = ZoneInfo(webinaire.timezone) if webinaire.timezone else UTC
        # Heure murale du webinaire, conservée telle quelle (voir `_date_en_francais`).
        locale = webinaire.starts_at.astimezone(fuseau)
        demande.event_starts_at = locale.replace(tzinfo=UTC)
    if not demande.registration_url and webinaire.registration_url:
        demande.registration_url = webinaire.registration_url[:500]


async def modifier_demande(
    session: AsyncSession,
    id_demande: int,
    utilisateur: User,
    donnees: GenerationRequestUpdate,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Écrit le brief et l'étape atteinte. Appelée à chaque changement de l'écran."""
    demande = await _demande(session, id_demande, utilisateur, ecriture=True)
    champs = donnees.model_fields_set

    # Tout est contrôlé avant d'écrire : un brief refusé ne laisse rien de modifié.
    valeurs: dict[str, Any] = {}
    for nom in (
        "format_code",
        "subject",
        "visual_description",
        "hashtags_min",
        "hashtags_max",
        "schedule_mode",
        "current_step",
    ):
        valeur = getattr(donnees, nom)
        if nom in champs and valeur is not None:
            valeurs[nom] = valeur
    if "format_code" in valeurs:
        await referentials_service.exiger_format(session, valeurs["format_code"])
    # Ces champs se vident : `null` envoyé explicitement les efface.
    for nom in (
        "id_publication_types",
        "id_tones",
        "id_languages",
        "id_webinars",
        "event_name",
        "event_starts_at",
        "registration_url",
        "target_audience",
        "duration_text",
        "scheduled_at",
        "text_model_id",
        "text_reasoning_effort",
        "image_model_id",
        "image_reasoning_effort",
    ):
        if nom in champs:
            valeurs[nom] = getattr(donnees, nom) or None
    # Une date sans fuseau est lue comme une heure murale, gardée telle quelle en UTC :
    # sans cela le pilote de base la convertirait avec le fuseau de la machine.
    for nom in ("event_starts_at", "scheduled_at"):
        valeur = valeurs.get(nom)
        if isinstance(valeur, datetime) and valeur.tzinfo is None:
            valeurs[nom] = valeur.replace(tzinfo=UTC)

    def retenu(nom: str) -> Any:
        return valeurs[nom] if nom in valeurs else getattr(demande, nom)

    if retenu("hashtags_max") < retenu("hashtags_min"):
        raise ApiError(
            "validation_error",
            "Le maximum de hashtags ne peut pas être inférieur au minimum.",
            status_code=422,
        )
    if retenu("id_tones") is not None and (await session.get(Tone, retenu("id_tones"))) is None:
        raise ApiError("validation_error", "Ton inconnu.", status_code=422)
    if retenu("id_languages") is not None and not any(
        la.id_languages == retenu("id_languages") and la.is_enabled
        for la in await referentials_service.list_languages(session)
    ):
        raise ApiError("validation_error", "Langue non proposée.", status_code=422)
    if retenu("id_publication_types") is not None and not any(
        t.id_publication_types == retenu("id_publication_types") and t.is_enabled
        for t in await referentials_service.list_publication_types(session)
    ):
        raise ApiError("validation_error", "Type de publication non proposé.", status_code=422)
    if (
        valeurs.get("id_webinars") is not None
        and (await session.get(Webinar, valeurs["id_webinars"])) is None
    ):
        raise ApiError("validation_error", "Webinaire introuvable.", status_code=422)
    if donnees.platform_codes is not None:
        await _id_plateformes(session, donnees.platform_codes)
    if donnees.reference_media_ids is not None:
        await _verifier_references(session, donnees.reference_media_ids)

    for nom, valeur in valeurs.items():
        setattr(demande, nom, valeur)
    if "id_webinars" in valeurs:
        await _appliquer_webinaire(session, demande)
    if donnees.platform_codes is not None:
        await _remplacer_plateformes(session, id_demande, donnees.platform_codes)
    if donnees.reference_media_ids is not None:
        await _remplacer_references(session, id_demande, donnees.reference_media_ids)

    demande.updated_at = datetime.now(UTC)
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


async def archiver_demande(session: AsyncSession, id_demande: int, utilisateur: User) -> None:
    """Retire la demande de l'historique. Les essais et leurs coûts restent en base."""
    demande = await _demande(session, id_demande, utilisateur, ecriture=True)
    demande.deleted_at = datetime.now(UTC)
    await session.commit()


# ---------------------------------------------------------------------------
# Essais
# ---------------------------------------------------------------------------


async def _statut_essai(session: AsyncSession, code: str) -> int:
    return (
        await session.execute(
            select(RunStatus.id_generation_run_statuses).where(RunStatus.code == code)
        )
    ).scalar_one()


async def _ouvrir_essai(
    session: AsyncSession,
    demande: GenerationRequest,
    utilisateur: User,
    genre: str,
    *,
    modele: str | None,
    effort: str | None,
    entrees: dict[str, Any],
) -> GenerationRun:
    """Écrit l'essai avant l'appel : un appel qui échoue ou se perd laisse une trace."""
    numero = (
        await session.execute(
            select(func.coalesce(func.max(GenerationRun.run_number), 0) + 1).where(
                GenerationRun.id_generation_requests == demande.id_generation_requests,
                GenerationRun.run_kind == genre,
            )
        )
    ).scalar_one()
    essai = GenerationRun(
        id_generation_requests=demande.id_generation_requests,
        id_generation_run_statuses=await _statut_essai(session, RUN_STATUS_RUNNING),
        run_kind=genre,
        run_number=numero,
        id_users_created_by=utilisateur.id_users,
        model_id=modele,
        reasoning_effort=effort,
        variables_values_json=entrees,
    )
    session.add(essai)
    await session.commit()
    return essai


async def _echec_essai(
    session: AsyncSession, essai: GenerationRun, message: str, modele: str | None = None
) -> None:
    """Note l'échec et prévient : chaque essai raté donne son alerte (D35, D41).

    Args:
        modele: nom du modèle qui n'a pas répondu, quand c'est la cause.
    """
    essai.id_generation_run_statuses = await _statut_essai(session, RUN_STATUS_FAILED)
    essai.error_message = message[:2000]
    essai.finished_at = datetime.now(UTC)
    await notifications.emettre(
        session,
        GENERATION_ECHOUEE,
        valeurs={"cause": message[:500]},
        acteur=essai.id_users_created_by,
    )
    if modele:
        await notifications.emettre(
            session,
            MODELE_IA_INDISPONIBLE,
            valeurs={"model_name": modele},
            acteur=essai.id_users_created_by,
        )
    await session.commit()


async def _prevenir_des_propositions(
    session: AsyncSession, utilisateur: User, nombre: int, reseaux: list[str]
) -> None:
    if not nombre:
        return
    libelles = (
        await session.execute(
            select(SocialPlatform.label)
            .where(SocialPlatform.code.in_(reseaux))
            .order_by(SocialPlatform.label)
        )
    ).scalars()
    await notifications.emettre(
        session,
        PROPOSITIONS_PRETES,
        valeurs={"count": nombre, "platforms": ", ".join(libelles.all())},
        acteur=utilisateur.id_users,
    )


async def _brief_valide(
    session: AsyncSession, demande: GenerationRequest
) -> tuple[list[str], str, str, str]:
    """Contrôle le brief d'un texte ; renvoie réseaux, langue, ton et consigne de ton."""
    reseaux = await _plateformes_de(session, demande.id_generation_requests)
    if len(demande.subject.strip()) < 3:
        raise ApiError(
            "validation_error",
            "Saisissez un sujet d'au moins 3 caractères avant de générer.",
            status_code=422,
        )
    if not reseaux:
        raise ApiError(
            "validation_error", "Choisissez au moins un réseau avant de générer.", status_code=422
        )
    langues = await referentials_service.list_languages(session)
    langue = next((la for la in langues if la.id_languages == demande.id_languages), None)
    ton = await session.get(Tone, demande.id_tones) if demande.id_tones else None
    return (
        reseaux,
        langue.label if langue else "Français",
        ton.label if ton else "Professionnel",
        ton.prompt_fragment if ton else "professionnel, accessible et concret",
    )


async def _variables_du_brief(session: AsyncSession, demande: GenerationRequest) -> dict[str, str]:
    """Les informations du brief qui remplissent les variables des prompts."""
    variables: dict[str, str] = {}
    if demande.event_name:
        variables["nom_formation"] = demande.event_name
        variables["titre_evenement"] = demande.event_name
    if demande.event_starts_at is not None:
        variables["date_evenement"] = _date_en_francais(demande.event_starts_at)
    if demande.registration_url:
        variables["lien_inscription"] = demande.registration_url
    if demande.target_audience:
        variables["cible"] = demande.target_audience
    if demande.duration_text:
        variables["duree"] = demande.duration_text
    if demande.id_publication_types is not None:
        for type_publication in await referentials_service.list_publication_types(session):
            if type_publication.id_publication_types == demande.id_publication_types:
                variables["type_publication"] = type_publication.label
    return variables


async def generer_textes(
    session: AsyncSession,
    id_demande: int,
    utilisateur: User,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Génère un lot de textes (un par angle et par réseau) et l'enregistre."""
    demande = await _demande(session, id_demande, utilisateur, ecriture=True)
    reseaux, langue, ton_label, ton_fragment = await _brief_valide(session, demande)
    angles = (
        (
            await session.execute(
                select(TextAngle)
                .where(TextAngle.is_enabled.is_(True))
                .order_by(TextAngle.sort_order)
            )
        )
        .scalars()
        .all()
    )
    if not angles:
        raise ApiError("validation_error", "Aucun angle de texte n'est proposé.", status_code=422)

    essai = await _ouvrir_essai(
        session,
        demande,
        utilisateur,
        RUN_KIND_TEXT,
        modele=demande.text_model_id,
        effort=demande.text_reasoning_effort,
        entrees={
            "networks": reseaux,
            "angles": [a.label for a in angles],
            "tone": ton_label,
            "language": langue,
        },
    )
    requete = PublicationTextGenerationRequest(
        subject=demande.subject.strip(),
        format=demande.format_code,
        networks=reseaux,
        # Le ton passe sous la forme de sa consigne : « Ton imposé : … ».
        tone=ton_fragment,
        language=langue,
        hashtags_min=demande.hashtags_min,
        hashtags_max=demande.hashtags_max,
        run_number=essai.run_number,
        angles=[a.label for a in angles],
        angle_instructions={a.label: a.prompt_fragment for a in angles},
        extra_variables=await _variables_du_brief(session, demande),
        model_id=demande.text_model_id,
        reasoning_effort=demande.text_reasoning_effort,  # type: ignore[arg-type]
    )
    try:
        reponse = await ai_service.generer_textes_publication(session, requete, utilisateur)
    except ApiError as erreur:
        await _echec_essai(session, essai, erreur.message, getattr(erreur, "model_name", None))
        raise
    except Exception as erreur:
        await _echec_essai(session, essai, f"Erreur inattendue : {erreur}")
        raise

    ids_reseaux = await _id_plateformes(session, reseaux)
    par_libelle = {a.label.casefold(): a for a in angles}
    for code in reseaux:
        id_reseau = ids_reseaux[code]
        deja_retenue = (
            await session.execute(
                select(func.count()).where(
                    GenerationProposal.id_generation_requests == id_demande,
                    GenerationProposal.id_social_platforms == id_reseau,
                    GenerationProposal.is_selected.is_(True),
                )
            )
        ).scalar_one()
        for rang, proposition in enumerate(reponse.proposals_by_network.get(code, []), start=1):
            angle = par_libelle.get(proposition.angle.casefold())
            session.add(
                GenerationProposal(
                    id_generation_requests=id_demande,
                    id_social_platforms=id_reseau,
                    id_generation_runs=essai.id_generation_runs,
                    id_generation_text_angles=angle.id_generation_text_angles if angle else None,
                    proposal_batch_number=essai.run_number,
                    slot_number=rang,
                    title=proposition.title[:255],
                    initial_content="\n\n".join(proposition.paragraphs),
                    hashtags_json=list(proposition.hashtags),
                    # Le premier texte du premier lot est retenu d'office, comme à l'écran.
                    is_selected=(not deja_retenue and rang == 1),
                )
            )

    essai.id_generation_run_statuses = await _statut_essai(session, RUN_STATUS_DONE)
    essai.model_id = reponse.model_id
    essai.reasoning_effort = reponse.reasoning_effort
    essai.id_ai_prompts_system = reponse.id_ai_prompts_system
    essai.id_ai_prompts_template = reponse.id_ai_prompts_template
    essai.rendered_system_prompt = reponse.system_prompt_text
    essai.rendered_user_prompt = reponse.user_prompt_text
    essai.prompt_tokens = reponse.prompt_tokens
    essai.completion_tokens = reponse.completion_tokens
    essai.total_tokens = reponse.total_tokens
    essai.cost_usd = Decimal(str(reponse.cost_usd))
    essai.latency_ms = reponse.latency_ms
    essai.finished_at = datetime.now(UTC)
    demande.updated_at = datetime.now(UTC)
    await _prevenir_des_propositions(
        session,
        utilisateur,
        sum(len(reponse.proposals_by_network.get(code, [])) for code in reseaux),
        reseaux,
    )
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


async def modifier_proposition(
    session: AsyncSession,
    id_proposition: int,
    utilisateur: User,
    donnees: ProposalUpdate,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Corrige un texte (sans toucher au texte initial) ou le retient pour son réseau."""
    proposition = await session.get(GenerationProposal, id_proposition)
    if proposition is None:
        raise NotFoundError("Proposition introuvable.")
    demande = await _demande(
        session, proposition.id_generation_requests, utilisateur, ecriture=True
    )
    champs = donnees.model_fields_set
    if "edited_content" in champs:
        corrige = (donnees.edited_content or "").strip()
        if not corrige and donnees.edited_content is not None:
            raise ApiError("validation_error", "Le texte ne peut pas être vide.", status_code=422)
        proposition.edited_content = (
            corrige if corrige and corrige != proposition.initial_content else None
        )
    if donnees.hashtags is not None:
        proposition.hashtags_json = [
            t if t.startswith("#") else f"#{t}" for t in (h.strip() for h in donnees.hashtags) if t
        ]
    if donnees.is_selected is True and not proposition.is_selected:
        await _retenir_proposition(session, proposition)
    elif donnees.is_selected is False:
        proposition.is_selected = False
    demande.updated_at = datetime.now(UTC)
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


async def _retenir_proposition(session: AsyncSession, proposition: GenerationProposal) -> None:
    """Un seul texte retenu par réseau : on libère la place avant de la prendre."""
    await session.execute(
        update(GenerationProposal)
        .where(
            GenerationProposal.id_generation_requests == proposition.id_generation_requests,
            GenerationProposal.id_social_platforms == proposition.id_social_platforms,
            GenerationProposal.is_selected.is_(True),
        )
        .values(is_selected=False)
    )
    proposition.is_selected = True
    await session.flush()


async def copier_proposition_partout(
    session: AsyncSession,
    id_proposition: int,
    utilisateur: User,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Reprend ce texte pour les autres réseaux de la demande et l'y retient."""
    source = await session.get(GenerationProposal, id_proposition)
    if source is None:
        raise NotFoundError("Proposition introuvable.")
    demande = await _demande(session, source.id_generation_requests, utilisateur, ecriture=True)
    id_demande = demande.id_generation_requests
    autres = (
        (
            await session.execute(
                select(RequestPlatform.id_social_platforms).where(
                    RequestPlatform.id_generation_requests == id_demande,
                    RequestPlatform.id_social_platforms != source.id_social_platforms,
                )
            )
        )
        .scalars()
        .all()
    )
    for id_reseau in autres:
        rang = (
            await session.execute(
                select(func.coalesce(func.max(GenerationProposal.slot_number), 0) + 1).where(
                    GenerationProposal.id_generation_requests == id_demande,
                    GenerationProposal.id_social_platforms == id_reseau,
                    GenerationProposal.proposal_batch_number == source.proposal_batch_number,
                )
            )
        ).scalar_one()
        copie = GenerationProposal(
            id_generation_requests=id_demande,
            id_social_platforms=id_reseau,
            id_generation_runs=source.id_generation_runs,
            id_generation_text_angles=source.id_generation_text_angles,
            id_generation_proposals_copied_from=source.id_generation_proposals,
            proposal_batch_number=source.proposal_batch_number,
            slot_number=rang,
            title=source.title,
            initial_content=source.edited_content or source.initial_content,
            hashtags_json=list(source.hashtags_json),
        )
        session.add(copie)
        await session.flush()
        await _retenir_proposition(session, copie)
    demande.updated_at = datetime.now(UTC)
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


# ---------------------------------------------------------------------------
# Visuels
# ---------------------------------------------------------------------------


async def _texte_retenu(session: AsyncSession, id_demande: int) -> str:
    ordre = {
        i: n
        for n, i in enumerate(
            (
                await session.execute(
                    select(RequestPlatform.id_social_platforms)
                    .where(RequestPlatform.id_generation_requests == id_demande)
                    .order_by(RequestPlatform.id_generation_request_platforms)
                )
            )
            .scalars()
            .all()
        )
    }
    retenues = sorted(
        (
            await session.execute(
                select(GenerationProposal).where(
                    GenerationProposal.id_generation_requests == id_demande,
                    GenerationProposal.is_selected.is_(True),
                )
            )
        )
        .scalars()
        .all(),
        key=lambda p: ordre.get(p.id_social_platforms, 99),
    )
    if not retenues:
        return ""
    premiere = retenues[0]
    return premiere.edited_content or premiere.initial_content


async def _requete_visuel(
    session: AsyncSession,
    demande: GenerationRequest,
    donnees: VisualGenerationInput,
    stockage: Stockage | None,
) -> tuple[PublicationVisualGenerationRequest, GenerationVisual | None]:
    """Traduit le brief et l'action de l'écran en requête d'image."""
    if demande.format_code == "text":
        raise ApiError(
            "validation_error",
            "Le format « Texte seul » ne comporte pas de visuel : changez de format.",
            status_code=422,
        )
    parent: GenerationVisual | None = None
    source: str | None = None
    if donnees.mode == "retouch":
        if donnees.id_generation_visuals_parent is None:
            raise ApiError("validation_error", "Choisissez le visuel à retoucher.", status_code=422)
        parent = await session.get(GenerationVisual, donnees.id_generation_visuals_parent)
        if parent is None or parent.id_generation_requests != demande.id_generation_requests:
            raise ApiError("validation_error", "Visuel à retoucher introuvable.", status_code=422)
        media = await session.get(Media, parent.id_media)
        if media is None or stockage is None:
            raise ApiError(
                "validation_error", "Le fichier du visuel est introuvable.", status_code=422
            )
        source = stockage.url_publique(media.storage_key)
        if not (donnees.retouch_prompt or "").strip():
            raise ApiError(
                "validation_error", "Veuillez saisir une consigne de retouche.", status_code=422
            )

    langues = await referentials_service.list_languages(session)
    langue = next((la for la in langues if la.id_languages == demande.id_languages), None)
    references = (
        (
            await session.execute(
                select(RequestMediaReference.id_media_references)
                .where(
                    RequestMediaReference.id_generation_requests == demande.id_generation_requests
                )
                .order_by(RequestMediaReference.sort_order)
            )
        )
        .scalars()
        .all()
    )
    requete = PublicationVisualGenerationRequest(
        mode=donnees.mode,
        subject=demande.subject.strip() or "Publication DATUM Academy",
        visual_description=demande.visual_description,
        selected_caption=await _texte_retenu(session, demande.id_generation_requests),
        format=demande.format_code,
        aspect_ratio=(
            await referentials_service.exiger_format(session, demande.format_code)
        ).image_aspect_ratio
        or DEFAULT_ASPECT_RATIO,
        retouch_instruction=(donnees.retouch_prompt or "").strip() or None,
        source_image_url=source,
        reference_media_ids=list(references),
        extra_variables=await _variables_du_brief(session, demande),
        language=langue.label if langue else "Français",
        model_id=demande.image_model_id,
        reasoning_effort=demande.image_reasoning_effort,  # type: ignore[arg-type]
    )
    return requete, parent


async def apercu_visuel(
    session: AsyncSession,
    id_demande: int,
    utilisateur: User,
    donnees: VisualGenerationInput,
    stockage: Stockage | None,
) -> VisualPreviewRead:
    """Montre le prompt, le modèle et les médias d'une génération, sans l'appeler."""
    demande = await _demande(session, id_demande, utilisateur)
    requete, _ = await _requete_visuel(session, demande, donnees, stockage)
    apercu = await ai_service.apercu_visuel_publication(session, requete, stockage)
    return VisualPreviewRead(**apercu.model_dump())


async def _prochain_numero_visuel(session: AsyncSession, id_demande: int) -> int:
    return (
        await session.execute(
            select(func.coalesce(func.max(GenerationVisual.version_number), 0) + 1).where(
                GenerationVisual.id_generation_requests == id_demande
            )
        )
    ).scalar_one()


async def _retenir_visuel(session: AsyncSession, visuel: GenerationVisual) -> None:
    await session.execute(
        update(GenerationVisual)
        .where(
            GenerationVisual.id_generation_requests == visuel.id_generation_requests,
            GenerationVisual.is_selected.is_(True),
        )
        .values(is_selected=False)
    )
    visuel.is_selected = True
    await session.flush()


async def generer_visuels(
    session: AsyncSession,
    id_demande: int,
    utilisateur: User,
    donnees: VisualGenerationInput,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Génère un ou plusieurs visuels, ou retouche l'un d'eux. Lancé par un bouton."""
    demande = await _demande(session, id_demande, utilisateur, ecriture=True)
    requete, parent = await _requete_visuel(session, demande, donnees, stockage)
    nombre = 1 if donnees.mode == "retouch" else donnees.count
    lot = (
        await session.execute(
            select(func.coalesce(func.max(GenerationVisual.visual_batch_number), 0) + 1).where(
                GenerationVisual.id_generation_requests == id_demande
            )
        )
    ).scalar_one()

    for rang in range(1, nombre + 1):
        essai = await _ouvrir_essai(
            session,
            demande,
            utilisateur,
            RUN_KIND_VISUAL,
            modele=demande.image_model_id,
            effort=demande.image_reasoning_effort,
            entrees={
                "mode": donnees.mode,
                "format": demande.format_code,
                "reference_media_ids": requete.reference_media_ids,
                "parent_visual": parent.id_generation_visuals if parent else None,
                "retouch_prompt": requete.retouch_instruction,
                "variant": f"{rang}/{nombre}",
            },
        )
        try:
            reponse = await ai_service.generer_visuel_publication(
                session, requete, utilisateur, stockage=stockage
            )
        except ApiError as erreur:
            await _echec_essai(session, essai, erreur.message, getattr(erreur, "model_name", None))
            raise
        except Exception as erreur:
            await _echec_essai(session, essai, f"Erreur inattendue : {erreur}")
            raise
        if reponse.id_media is None:  # garanti par le stockage ; garde-fou
            await _echec_essai(session, essai, "Le visuel n'a pas été enregistré.")
            raise ApiError(
                "image_storage_failed", "Le visuel n'a pas été enregistré.", status_code=502
            )

        visuel = GenerationVisual(
            id_generation_requests=id_demande,
            id_generation_runs=essai.id_generation_runs,
            id_media=reponse.id_media,
            id_generation_visuals_parent=parent.id_generation_visuals if parent else None,
            visual_batch_number=lot,
            slot_number=rang,
            version_number=await _prochain_numero_visuel(session, id_demande),
            origin=VISUAL_ORIGIN_AI,
            retouch_prompt=requete.retouch_instruction if parent else None,
        )
        session.add(visuel)
        await session.flush()
        a_un_visuel_retenu = (
            await session.execute(
                select(func.count()).where(
                    GenerationVisual.id_generation_requests == id_demande,
                    GenerationVisual.is_selected.is_(True),
                )
            )
        ).scalar_one()
        # Une retouche devient le visuel retenu ; une variante ne l'est que s'il n'y en a pas.
        if parent is not None or not a_un_visuel_retenu:
            await _retenir_visuel(session, visuel)

        essai.id_generation_run_statuses = await _statut_essai(session, RUN_STATUS_DONE)
        essai.model_id = reponse.model_id
        essai.reasoning_effort = reponse.reasoning_effort
        essai.id_ai_prompts_system = reponse.id_ai_prompts_system
        essai.id_ai_prompts_template = reponse.id_ai_prompts_template
        essai.rendered_system_prompt = reponse.system_prompt_text
        essai.rendered_user_prompt = reponse.user_prompt_text
        essai.prompt_tokens = reponse.prompt_tokens
        essai.completion_tokens = reponse.completion_tokens
        essai.total_tokens = reponse.prompt_tokens + reponse.completion_tokens
        essai.cost_usd = Decimal(str(reponse.cost_usd))
        essai.latency_ms = reponse.latency_ms
        essai.finished_at = datetime.now(UTC)
        demande.updated_at = datetime.now(UTC)
        await session.commit()
        await asyncio.sleep(0)  # laisse la main entre deux appels longs

    return await _detail(session, demande, utilisateur, stockage)


async def importer_visuel(
    session: AsyncSession,
    id_demande: int,
    utilisateur: User,
    id_media: int,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Ajoute un fichier déjà déposé dans la Médiathèque comme visuel de la demande."""
    demande = await _demande(session, id_demande, utilisateur, ecriture=True)
    media = await session.get(Media, id_media)
    if media is None or media.deleted_at is not None:
        raise ApiError("validation_error", "Fichier introuvable dans la Médiathèque.", 422)
    if not media.file_type.startswith("image/"):
        raise ApiError("validation_error", "Seule une image peut servir de visuel.", 422)
    version = await _prochain_numero_visuel(session, id_demande)
    lot = (
        await session.execute(
            select(func.coalesce(func.max(GenerationVisual.visual_batch_number), 0) + 1).where(
                GenerationVisual.id_generation_requests == id_demande
            )
        )
    ).scalar_one()
    visuel = GenerationVisual(
        id_generation_requests=id_demande,
        id_media=id_media,
        visual_batch_number=lot,
        slot_number=1,
        version_number=version,
        origin=VISUAL_ORIGIN_IMPORTED,
    )
    session.add(visuel)
    await session.flush()
    await _retenir_visuel(session, visuel)
    demande.updated_at = datetime.now(UTC)
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


async def retenir_visuel(
    session: AsyncSession,
    id_visuel: int,
    utilisateur: User,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    visuel = await session.get(GenerationVisual, id_visuel)
    if visuel is None:
        raise NotFoundError("Visuel introuvable.")
    demande = await _demande(session, visuel.id_generation_requests, utilisateur, ecriture=True)
    await _retenir_visuel(session, visuel)
    demande.updated_at = datetime.now(UTC)
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


# ---------------------------------------------------------------------------
# Création de la publication
# ---------------------------------------------------------------------------


async def creer_publication(
    session: AsyncSession,
    id_demande: int,
    utilisateur: User,
    donnees: PublicationFromRequestInput,
    stockage: Stockage | None,
) -> GenerationRequestRead:
    """Crée réellement la publication à partir des textes et du visuel retenus."""
    demande = await _demande(session, id_demande, utilisateur, ecriture=True)
    reseaux = await _plateformes_de(session, id_demande)
    if not reseaux:
        raise ApiError("validation_error", "Choisissez au moins un réseau.", status_code=422)
    if len(demande.subject.strip()) < 1:
        raise ApiError("validation_error", "Le sujet est vide.", status_code=422)

    ids_reseaux = await _id_plateformes(session, reseaux)
    retenues = {
        p.id_social_platforms: p
        for p in (
            await session.execute(
                select(GenerationProposal).where(
                    GenerationProposal.id_generation_requests == id_demande,
                    GenerationProposal.is_selected.is_(True),
                )
            )
        )
        .scalars()
        .all()
    }
    legendes: dict[str, str] = {}
    for code in reseaux:
        proposition = retenues.get(ids_reseaux[code])
        if proposition is None:
            raise ApiError(
                "validation_error",
                f"Aucun texte n'est retenu pour {code}. Générez ou retenez un texte.",
                status_code=422,
            )
        texte = proposition.edited_content or proposition.initial_content
        etiquettes = " ".join(proposition.hashtags_json)
        legendes[code] = f"{texte}\n\n{etiquettes}".strip()

    elements: list[dict[str, Any]] = []
    visuel_retenu = (
        await session.execute(
            select(GenerationVisual, Media)
            .join(Media, Media.id_media == GenerationVisual.id_media)
            .where(
                GenerationVisual.id_generation_requests == id_demande,
                GenerationVisual.is_selected.is_(True),
            )
        )
    ).first()
    if visuel_retenu is not None:
        _, media = visuel_retenu
        elements.append(
            {
                "name": media.display_name,
                "kind": "image",
                "id_media": media.id_media,
                "url": stockage.url_publique(media.storage_key) if stockage else None,
                "width": media.width,
                "height": media.height,
            }
        )
    elif demande.format_code != "text":
        raise ApiError(
            "validation_error",
            "Retenez un visuel, ou passez le format en « Texte seul ».",
            status_code=422,
        )

    quand: datetime | None = None
    if demande.schedule_mode == "later":
        if demande.scheduled_at is None:
            raise ApiError(
                "validation_error", "Choisissez la date de publication.", status_code=422
            )
        quand = demande.scheduled_at
        if quand <= datetime.now(UTC):
            raise ApiError(
                "validation_error",
                "La date de publication doit être dans le futur.",
                status_code=422,
            )

    if donnees.submit_for_validation and quand is None:
        raise ApiError(
            "validation_error",
            "Choisissez la date de publication : l'envoi à la validation en exige une.",
            status_code=422,
        )
    comptes = await cycle_service.comptes_par_reseau(session, reseaux)
    sans_compte = [code for code in reseaux if not comptes[code]]
    if sans_compte:
        raise ApiError(
            "validation_error",
            f"Aucun compte raccordé pour {', '.join(sans_compte)}.",
            status_code=422,
        )
    nombre_de_comptes = sum(len(comptes[code]) for code in reseaux)
    if nombre_de_comptes > MAX_CIBLES:
        raise ApiError(
            "validation_error",
            f"Une publication vise au plus {MAX_CIBLES} comptes : ces réseaux en comptent "
            f"{nombre_de_comptes}. Retirez un réseau, ou créez la publication à la main en "
            "choisissant les comptes.",
            status_code=422,
        )
    publication = await cycle_service.creer(
        session,
        PublicationCycleCreate(
            title=demande.subject.strip()[:255],
            format_code=demande.format_code,
            media_ids=[visuel_retenu[1].id_media] if visuel_retenu else [],
            targets=[
                CibleCreate(
                    id_social_accounts=id_compte,
                    description=legendes[code],
                    scheduled_at=quand,
                    id_generation_proposals=retenues[ids_reseaux[code]].id_generation_proposals,
                )
                for code in reseaux
                for id_compte in comptes[code]
            ],
            submit=donnees.submit_for_validation,
        ),
        utilisateur,
    )
    demande.id_publications = publication.id_publications
    demande.status = REQUEST_STATUS_COMPLETED
    demande.current_step = 5
    demande.completed_at = datetime.now(UTC)
    await session.commit()
    return await _detail(session, demande, utilisateur, stockage)


__all__ = [
    "apercu_visuel",
    "archiver_demande",
    "copier_proposition_partout",
    "creer_demande",
    "creer_publication",
    "generer_textes",
    "generer_visuels",
    "importer_visuel",
    "lister_demandes",
    "modifier_demande",
    "modifier_proposition",
    "obtenir_demande",
    "obtenir_essai",
    "obtenir_options",
    "retenir_visuel",
]
