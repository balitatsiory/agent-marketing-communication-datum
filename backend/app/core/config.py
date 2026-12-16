"""Réglages de l'application, lus depuis .env via pydantic-settings.

Aucune variable d'environnement n'est lue ailleurs : tout passe par
`get_settings()`. Un réglage manquant ou incohérent empêche le démarrage plutôt
que de provoquer une panne plus tard, en pleine utilisation.
"""

from functools import lru_cache
from typing import Literal, Self

from cryptography.fernet import Fernet
from pydantic import PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "production"]


class Settings(BaseSettings):
    """Ensemble des réglages de l'API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # --- environnement ---
    ENVIRONMENT: Environment = "local"

    # --- base de données ---
    DATABASE_URL: PostgresDsn
    TEST_DATABASE_URL: PostgresDsn | None = None

    # --- sécurité ---
    JWT_SECRET_KEY: SecretStr
    ACCESS_TOKEN_MINUTES: int = 15
    REFRESH_TOKEN_DAYS: int = 7
    TOKEN_ENCRYPTION_KEY: SecretStr

    # --- interface web ---
    # Liste d'origines séparées par des virgules ; voir la propriété cors_origins.
    CORS_ORIGINS: str = ""
    # Adresse de l'application telle qu'un destinataire d'e-mail l'ouvre : les liens de
    # désinscription la reprennent. En production, ce doit être une adresse publique.
    PUBLIC_APP_URL: str = "http://localhost:4200"

    # --- connecteurs Meta (facultatifs : servent à appeler /debug_token) ---
    META_APP_ID: str = ""
    META_APP_SECRET: SecretStr | None = None
    # Jeton choisi par nous et recopié dans le tableau de bord Meta : il prouve que l'adresse du
    # webhook est la nôtre. Sans lui (et sans META_APP_SECRET), le webhook refuse tout.
    META_WEBHOOK_VERIFY_TOKEN: SecretStr | None = None
    # Les événements reçus portent des messages de personnes : ils sont effacés après ce délai.
    WEBHOOK_RETENTION_DAYS: int = 90
    # Messagerie : en simulation (par défaut), aucune réponse ne part vers Meta.
    MESSAGING_SIMULATION: bool = True
    # Délai avant la fermeture de la fenêtre de 24 h à partir duquel on prévient.
    MESSAGING_WINDOW_WARNING_HOURS: int = 4

    # --- connecteur LinkedIn (Community Management API) ---
    # Ceux de l'application du portail développeur LinkedIn. Vides : pas de connexion OAuth.
    LINKEDIN_CLIENT_ID: str = ""
    LINKEDIN_CLIENT_SECRET: SecretStr | None = None
    # Adresse de retour, à déclarer à l'identique dans le portail. Vide : déduite de
    # PUBLIC_APP_URL (`/reseaux/retour-linkedin`).
    LINKEDIN_REDIRECT_URI: str = ""
    # Demander une permission que l'application LinkedIn n'a pas fait échouer l'autorisation.
    LINKEDIN_SCOPES: str = "rw_organization_admin r_organization_social w_organization_social"

    # --- envoi des publications ---
    # Désactivé par défaut : tant qu'il l'est, rien ne part vers les réseaux et
    # l'interface le dit. Activé, une boucle du serveur envoie les publications
    # approuvées dont l'heure est venue.
    PUBLICATION_SENDING_ENABLED: bool = False
    PUBLICATION_DISPATCH_INTERVAL_SECONDS: int = 60

    # --- newsletters ---
    # Désactivé par défaut : sans cela, ni envoi programmé, ni rappel, ni nouvel essai, ni
    # confirmation d'inscription. Un envoi demandé à la main part toujours.
    NEWSLETTER_AUTOMATIC_SENDING: bool = False
    NEWSLETTER_INTERVAL_SECONDS: int = 60
    # Simulation : les messages sont écrits dans un dossier au lieu de partir.
    NEWSLETTER_SIMULATION: bool = False
    NEWSLETTER_SIMULATION_DIR: str = "var/courriels"

    # --- relevé quotidien des comptes sociaux ---
    # Désactivé par défaut : statistiques et publications parues ne se lisent qu'à la demande.
    # Activé, le serveur vérifie à chaque intervalle ce qui n'a pas été relevé dans la journée.
    SOCIAL_COLLECTION_ENABLED: bool = False
    SOCIAL_COLLECTION_INTERVAL_SECONDS: int = 3600

    # --- notifications ---
    # Fréquence de la veille (publication non validée à 24 h, données manquantes). Elle n'écrit
    # que des notifications : rien ne sort d'IAGORA.
    NOTIFICATION_CHECK_INTERVAL_SECONDS: int = 900

    # --- connecteur Zoom ---
    # Les identifiants des comptes vivent en base, chiffrés. Ces deux adresses
    # ne changent que pour pointer vers un simulateur de Zoom en développement.
    ZOOM_OAUTH_URL: str = "https://zoom.us/oauth/token"
    ZOOM_API_BASE_URL: str = "https://api.zoom.us/v2"

    # --- stockage des médias ---
    # « local » écrit dans un dossier du poste : c'est le mode des tests et du
    # développement, pour que la suite de tests ne dépende ni du réseau ni
    # d'identifiants Cloudflare. « r2 » est le mode réel.
    STORAGE_BACKEND: Literal["local", "r2"] = "local"
    STORAGE_LOCAL_DIR: str = "var/medias"

    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: SecretStr | None = None
    R2_SECRET_ACCESS_KEY: SecretStr | None = None
    R2_BUCKET: str = ""
    # Domaine public du seau. La conception sert les médias par URL publique :
    # aucune signature n'est donc nécessaire en lecture.
    R2_PUBLIC_BASE_URL: str = ""

    # --- limites des médias ---
    # 8 Mo est le plafond de ce qui est RANGÉ : au-delà, l'image est compressée
    # pour y revenir, elle n'est pas refusée (architecture v1.4 du 21/10/2026).
    MEDIA_MAX_STORED_BYTES: int = 8 * 1024 * 1024
    # Garde-fou de SOUMISSION, au-delà duquel le dépôt est refusé sans être lu
    # jusqu'au bout. Repris du même document, où il porte la mention « à valider ».
    MEDIA_MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024
    # 36 millions de pixels : limite du même document, reprise de LinkedIn.
    MEDIA_MAX_PIXELS: int = 36_000_000

    @property
    def cors_origins(self) -> list[str]:
        """Origines autorisées, converties depuis la chaîne séparée par des virgules."""
        return [origine.strip() for origine in self.CORS_ORIGINS.split(",") if origine.strip()]

    @property
    def linkedin_configure(self) -> bool:
        secret = self.LINKEDIN_CLIENT_SECRET
        return bool(self.LINKEDIN_CLIENT_ID and secret and secret.get_secret_value())

    @property
    def linkedin_redirect_uri(self) -> str:
        return self.LINKEDIN_REDIRECT_URI or (
            f"{self.PUBLIC_APP_URL.rstrip('/')}/reseaux/retour-linkedin"
        )

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @model_validator(mode="after")
    def verifier_coherence(self) -> Self:
        """Refuse une configuration incomplète ou restée aux valeurs d'exemple.

        Mieux vaut échouer au démarrage, avec un message clair, qu'au premier usage :
        une clé Fernet invalide ne se verrait qu'au moment de chiffrer un secret de
        plateforme, des semaines plus tard.
        """
        if self.JWT_SECRET_KEY.get_secret_value().startswith("a-remplacer"):
            raise ValueError(
                "JWT_SECRET_KEY a gardé sa valeur d'exemple. Générer une clé avec :\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )

        # Une clé Fernet est faite de 32 octets encodés en base64 url-safe, soit
        # 44 caractères. On le vérifie ici plutôt que de le découvrir plus tard.
        cle = self.TOKEN_ENCRYPTION_KEY.get_secret_value()
        try:
            Fernet(cle.encode("utf-8"))
        except (ValueError, TypeError) as erreur:
            raise ValueError(
                "TOKEN_ENCRYPTION_KEY n'est pas une clé Fernet valide. La générer avec :\n"
                '  python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ) from erreur

        if self.ACCESS_TOKEN_MINUTES < 1:
            raise ValueError("ACCESS_TOKEN_MINUTES doit valoir au moins 1.")
        if self.REFRESH_TOKEN_DAYS < 1:
            raise ValueError("REFRESH_TOKEN_DAYS doit valoir au moins 1.")
        if self.PUBLICATION_DISPATCH_INTERVAL_SECONDS < 1:
            raise ValueError("PUBLICATION_DISPATCH_INTERVAL_SECONDS doit valoir au moins 1.")
        if self.SOCIAL_COLLECTION_INTERVAL_SECONDS < 1:
            raise ValueError("SOCIAL_COLLECTION_INTERVAL_SECONDS doit valoir au moins 1.")
        if self.WEBHOOK_RETENTION_DAYS < 1:
            raise ValueError("WEBHOOK_RETENTION_DAYS doit valoir au moins 1.")
        if not 1 <= self.MESSAGING_WINDOW_WARNING_HOURS <= 23:
            raise ValueError("MESSAGING_WINDOW_WARNING_HOURS doit être entre 1 et 23.")
        if self.NOTIFICATION_CHECK_INTERVAL_SECONDS < 1:
            raise ValueError("NOTIFICATION_CHECK_INTERVAL_SECONDS doit valoir au moins 1.")

        # Un dépôt qui échouerait faute d'identifiants se verrait au premier
        # fichier envoyé, en pleine utilisation. On le refuse au démarrage.
        if self.STORAGE_BACKEND == "r2":
            manquants = [
                nom
                for nom, valeur in (
                    ("R2_ACCOUNT_ID", self.R2_ACCOUNT_ID),
                    ("R2_ACCESS_KEY_ID", self.R2_ACCESS_KEY_ID),
                    ("R2_SECRET_ACCESS_KEY", self.R2_SECRET_ACCESS_KEY),
                    ("R2_BUCKET", self.R2_BUCKET),
                )
                if not valeur
            ]
            if manquants:
                raise ValueError(
                    "STORAGE_BACKEND vaut « r2 » mais ces réglages manquent : "
                    + ", ".join(manquants)
                    + ". Les créer dans le tableau de bord Cloudflare, section R2 "
                    "puis « Manage R2 API Tokens »."
                )

            # Confusion fréquente : l'adresse S3 du compte n'est pas l'adresse
            # publique du seau. La première n'accepte que des requêtes signées
            # et porte le nom du seau dans son chemin ; la seconde est servie en
            # lecture anonyme et ne le porte pas. Comme url_publique() colle la
            # clé derrière cette base, s'y tromper produit des URL de média en
            # erreur 401, visibles seulement dans le navigateur de l'utilisateur.
            # Un nom de seau S3 ne contient pas de « / ». Colle tel quel dans
            # l'appel boto3, il produirait une requete refusee des le premier
            # depot. Faute facile quand on recopie un chemin du tableau de bord.
            if "/" in self.R2_BUCKET:
                raise ValueError(
                    "R2_BUCKET doit porter le seul nom du seau, sans « / » : "
                    f"lu « {self.R2_BUCKET} »."
                )

            if "r2.cloudflarestorage.com" in self.R2_PUBLIC_BASE_URL:
                raise ValueError(
                    "R2_PUBLIC_BASE_URL porte l'adresse S3 du compte "
                    "(r2.cloudflarestorage.com), qui n'est pas publique. Y mettre "
                    "l'URL de développement publique du seau (R2 > le seau > "
                    "Settings > Public Development URL) ou son domaine personnalisé."
                )

        # Ces adresses reçoivent le Client Secret et les jetons : en production,
        # elles ne désignent que Zoom.
        if self.is_production and not (
            self.ZOOM_OAUTH_URL.startswith("https://zoom.us/")
            and self.ZOOM_API_BASE_URL.startswith("https://api.zoom.us/")
        ):
            raise ValueError("En production, ZOOM_OAUTH_URL et ZOOM_API_BASE_URL visent zoom.us.")

        if self.MEDIA_MAX_STORED_BYTES > self.MEDIA_MAX_UPLOAD_BYTES:
            raise ValueError(
                "MEDIA_MAX_STORED_BYTES dépasse MEDIA_MAX_UPLOAD_BYTES : un fichier "
                "serait refusé à la soumission avant d'avoir pu être compressé."
            )

        return self

    @property
    def r2_endpoint_url(self) -> str:
        """Adresse S3 du compte R2.

        R2 n'a pas de régions : boto3 en exige une, elle vaut « auto » et
        n'est pas utilisée.
        """
        return f"https://{self.R2_ACCOUNT_ID}.r2.cloudflarestorage.com"


@lru_cache
def get_settings() -> Settings:
    """Renvoie les réglages, lus une seule fois puis conservés en mémoire."""
    # Les valeurs viennent de l'environnement, pas d'arguments : mypy l'ignore.
    return Settings()  # type: ignore[call-arg]
