"""Point d'entrée de l'API IAGORA.

Assemble l'application : réglages, CORS, gestion des erreurs, routeurs, et le
point de contrôle /health.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from app.api.v1 import api_v1_router
from app.core.config import Settings, get_settings
from app.core.database import SessionFactory, check_database
from app.core.errors import envelopper_les_erreurs_inattendues, register_error_handlers

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

# Temps laissé à un envoi de publication en cours pour finir, à l'arrêt du serveur.
DELAI_ARRET_ENVOI_SECONDES = 60

DESCRIPTION = """
API de la plateforme **IAGORA** — agent IA de marketing et communication
digitale de DATUM Academy.

### Tester depuis cette page

1. Appeler `POST /api/v1/auth/login` avec une adresse et un mot de passe.
2. Copier le champ `access_token` de la réponse.
3. Cliquer sur **Authorize**, en haut à droite, et le coller.
4. Les points d'entrée marqués d'un cadenas deviennent utilisables.

Le jeton d'accès dure 15 minutes. Passé ce délai, `POST /api/v1/auth/refresh`
en fournit un nouveau à partir du jeton de renouvellement.

### Tester depuis EchoAPI ou Postman

Importer la spécification : `/openapi.json`.

### Conventions

* Les dates sont en **UTC**, au format ISO 8601, avec le `Z` final.
* Les listes sont paginées : `?page=1&size=50`, et la réponse porte
  `items`, `total`, `page`, `size`, `pages`.
* Les erreurs ont toutes la même forme :
  `{"error": {"code": "not_found", "message": "…"}}` — `code` est stable et en
  anglais, `message` est en français et destiné à l'affichage.
"""

TAGS = [
    {
        "name": "technique",
        "description": "Points de contrôle de l'API.",
    },
    {
        "name": "reseaux-sociaux",
        "description": (
            "Plateformes, états, raccordement, vérification Meta Graph API et "
            "débranchement des comptes réseaux sociaux (module 05)."
        ),
    },
]


class HealthResponse(BaseModel):
    """Réponse du point de contrôle."""

    status: str
    environment: str
    database: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construit l'application. Les tests peuvent passer d'autres réglages."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def cycle_de_vie(_: FastAPI) -> AsyncIterator[None]:
        # L'envoi des publications échues ne tourne que s'il est activé : par défaut,
        # rien ne part vers les réseaux (voir `PUBLICATION_SENDING_ENABLED`).
        tache: asyncio.Task[None] | None = None
        arret = asyncio.Event()
        if settings.PUBLICATION_SENDING_ENABLED and settings.ENVIRONMENT != "test":
            from app.modules.publications.cycle_envoi import boucle

            tache = asyncio.create_task(
                boucle(SessionFactory, settings.PUBLICATION_DISPATCH_INTERVAL_SECONDS, arret)
            )
        tache_newsletters: asyncio.Task[None] | None = None
        if settings.NEWSLETTER_AUTOMATIC_SENDING and settings.ENVIRONMENT != "test":
            from app.modules.newsletter.automatisation import boucle as boucle_newsletters

            tache_newsletters = asyncio.create_task(
                boucle_newsletters(SessionFactory, settings.NEWSLETTER_INTERVAL_SECONDS, arret)
            )
        tache_releves: asyncio.Task[None] | None = None
        if settings.SOCIAL_COLLECTION_ENABLED and settings.ENVIRONMENT != "test":
            from app.modules.social_accounts.collecte import boucle as boucle_releves

            tache_releves = asyncio.create_task(
                boucle_releves(SessionFactory, settings.SOCIAL_COLLECTION_INTERVAL_SECONDS, arret)
            )
        # Un jeton LinkedIn expire, même saisi à la main : la surveillance des échéances ne
        # dépend ni du relevé quotidien ni des identifiants OAuth.
        tache_linkedin: asyncio.Task[None] | None = None
        if settings.ENVIRONMENT != "test":
            from app.modules.social_accounts.linkedin_connexion import boucle as boucle_linkedin

            tache_linkedin = asyncio.create_task(
                boucle_linkedin(SessionFactory, settings.SOCIAL_COLLECTION_INTERVAL_SECONDS, arret)
            )
        tache_veille: asyncio.Task[None] | None = None
        if settings.ENVIRONMENT != "test":
            from app.modules.notifications.veille import boucle as boucle_veille

            tache_veille = asyncio.create_task(
                boucle_veille(
                    SessionFactory,
                    settings.NOTIFICATION_CHECK_INTERVAL_SECONDS,
                    arret,
                    releves_actifs=settings.SOCIAL_COLLECTION_ENABLED,
                )
            )
        try:
            yield
        finally:
            arret.set()
            if tache_veille is not None:
                try:
                    await asyncio.wait_for(tache_veille, timeout=DELAI_ARRET_ENVOI_SECONDES)
                except TimeoutError:
                    logger.warning("La veille des notifications n'a pas fini à l'arrêt.")
                except Exception:
                    logger.exception("La veille des notifications s'est arrêtée en erreur.")
            if tache_linkedin is not None:
                try:
                    await asyncio.wait_for(tache_linkedin, timeout=DELAI_ARRET_ENVOI_SECONDES)
                except TimeoutError:
                    logger.warning("Un renouvellement LinkedIn n'a pas fini à l'arrêt du serveur.")
                except Exception:
                    logger.exception("Le renouvellement LinkedIn s'est arrêté en erreur.")
            if tache_releves is not None:
                try:
                    await asyncio.wait_for(tache_releves, timeout=DELAI_ARRET_ENVOI_SECONDES)
                except TimeoutError:
                    logger.warning("Un relevé de compte n'a pas fini à l'arrêt du serveur.")
                except Exception:
                    logger.exception("Le relevé des comptes s'est arrêté en erreur.")
            if tache_newsletters is not None:
                try:
                    await asyncio.wait_for(tache_newsletters, timeout=DELAI_ARRET_ENVOI_SECONDES)
                except TimeoutError:
                    logger.warning("Un envoi de newsletter n'a pas fini à l'arrêt du serveur.")
                except Exception:
                    logger.exception("L'envoi des newsletters s'est arrêté en erreur.")
            if tache is not None:
                # On laisse finir l'envoi en cours plutôt que de l'interrompre : un envoi
                # coupé après l'acceptation par le réseau ne serait pas enregistré.
                arret.set()
                try:
                    await asyncio.wait_for(tache, timeout=DELAI_ARRET_ENVOI_SECONDES)
                except TimeoutError:
                    logger.warning("Un envoi de publication n'a pas fini à l'arrêt du serveur.")
                except Exception:
                    logger.exception("Le répartiteur de publications s'est arrêté en erreur.")

    app = FastAPI(
        lifespan=cycle_de_vie,
        title="IAGORA API",
        version="0.1.0",
        summary="Agent IA de marketing et communication digitale — DATUM Academy.",
        description=DESCRIPTION,
        openapi_tags=TAGS,
        contact={"name": "DATUM Academy", "url": "https://datumacademy.com"},
        # La documentation générée n'est pas exposée en production.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        swagger_ui_parameters={
            # Les sections restent repliées : la liste reste lisible quand les
            # seize modules seront là.
            "docExpansion": "none",
            "filter": True,
            "persistAuthorization": True,
            "displayRequestDuration": True,
        },
    )

    # L'ORDRE COMPTE. Starlette place le dernier intergiciel ajouté le plus à
    # l'EXTÉRIEUR. L'enveloppe d'erreur est donc ajoutée d'abord, et le CORS
    # ensuite : une réponse 500 traverse ainsi la couche CORS et porte son
    # en-tête. Dans l'autre sens, le navigateur annoncerait « CORS Missing
    # Allow Origin » à chaque panne de l'API, en masquant la vraie cause.
    app.middleware("http")(envelopper_les_erreurs_inattendues)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_error_handlers(app)
    app.include_router(api_v1_router, prefix="/api/v1")

    @app.get("/", include_in_schema=False)
    async def racine() -> Response:
        """Redirige vers la documentation.

        Sans cela, ouvrir http://localhost:8000 renvoie « 404 Not Found » et
        laisse croire que l'API n'a pas démarré. En production, où /docs est
        désactivé, on renvoie les informations utiles en JSON.
        """
        if settings.is_production:
            return JSONResponse({"name": "IAGORA API", "version": app.version, "health": "/health"})
        return RedirectResponse("/docs")

    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["technique"],
        summary="État de l'API et de sa base",
        responses={503: {"description": "La base de données ne répond pas."}},
    )
    async def health() -> JSONResponse:
        """Indique si l'API et sa base répondent.

        Renvoie 503 quand la base est injoignable : l'API est alors démarrée mais
        incapable de travailler, et un orchestrateur doit le savoir.
        """
        base_ok = await check_database()
        corps = HealthResponse(
            status="ok" if base_ok else "degraded",
            environment=settings.ENVIRONMENT,
            database="ok" if base_ok else "unreachable",
        )
        code = status.HTTP_200_OK if base_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=code, content=corps.model_dump())

    _ = (racine, health)

    logger.info("API IAGORA démarrée · environnement=%s", settings.ENVIRONMENT)
    return app


app = create_app()
