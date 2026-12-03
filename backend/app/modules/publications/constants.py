"""Constantes du module Publications."""

# Statuts tels que la liste générale et ses écrans les connaissent (les statuts du cycle
# sont dans `cycle_constants.py` ; `cycle_resumes.py` fait la correspondance).
STATUT_DRAFT = "draft"
STATUT_REVIEW = "review"
STATUT_CHANGES_REQUESTED = "changes_requested"
STATUT_APPROVED = "approved"
STATUT_SCHEDULED = "scheduled"
STATUT_PUBLISHED = "published"
STATUT_PARTIALLY_PUBLISHED = "partiallyPublished"
STATUT_FAILED = "failed"
STATUT_WITHDRAWN = "withdrawn"

# Un envoi « en cours » plus ancien que cela est tenu pour interrompu (serveur arrêté).
DELAI_ENVOI_PERIME_MINUTES = 10

# Droits de la table `permissions`.
DROIT_LIRE = "read_publications"
DROIT_CREER = "create_publications"
DROIT_RELIRE = "review_publications"
DROIT_VALIDER_LES_SIENNES = "validate_own_publications"
