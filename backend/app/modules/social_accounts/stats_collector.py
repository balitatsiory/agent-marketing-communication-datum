"""Collecte en direct des statistiques de compte auprès de Meta Graph API."""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.verifier import _traduire_erreur_meta

TIMEOUT_SECONDES = 15.0


@dataclass
class ResultatCollecteStats:
    """Résultat normalisé d'un passage de collecte `statistics`."""

    ok: bool
    cause_code: str | None = None
    message_utilisateur: str = ""
    message_brut: str | None = None
    est_panne_passage: bool = False
    # Mapping : metric_date -> { code_mesure_iagora: valeur_entiere }
    valeurs_par_jour: dict[date, dict[str, int]] = field(default_factory=dict)
    raw_response: dict[str, Any] | None = None


def _date_meta(end_time: str | None) -> date:
    if not end_time:
        return date.today()
    try:
        return datetime.fromisoformat(end_time.replace("Z", "+00:00")).date()
    except ValueError:
        return date.today()


def _panne_passagere(statut_http: int, corps: Any) -> str | None:
    """La cause si la réponse est un incident que le temps répare, sinon `None`."""
    erreur = corps.get("error") if isinstance(corps, dict) else None
    if isinstance(erreur, dict):
        cause, passagere = _traduire_erreur_meta(erreur.get("code"), erreur.get("error_subcode"))
        if passagere:
            return cause
    if statut_http == 429:
        return "rate_limited"
    if statut_http >= 500:
        return "platform_unavailable"
    return None


async def _resoudre_jeton_page_facebook(
    client: httpx.AsyncClient,
    base: str,
    version: str,
    page_id: str,
    access_token: str,
) -> str:
    """Dérive le Page Access Token si le jeton enregistré est un User / System User Token.

    Meta exige un Page Access Token pour `/insights` et `/published_posts` : si le
    jeton fourni est un jeton utilisateur ou utilisateur système, `GET /{page_id}?fields=access_token`
    renvoie le jeton de page correspondant. Si c'est déjà un jeton de page, on le garde.
    """
    try:
        rep = await client.get(
            f"{base}/{version}/{page_id}",
            params={"fields": "access_token", "access_token": access_token},
        )
        if rep.status_code == 200:
            corps = rep.json()
            if isinstance(corps, dict) and isinstance(corps.get("access_token"), str) and corps["access_token"]:
                return corps["access_token"]
    except (httpx.HTTPError, ValueError):
        pass
    return access_token


async def collecter_statistiques_meta(
    plateforme: SocialPlatform,
    account_external_id: str,
    access_token: str,
    jours: int = 30,
) -> ResultatCollecteStats:
    """Interroge Meta Graph API pour relever les mesures du compte (Facebook / Instagram).

    Conserve la réponse brute pour `social_account_statistics.raw_response_json`.
    """
    base = (plateforme.api_base_url or "https://graph.facebook.com").rstrip("/")
    version = (plateforme.api_version or "v26.0").strip("/")
    maintenant = datetime.now(UTC)
    debut = int((maintenant - timedelta(days=jours)).timestamp())
    fin = int(maintenant.timestamp())

    valeurs: dict[date, dict[str, int]] = {}
    brut_combine: dict[str, Any] = {}

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDES) as client:
            jeton_appel = (
                await _resoudre_jeton_page_facebook(
                    client, base, version, account_external_id, access_token
                )
                if plateforme.code == "facebook"
                else access_token
            )

            # 1. Stock d'abonnés instantané sur le nœud Page / IG User
            rep_node = await client.get(
                f"{base}/{version}/{account_external_id}",
                params={"fields": "id,followers_count", "access_token": jeton_appel},
            )
            corps_node = rep_node.json() if rep_node.content else {}
            brut_combine["node"] = corps_node

            if rep_node.status_code >= 500:
                return ResultatCollecteStats(
                    ok=False,
                    cause_code="platform_unavailable",
                    message_utilisateur="Erreur temporaire côté Meta. Réessayez plus tard.",
                    message_brut=f"HTTP {rep_node.status_code} : {rep_node.text[:300]}",
                    est_panne_passage=True,
                )

            if rep_node.status_code >= 400 or "error" in corps_node:
                err = corps_node.get("error", {}) if isinstance(corps_node, dict) else {}
                cause_code, panne = _traduire_erreur_meta(err.get("code"), err.get("error_subcode"))
                msg = err.get("message") or rep_node.text[:300]
                return ResultatCollecteStats(
                    ok=False,
                    cause_code=cause_code,
                    message_utilisateur=f"Collecte refusée par Meta : {msg}",
                    message_brut=f"Meta error {err.get('code')} : {msg}",
                    est_panne_passage=panne,
                )

            if isinstance(corps_node, dict) and isinstance(corps_node.get("followers_count"), int):
                valeurs.setdefault(date.today(), {})["followers"] = int(
                    corps_node["followers_count"]
                )

            # 2. Séries quotidiennes via /{id}/insights (noms d'API vérifiés 2025-2026)
            if plateforme.code == "facebook":
                metriques = "page_follows,page_media_view,page_total_media_view_unique,page_post_engagements"
                mapping = {
                    "page_follows": "followers",
                    "page_media_view": "views",
                    "page_total_media_view_unique": "reach",
                    "page_post_engagements": "interactions",
                }
            else:
                metriques = "reach,views,total_interactions"
                mapping = {
                    "reach": "reach",
                    "views": "views",
                    "total_interactions": "interactions",
                }

            rep_ins = await client.get(
                f"{base}/{version}/{account_external_id}/insights",
                params={
                    "metric": metriques,
                    "period": "day",
                    "since": debut,
                    "until": fin,
                    "access_token": jeton_appel,
                },
            )
            try:
                corps_ins = rep_ins.json() if rep_ins.content else {}
            except ValueError:
                corps_ins = {}
            brut_combine["insights"] = corps_ins

            # Quota ou panne : le passage échoue et sera repris. Les autres refus (mesure
            # retirée par Meta, par exemple) laissent les abonnés déjà lus.
            incident = _panne_passagere(rep_ins.status_code, corps_ins)
            if incident is not None:
                return ResultatCollecteStats(
                    ok=False,
                    cause_code=incident,
                    message_utilisateur="Meta ne répond pas pour l'instant. Réessayez plus tard.",
                    message_brut=f"HTTP {rep_ins.status_code} : {rep_ins.text[:300]}",
                    est_panne_passage=True,
                )

            if rep_ins.status_code == 200 and isinstance(corps_ins, dict):
                for item in corps_ins.get("data", []):
                    nom_api = item.get("name")
                    code_iagora = mapping.get(nom_api)
                    if not code_iagora:
                        continue
                    for pt in item.get("values", []):
                        v = pt.get("value")
                        if isinstance(v, (int, float)):
                            jour = _date_meta(pt.get("end_time"))
                            valeurs.setdefault(jour, {})[code_iagora] = int(v)

    except httpx.TimeoutException:
        return ResultatCollecteStats(
            ok=False,
            cause_code="platform_unavailable",
            message_utilisateur="Meta n'a pas répondu dans le délai imparti.",
            message_brut="Timeout HTTP lors de la collecte des statistiques Meta.",
            est_panne_passage=True,
        )
    except httpx.HTTPError as err:
        return ResultatCollecteStats(
            ok=False,
            cause_code="platform_unavailable",
            message_utilisateur="Impossible de joindre l'API Meta pour relever les statistiques.",
            message_brut=str(err),
            est_panne_passage=True,
        )

    nb_jours = len(valeurs)
    if nb_jours == 0:
        return ResultatCollecteStats(
            ok=True,
            message_utilisateur="Collecte terminée : aucune nouvelle donnée renvoyée par Meta.",
            valeurs_par_jour={},
            raw_response=brut_combine,
        )

    return ResultatCollecteStats(
        ok=True,
        message_utilisateur=f"Statistiques relevées auprès de {plateforme.label} ({nb_jours} jour(s) couvert(s)).",
        valeurs_par_jour=valeurs,
        raw_response=brut_combine,
    )


HASHTAG_RE = re.compile(r"#[\wÀ-ÿ-]+")


@dataclass
class PostMetaExterne:
    """Publication lue chez Meta avant insertion dans `social_posts`."""

    post_external_id: str
    permalink: str | None
    published_at: datetime | None
    title: str | None = None
    caption: str | None = None
    format_code: str = "image"
    media_url: str | None = None
    thumbnail_url: str | None = None
    hashtags: list[str] = field(default_factory=list)
    view_count: int = 0
    reaction_count: int = 0
    comment_count: int = 0
    share_count: int = 0


@dataclass
class ResultatImportPosts:
    """Résultat de la lecture des publications parues sur Meta."""

    ok: bool
    cause_code: str | None = None
    message_utilisateur: str = ""
    message_brut: str | None = None
    posts: list[PostMetaExterne] = field(default_factory=list)


def _horodatage_meta(valeur: str | None) -> datetime | None:
    if not valeur:
        return None
    try:
        # Meta renvoie parfois `+0000` sans deux-points (ex. 2026-11-18T09:30:00+0000).
        normalise = valeur.replace("Z", "+00:00")
        if len(normalise) >= 5 and normalise[-5] in ("+", "-") and normalise[-3] != ":":
            normalise = normalise[:-2] + ":" + normalise[-2:]
        return datetime.fromisoformat(normalise).astimezone(UTC)
    except ValueError:
        return None


def _entier_sur(valeur: Any) -> int:
    if isinstance(valeur, bool):
        return 0
    if isinstance(valeur, (int, float)):
        return max(0, int(valeur))
    return 0


def _extraire_hashtags(caption: str | None) -> list[str]:
    if not caption:
        return []
    return list(dict.fromkeys(HASHTAG_RE.findall(caption)))


def _construire_titre(caption: str | None, plateforme_label: str) -> str:
    if caption:
        for ligne in caption.splitlines():
            propre = ligne.strip()
            if propre:
                return propre[:117] + "…" if len(propre) > 120 else propre
    return f"Publication {plateforme_label}"


def _format_facebook(item: dict[str, Any]) -> str:
    attachments = item.get("attachments")
    if isinstance(attachments, dict):
        data = attachments.get("data")
        if isinstance(data, list) and data:
            premier = data[0] if isinstance(data[0], dict) else {}
            media_type = str(premier.get("media_type") or "").lower()
            att_type = str(premier.get("type") or "").lower()
            if "reel" in att_type:
                return "reel"
            if media_type == "video" or "video" in att_type:
                return "video"
            if media_type == "album" or "album" in att_type or "multi" in att_type:
                return "carousel"
            if media_type == "photo" or "photo" in att_type or "image" in att_type:
                return "image"

    status_type = str(item.get("status_type") or "").lower()
    if "video" in status_type:
        return "video"
    if "photo" in status_type:
        return "image"
    if item.get("full_picture"):
        return "image"
    return "text"


def _format_instagram(item: dict[str, Any]) -> str:
    product = str(item.get("media_product_type") or "").upper()
    if product == "REELS":
        return "reel"
    if product == "STORY":
        return "story"
    media_type = str(item.get("media_type") or "").upper()
    if media_type == "VIDEO":
        return "video"
    if media_type == "CAROUSEL_ALBUM":
        return "carousel"
    return "image"


def _parser_post_meta(item: dict[str, Any], plateforme: SocialPlatform) -> PostMetaExterne | None:
    ext_id = item.get("id")
    if not ext_id:
        return None

    if plateforme.code == "facebook":
        caption = (item.get("message") or item.get("story") or "").strip() or None
        fmt = _format_facebook(item)
        media_url = item.get("full_picture")
        thumbnail_url = media_url
        reactions_obj = item.get("reactions")
        reaction_count = (
            _entier_sur(reactions_obj.get("summary", {}).get("total_count"))
            if isinstance(reactions_obj, dict) and isinstance(reactions_obj.get("summary"), dict)
            else 0
        )
        comments_obj = item.get("comments")
        comment_count = (
            _entier_sur(comments_obj.get("summary", {}).get("total_count"))
            if isinstance(comments_obj, dict) and isinstance(comments_obj.get("summary"), dict)
            else 0
        )
        shares_obj = item.get("shares")
        share_count = _entier_sur(shares_obj.get("count")) if isinstance(shares_obj, dict) else 0
        view_count = 0
        permalink = item.get("permalink_url") or item.get("permalink")
        published_at = _horodatage_meta(item.get("created_time"))
    else:
        caption = (item.get("caption") or "").strip() or None
        fmt = _format_instagram(item)
        media_url = item.get("media_url")
        thumbnail_url = item.get("thumbnail_url") or media_url
        reaction_count = _entier_sur(item.get("like_count"))
        comment_count = _entier_sur(item.get("comments_count"))
        share_count = 0
        view_count = 0
        permalink = item.get("permalink")
        published_at = _horodatage_meta(item.get("timestamp"))

    return PostMetaExterne(
        post_external_id=str(ext_id),
        permalink=permalink,
        published_at=published_at,
        title=_construire_titre(caption, plateforme.label),
        caption=caption,
        format_code=fmt,
        media_url=media_url,
        thumbnail_url=thumbnail_url,
        hashtags=_extraire_hashtags(caption),
        view_count=view_count,
        reaction_count=reaction_count,
        comment_count=comment_count,
        share_count=share_count,
    )


async def importer_posts_meta(
    plateforme: SocialPlatform,
    account_external_id: str,
    access_token: str,
    limite: int = 50,
) -> ResultatImportPosts:
    """Lit les publications déjà parues sur une page Facebook ou un compte Instagram."""
    base = (plateforme.api_base_url or "https://graph.facebook.com").rstrip("/")
    version = (plateforme.api_version or "v26.0").strip("/")

    if plateforme.code == "facebook":
        rich_fb = (
            "id,permalink_url,created_time,message,story,full_picture,status_type,"
            "attachments{media_type,type},shares,"
            "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)"
        )
        medium_fb = "id,permalink_url,created_time,message,story,full_picture,status_type"
        basic_fb = "id,permalink_url,created_time"
        endpoints = [
            (f"{base}/{version}/{account_external_id}/published_posts", rich_fb),
            (f"{base}/{version}/{account_external_id}/published_posts", medium_fb),
            (f"{base}/{version}/{account_external_id}/published_posts", basic_fb),
            (f"{base}/{version}/{account_external_id}/posts", rich_fb),
            (f"{base}/{version}/{account_external_id}/posts", medium_fb),
            (f"{base}/{version}/{account_external_id}/posts", basic_fb),
        ]
    else:
        rich_ig = (
            "id,permalink,timestamp,caption,media_type,media_product_type,"
            "media_url,thumbnail_url,like_count,comments_count"
        )
        medium_ig = "id,permalink,timestamp,caption,media_type,media_url,thumbnail_url"
        basic_ig = "id,permalink,timestamp"
        endpoints = [
            (f"{base}/{version}/{account_external_id}/media", rich_ig),
            (f"{base}/{version}/{account_external_id}/media", medium_ig),
            (f"{base}/{version}/{account_external_id}/media", basic_ig),
        ]

    derniere_erreur: ResultatImportPosts | None = None

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDES) as client:
            jeton_appel = (
                await _resoudre_jeton_page_facebook(
                    client, base, version, account_external_id, access_token
                )
                if plateforme.code == "facebook"
                else access_token
            )
            urls_vides: set[str] = set()
            for idx, (url, fields) in enumerate(endpoints):
                if url in urls_vides:
                    continue
                rep = await client.get(
                    url,
                    params={"fields": fields, "limit": limite, "access_token": jeton_appel},
                )
                corps = rep.json() if rep.content else {}

                if rep.status_code >= 500:
                    return ResultatImportPosts(
                        ok=False,
                        cause_code="platform_unavailable",
                        message_utilisateur="Erreur temporaire côté Meta. Réessayez plus tard.",
                        message_brut=f"HTTP {rep.status_code} : {rep.text[:300]}",
                    )

                if rep.status_code >= 400 or "error" in corps:
                    err = corps.get("error", {}) if isinstance(corps, dict) else {}
                    cause_code, _ = _traduire_erreur_meta(err.get("code"), err.get("error_subcode"))
                    msg = err.get("message") or rep.text[:300]
                    derniere_erreur = ResultatImportPosts(
                        ok=False,
                        cause_code=cause_code,
                        message_utilisateur=f"Import refusé par Meta : {msg}",
                        message_brut=f"Meta error {err.get('code')} : {msg}",
                    )
                    continue

                donnees = corps.get("data", []) if isinstance(corps, dict) else []
                posts: list[PostMetaExterne] = []
                for item in donnees:
                    if not isinstance(item, dict):
                        continue
                    parsed = _parser_post_meta(item, plateforme)
                    if parsed is not None:
                        posts.append(parsed)

                est_dernier_endpoint = idx == len(endpoints) - 1
                if posts or est_dernier_endpoint:
                    return ResultatImportPosts(
                        ok=True,
                        message_utilisateur=f"{len(posts)} publication(s) lue(s) depuis {plateforme.label}.",
                        posts=posts,
                    )
                # Si `/published_posts` a réussi mais renvoyé 0 post, on passe directement à `/posts`.
                if plateforme.code == "facebook" and url.endswith("/published_posts"):
                    urls_vides.add(url)
                    continue
                return ResultatImportPosts(
                    ok=True,
                    message_utilisateur=f"Aucune publication trouvée sur {plateforme.label}.",
                    posts=[],
                )
    except httpx.TimeoutException:
        return ResultatImportPosts(
            ok=False,
            cause_code="platform_unavailable",
            message_utilisateur="Meta n'a pas répondu dans le délai imparti.",
            message_brut="Timeout HTTP lors de l'import des publications Meta.",
        )
    except httpx.HTTPError as err:
        return ResultatImportPosts(
            ok=False,
            cause_code="platform_unavailable",
            message_utilisateur="Impossible de joindre l'API Meta pour importer les publications.",
            message_brut=str(err),
        )

    return derniere_erreur or ResultatImportPosts(
        ok=True,
        message_utilisateur=f"Aucune publication trouvée sur {plateforme.label}.",
        posts=[],
    )
