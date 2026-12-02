"""Constantes du module Publications et validation."""

FORMATS_VALIDES = (
    "reel",
    "video",
    "image",
    "carousel",
    "story",
    "document",
    "text",
)

STATUT_DRAFT = "draft"
STATUT_REVIEW = "review"
STATUT_CHANGES_REQUESTED = "changes_requested"
STATUT_APPROVED = "approved"
STATUT_SCHEDULED = "scheduled"
STATUT_PUBLISHED = "published"
STATUT_PARTIALLY_PUBLISHED = "partiallyPublished"
STATUT_FAILED = "failed"
STATUT_WITHDRAWN = "withdrawn"

STATUTS_VALIDES = (
    STATUT_DRAFT,
    STATUT_REVIEW,
    STATUT_CHANGES_REQUESTED,
    STATUT_APPROVED,
    STATUT_SCHEDULED,
    STATUT_PUBLISHED,
    STATUT_PARTIALLY_PUBLISHED,
    STATUT_FAILED,
    STATUT_WITHDRAWN,
)

EVENT_CREATED = "created"
EVENT_SUBMITTED = "submitted"
EVENT_COMMENT = "comment"
EVENT_CHANGES_REQUESTED = "changes_requested"
EVENT_APPROVED = "approved"
EVENT_SCHEDULED = "scheduled"
EVENT_MODIFIED = "modified"
EVENT_PUBLISHED = "published"
EVENT_FAILED = "failed"
EVENT_WITHDRAWN = "withdrawn"

EVENTS_VALIDES = (
    EVENT_CREATED,
    EVENT_SUBMITTED,
    EVENT_COMMENT,
    EVENT_CHANGES_REQUESTED,
    EVENT_APPROVED,
    EVENT_SCHEDULED,
    EVENT_MODIFIED,
    EVENT_PUBLISHED,
    EVENT_FAILED,
    EVENT_WITHDRAWN,
)

ENVOI_EN_ATTENTE = "pending"
# Envoi parti : tant qu'une ligne est dans cet état, personne d'autre n'envoie la publication.
ENVOI_EN_COURS = "sending"
ENVOI_PUBLIE = "published"
ENVOI_ECHEC = "failed"
# Le réseau a peut-être reçu la publication (délai dépassé, serveur arrêté en plein envoi) :
# jamais relancé tout seul, l'utilisateur vérifie la Page avant de relancer.
ENVOI_INCERTAIN = "unknown"
ENVOI_ANNULE = "cancelled"

ENVOI_STATUTS_VALIDES = (
    ENVOI_EN_ATTENTE,
    ENVOI_EN_COURS,
    ENVOI_PUBLIE,
    ENVOI_ECHEC,
    ENVOI_INCERTAIN,
    ENVOI_ANNULE,
)

# Un envoi « en cours » plus ancien que cela est tenu pour interrompu (serveur arrêté).
DELAI_ENVOI_PERIME_MINUTES = 10

# Droits de la table `permissions`.
DROIT_LIRE = "read_publications"
DROIT_CREER = "create_publications"
DROIT_RELIRE = "review_publications"
DROIT_PUBLIER = "publish_publications"
DROIT_VALIDER_LES_SIENNES = "validate_own_publications"

# Une publication à ces statuts est close : plus de modification.
STATUTS_FINAUX = (STATUT_PUBLISHED, STATUT_PARTIALLY_PUBLISHED, STATUT_WITHDRAWN)
# Ces statuts permettent encore de renoncer à l'envoi.
STATUTS_RETIRABLES = (
    STATUT_DRAFT,
    STATUT_REVIEW,
    STATUT_CHANGES_REQUESTED,
    STATUT_APPROVED,
    STATUT_SCHEDULED,
    STATUT_FAILED,
)
