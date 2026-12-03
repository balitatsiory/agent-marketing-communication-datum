"""Codes du cycle de vie des publications (lot P2), tels que la migration 0021 les sème."""

# ---- statuts d'une publication ----
PUB_DRAFT = "draft"
PUB_PENDING_REVIEW = "pending_review"
PUB_NEEDS_CORRECTION = "needs_correction"
PUB_APPROVED = "approved"
PUB_SCHEDULED = "scheduled"
PUB_PUBLISHING = "publishing"
PUB_PUBLISHED = "published"
PUB_PARTIALLY_PUBLISHED = "partially_published"
PUB_FAILED = "failed"
PUB_REMOVED = "removed"
PUB_CANCELLED = "cancelled"
PUB_REJECTED = "rejected"

# ---- statuts d'une cible ----
CIB_AWAITING = "awaiting_scheduling"
CIB_SCHEDULED = "scheduled"
CIB_PUBLISHING = "publishing"
CIB_PUBLISHED = "published"
CIB_FAILED = "failed"
CIB_REMOVED = "removed"
CIB_CANCELLED = "cancelled"

# ---- événements d'une publication ----
EV_PUB_CREATED = "created"
EV_PUB_CREATED_SUBMITTED = "created_submitted"
EV_PUB_SUBMITTED = "submitted"
EV_PUB_COMMENT = "comment"
EV_PUB_CORRECTION_REQUESTED = "correction_requested"
EV_PUB_APPROVED = "approved"
EV_PUB_CONTENT_MODIFIED = "content_modified"
EV_PUB_SCHEDULED = "scheduled"
EV_PUB_SENT = "sent"
EV_PUB_PUBLISHED = "published"
EV_PUB_PARTIALLY_PUBLISHED = "partially_published"
EV_PUB_FAILED = "failed"
EV_PUB_RETRIED = "retried"
EV_PUB_CANCELLED = "cancelled"
EV_PUB_REJECTED = "rejected"

# ---- événements d'une cible ----
EV_CIB_CREATED = "created"
EV_CIB_SCHEDULED = "scheduled"
EV_CIB_RESCHEDULED = "rescheduled"
EV_CIB_UNSCHEDULED = "unscheduled"
EV_CIB_RETRIED = "retried"
EV_CIB_SENT = "sent"
EV_CIB_PUBLISHED = "published"
EV_CIB_FAILED = "failed"
EV_CIB_DESCRIPTION_EDITED = "description_edited"
EV_CIB_DESCRIPTION_EDITED_ON_PLATFORM = "description_edited_on_platform"
EV_CIB_CANCELLED = "cancelled"

# Ce qui fait partie d'une publication encore vivante : ni annulée ni retirée.
CIBLES_EN_VIE_EXCLUES = (CIB_CANCELLED, CIB_REMOVED)
# Une cible dans ces états n'est pas encore partie : on peut l'annuler.
CIBLES_ANNULABLES = (CIB_AWAITING, CIB_SCHEDULED)
# Une publication à ces statuts n'est pas encore partie : on peut l'annuler.
PUBLICATIONS_ANNULABLES = (
    PUB_DRAFT,
    PUB_NEEDS_CORRECTION,
    PUB_PENDING_REVIEW,
    PUB_APPROVED,
    PUB_SCHEDULED,
)
# Ses auteurs peuvent encore la retirer eux-mêmes (avant toute approbation).
PUBLICATIONS_DE_L_AUTEUR = (PUB_DRAFT, PUB_NEEDS_CORRECTION, PUB_PENDING_REVIEW)

# Le journal d'une publication ne porte pas de personne pour ces événements : le planificateur
# ou le réseau les écrit (lot P4).
EVENEMENTS_SANS_PERSONNE = (
    EV_PUB_SENT,
    EV_PUB_PUBLISHED,
    EV_PUB_PARTIALLY_PUBLISHED,
    EV_PUB_FAILED,
)

ENTITE_NOTIFICATION = "publication_cycle"
