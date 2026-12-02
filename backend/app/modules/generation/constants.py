"""Constantes du module Génération de contenu."""

# Droit nécessaire pour générer (décision D5).
CREATE_PUBLICATIONS = "create_publications"
# Droit qui permet de lire les générations des autres utilisateurs.
REVIEW_PUBLICATIONS = "review_publications"

REQUEST_STATUS_IN_PROGRESS = "in_progress"
REQUEST_STATUS_COMPLETED = "completed"
REQUEST_STATUSES = (REQUEST_STATUS_IN_PROGRESS, REQUEST_STATUS_COMPLETED)

RUN_KIND_TEXT = "text"
RUN_KIND_VISUAL = "visual"
RUN_KINDS = (RUN_KIND_TEXT, RUN_KIND_VISUAL)

RUN_STATUS_RUNNING = "running"
RUN_STATUS_DONE = "done"
RUN_STATUS_FAILED = "failed"

VISUAL_ORIGIN_AI = "ai"
VISUAL_ORIGIN_IMPORTED = "imported"
VISUAL_ORIGINS = (VISUAL_ORIGIN_AI, VISUAL_ORIGIN_IMPORTED)

SCHEDULE_MODES = ("now", "later")

# Mêmes codes que le module Publications.
FORMAT_CODES = ("reel", "video", "image", "carousel", "story", "document", "text")

# Format -> rapport d'image demandé au modèle.
FORMAT_ASPECT_RATIOS = {
    "image": "4:5",
    "carousel": "1:1",
    "reel": "9:16",
    "video": "16:9",
    "story": "9:16",
    "document": "4:5",
    "text": "1:1",
}

MAX_VISUAL_VARIANTS = 3
