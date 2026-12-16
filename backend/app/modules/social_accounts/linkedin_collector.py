"""Lecture d'une Page LinkedIn : vérification, statistiques et publications parues.

Les trois fonctions ont la même signature et le même type de retour que leurs équivalents
Meta (`verifier`, `stats_collector`) : le service choisit selon le réseau, sans autre cas.
"""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts import linkedin_api as api
from app.modules.social_accounts.stats_collector import (
    PostMetaExterne,
    ResultatCollecteStats,
    ResultatImportPosts,
    _construire_titre,
    _entier_sur,
    _extraire_hashtags,
)
from app.modules.social_accounts.verifier import ResultatVerification

# Ce que la lecture exige. `w_organization_social` ne servira qu'à la publication.
PERMISSIONS_LINKEDIN = frozenset({"rw_organization_admin", "r_organization_social"})
# Les statistiques d'une publication se demandent par paquets, pour des adresses courtes.
_TAILLE_PAQUET = 20
_COMPTEURS = ("impressionCount", "likeCount", "commentCount", "shareCount")
# LinkedIn ne remonte pas au-delà de douze mois.
_JOURS_MAXIMUM = 365


# --- vérification ----------------------------------------------------------------


async def verifier_compte_linkedin(
    plateforme: SocialPlatform, account_external_id: str, access_token: str
) -> ResultatVerification:
    """Le jeton est-il valide, et son auteur administre-t-il toujours cette Page ?"""
    numero = api.numero_organisation(account_external_id)
    scopes: list[str] | None = None
    expiration: datetime | None = None

    try:
        async with api.nouveau_client() as client:
            etat = await api.introspecter(client, access_token)
            if etat is not None:
                if etat.get("active") is not True:
                    revoque = etat.get("status") == "revoked"
                    return ResultatVerification(
                        valide=False,
                        cause_code="token_revoked" if revoque else "token_expired",
                        message_utilisateur="LinkedIn indique que ce jeton n'est plus valide.",
                        message_brut=f"Introspection : {etat.get('status') or 'inactive'}",
                    )
                scopes = api.separer_scopes(etat.get("scope")) or None
                fin = etat.get("expires_at")
                if isinstance(fin, int) and fin > 0:
                    expiration = datetime.fromtimestamp(fin, tz=UTC)

            roles = await api.roles_sur_les_pages(client, plateforme, access_token)
            if api.ROLE_ADMINISTRATEUR not in roles.get(numero, set()):
                message = (
                    "La personne qui a autorisé l'accès n'est pas super administratrice "
                    f"de la Page {numero}."
                )
                return ResultatVerification(
                    valide=False,
                    cause_code="permission_missing",
                    message_utilisateur=message,
                    message_brut=message,
                    permissions_accordees=scopes,
                    expiration_jeton=expiration,
                )
            fiche = await api.fiche_page(client, plateforme, numero, access_token)
    except api.LinkedinError as err:
        return ResultatVerification(
            valide=False,
            cause_code=err.cause_code,
            message_utilisateur=err.message,
            message_brut=err.brut,
            est_panne_passage=err.passagere,
        )

    nom = api.nom_de_page(fiche, numero)
    manquantes = sorted(PERMISSIONS_LINKEDIN - set(scopes)) if scopes is not None else []
    resultat = ResultatVerification(
        valide=not manquantes,
        nom_plateforme=nom,
        handle_plateforme=fiche.get("vanityName"),
        url_plateforme=api.adresse_de_page(fiche),
        permissions_accordees=scopes,
        expiration_jeton=expiration,
        permissions_manquantes=manquantes,
    )
    if manquantes:
        liste = ", ".join(manquantes)
        resultat.cause_code = "permission_missing"
        resultat.message_utilisateur = f"Jeton valide, mais des permissions manquent : {liste}."
        resultat.message_brut = f"Permissions manquantes : {liste}"
    else:
        resultat.message_utilisateur = f"Connexion vérifiée auprès de {plateforme.label} ({nom})."
    return resultat


# --- statistiques ----------------------------------------------------------------


def _millisecondes(instant: datetime) -> int:
    return int(instant.timestamp() * 1000)


def _mesures_du_jour(totaux: dict[str, Any]) -> dict[str, int]:
    """Traduit `totalShareStatistics` dans les mesures d'IAGORA (voir la migration 0004)."""
    mesures: dict[str, int] = {}
    if "uniqueImpressionsCount" in totaux:
        mesures["reach"] = _entier_sur(totaux.get("uniqueImpressionsCount"))
    if "impressionCount" in totaux:
        mesures["views"] = _entier_sur(totaux.get("impressionCount"))
    parts = [
        totaux[c] for c in ("likeCount", "commentCount", "shareCount", "clickCount") if c in totaux
    ]
    if parts:
        # Un jour peut être négatif (mentions « J'aime » retirées) : la base refuse le signe.
        mesures["interactions"] = max(0, sum(int(v) for v in parts if isinstance(v, (int, float))))
    return mesures


async def collecter_statistiques_linkedin(
    plateforme: SocialPlatform, account_external_id: str, access_token: str, jours: int = 30
) -> ResultatCollecteStats:
    """Abonnés du jour, puis impressions, portée et interactions jour par jour."""
    urn = api.urn_organisation(account_external_id)
    minuit = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    debut = minuit - timedelta(days=min(jours, _JOURS_MAXIMUM))
    valeurs: dict[date, dict[str, int]] = {}
    brut: dict[str, Any] = {}

    try:
        async with api.nouveau_client() as client:
            abonnes = await api.lire(
                client,
                plateforme,
                f"networkSizes/{api.encoder(urn)}?edgeType=COMPANY_FOLLOWED_BY_MEMBER",
                access_token,
            )
            brut["networkSizes"] = abonnes
            if isinstance(abonnes.get("firstDegreeSize"), int):
                valeurs.setdefault(date.today(), {})["followers"] = abonnes["firstDegreeSize"]

            partages = await api.lire(
                client,
                plateforme,
                "organizationalEntityShareStatistics?q=organizationalEntity"
                f"&organizationalEntity={api.encoder(urn)}"
                f"&timeIntervals=(timeRange:(start:{_millisecondes(debut)},"
                f"end:{_millisecondes(minuit)}),timeGranularityType:DAY)",
                access_token,
            )
            brut["shareStatistics"] = partages
    except api.LinkedinError as err:
        return ResultatCollecteStats(
            ok=False,
            cause_code=err.cause_code,
            message_utilisateur=err.message,
            message_brut=err.brut,
            est_panne_passage=err.passagere,
        )

    for element in partages.get("elements") or []:
        if not isinstance(element, dict):
            continue
        depart = (element.get("timeRange") or {}).get("start")
        totaux = element.get("totalShareStatistics")
        if not isinstance(depart, int) or not isinstance(totaux, dict):
            continue
        mesures = _mesures_du_jour(totaux)
        if mesures:
            jour = datetime.fromtimestamp(depart / 1000, tz=UTC).date()
            valeurs.setdefault(jour, {}).update(mesures)

    return ResultatCollecteStats(
        ok=True,
        message_utilisateur=(
            f"Statistiques {plateforme.label} relevées ({len(valeurs)} jour(s) couvert(s))."
            if valeurs
            else "Collecte terminée : aucune nouvelle donnée renvoyée par LinkedIn."
        ),
        valeurs_par_jour=valeurs,
        raw_response=brut,
    )


# --- publications parues ---------------------------------------------------------

_HASHTAG_LINKEDIN = re.compile(r"\{hashtag\|\\?([#\uFF03])\|([^}]*)\}")
_MENTION_LINKEDIN = re.compile(r"@\[((?:\\.|[^\]\\])*)\]\(urn:li:[^)]*\)")
_ECHAPPEMENT = re.compile(r"\\([\\|{}@\[\]()<>#*_~])")


def texte_lisible(commentaire: str) -> str:
    """Ôte la notation « little text » de LinkedIn : hashtags, mentions et échappements."""
    texte = _HASHTAG_LINKEDIN.sub(lambda m: f"#{m.group(2)}", commentaire)
    texte = _MENTION_LINKEDIN.sub(lambda m: m.group(1), texte)
    return _ECHAPPEMENT.sub(r"\1", texte)


def _format_et_image(contenu: Any) -> tuple[str, str | None]:
    """Le format IAGORA d'une publication, et l'URN de l'image à montrer s'il y en a une."""
    if not isinstance(contenu, dict):
        return "text", None
    plusieurs = contenu.get("multiImage")
    if isinstance(plusieurs, dict):
        images = plusieurs.get("images") or []
        premiere = images[0].get("id") if images and isinstance(images[0], dict) else None
        return "carousel", premiere
    media = contenu.get("media")
    if isinstance(media, dict):
        identifiant = str(media.get("id") or "")
        if identifiant.startswith("urn:li:video:"):
            return "video", None
        if identifiant.startswith("urn:li:document:"):
            return "document", None
        if identifiant.startswith("urn:li:image:"):
            return "image", identifiant
    article = contenu.get("article")
    if isinstance(article, dict):
        vignette = article.get("thumbnail")
        return "text", vignette if isinstance(vignette, str) else None
    return "text", None


def _paquets(elements: list[str]) -> list[list[str]]:
    return [elements[i : i + _TAILLE_PAQUET] for i in range(0, len(elements), _TAILLE_PAQUET)]


async def _statistiques_des_publications(
    client: httpx.AsyncClient,
    plateforme: SocialPlatform,
    organisation: str,
    urns: list[str],
    jeton: str,
) -> dict[str, dict[str, Any]]:
    """URN → compteurs. Une publication absente du résultat n'a pas pu être lue.

    Un refus ici ne fait pas échouer l'import : les compteurs déjà connus restent.
    """
    base = (
        "organizationalEntityShareStatistics?q=organizationalEntity"
        f"&organizationalEntity={api.encoder(organisation)}"
    )
    compteurs: dict[str, dict[str, Any]] = {}
    for sorte, champ in (("share", "share"), ("ugcPost", "ugcPost")):
        for paquet in _paquets([u for u in urns if u.startswith(f"urn:li:{sorte}:")]):
            if sorte == "share":
                filtre = f"&shares={api.liste_restli(paquet)}"
            else:
                # La documentation demande la forme indexée pour les `ugcPosts`.
                filtre = "".join(f"&ugcPosts[{i}]={api.encoder(u)}" for i, u in enumerate(paquet))
            try:
                corps = await api.lire(client, plateforme, base + filtre, jeton)
            except api.LinkedinError:
                continue
            # LinkedIn omet les publications sans aucune activité : elles sont à zéro.
            compteurs.update({urn: dict.fromkeys(_COMPTEURS, 0) for urn in paquet})
            for element in corps.get("elements") or []:
                if isinstance(element, dict) and element.get(champ) in compteurs:
                    compteurs[element[champ]] = element.get("totalShareStatistics") or {}
    return compteurs


async def _adresses_des_images(
    client: httpx.AsyncClient, plateforme: SocialPlatform, urns: list[str], jeton: str
) -> dict[str, str]:
    """URN d'image → adresse de téléchargement, provisoire : relue à chaque import."""
    adresses: dict[str, str] = {}
    for paquet in _paquets(urns):
        try:
            corps = await api.lire(
                client,
                plateforme,
                f"images?ids={api.liste_restli(paquet)}",
                jeton,
                methode_restli="BATCH_GET",
            )
        except api.LinkedinError:
            continue
        for urn, image in (corps.get("results") or {}).items():
            adresse = image.get("downloadUrl") if isinstance(image, dict) else None
            if isinstance(adresse, str):
                adresses[urn] = adresse
    return adresses


def _est_parue(element: Any) -> bool:
    """Une publication visible de la Page : ni brouillon, ni contenu réservé à la publicité."""
    return (
        isinstance(element, dict)
        and isinstance(element.get("id"), str)
        and element.get("lifecycleState", "PUBLISHED") == "PUBLISHED"
        and (element.get("distribution") or {}).get("feedDistribution") != "NONE"
    )


async def importer_posts_linkedin(
    plateforme: SocialPlatform, account_external_id: str, access_token: str, limite: int = 50
) -> ResultatImportPosts:
    """Lit les dernières publications de la Page, avec leurs compteurs."""
    organisation = api.urn_organisation(account_external_id)
    try:
        async with api.nouveau_client() as client:
            elements: list[dict[str, Any]] = []
            async for page in api.parcourir(
                client,
                plateforme,
                f"posts?author={api.encoder(organisation)}&q=author&sortBy=LAST_MODIFIED",
                access_token,
                taille=limite,
                methode_restli="FINDER",
            ):
                elements += [e for e in page if _est_parue(e)]
                if len(elements) >= limite:
                    break
            elements = elements[:limite]
            lectures = [(e, *_format_et_image(e.get("content"))) for e in elements]
            compteurs = await _statistiques_des_publications(
                client, plateforme, organisation, [e["id"] for e in elements], access_token
            )
            images = await _adresses_des_images(
                client, plateforme, [image for _, _, image in lectures if image], access_token
            )
    except api.LinkedinError as err:
        return ResultatImportPosts(
            ok=False,
            cause_code=err.cause_code,
            message_utilisateur=err.message,
            message_brut=err.brut,
        )

    posts: list[PostMetaExterne] = []
    for element, format_code, image in lectures:
        urn = element["id"]
        texte = texte_lisible(str(element.get("commentary") or "")).strip() or None
        parution = element.get("publishedAt") or element.get("createdAt")
        totaux = compteurs.get(urn)

        # Un champ absent d'un élément par ailleurs présent reste inconnu.
        def compteur(champ: str, totaux: dict[str, Any] | None = totaux) -> int | None:
            return _entier_sur(totaux[champ]) if totaux and champ in totaux else None

        adresse = images.get(image) if image else None
        posts.append(
            PostMetaExterne(
                post_external_id=urn,
                permalink=f"https://www.linkedin.com/feed/update/{urn}/",
                published_at=(
                    datetime.fromtimestamp(parution / 1000, tz=UTC)
                    if isinstance(parution, int)
                    else None
                ),
                title=_construire_titre(texte, plateforme.label),
                caption=texte,
                format_code=format_code,
                media_url=adresse,
                thumbnail_url=adresse,
                hashtags=_extraire_hashtags(texte),
                view_count=compteur("impressionCount"),
                reaction_count=compteur("likeCount"),
                comment_count=compteur("commentCount"),
                share_count=compteur("shareCount"),
            )
        )

    return ResultatImportPosts(
        ok=True,
        message_utilisateur=f"{len(posts)} publication(s) lue(s) depuis {plateforme.label}.",
        posts=posts,
    )
