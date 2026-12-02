"""Codes des droits portés par ce module."""

MANAGE_MEDIA = "manage_media"
MANAGE_MEDIA_REFERENCE = "manage_media_reference"
PURGE_MEDIA = "purge_media"
# Droit d'un autre module : qui rédige une publication peut y joindre un fichier (décision D12).
CREATE_PUBLICATIONS = "create_publications"

# Image d'une référence rapatriée depuis une adresse saisie. Au-delà du plafond
# rangé elle est compressée, comme un dépôt ; au-delà de celui-ci, refusée.
IMAGE_LINK_MAX_BYTES = 20 * 1024 * 1024
IMAGE_LINK_TIMEOUT_SECONDS = 20.0

# Nature d'une référence qui montre quelqu'un : la photo d'un intervenant.
PERSON_NATURE_CODE = "personne"

# Reprise des logos d'organisations.
LOGO_NATURE_CODE = "logo"
LOGO_ALLOWED_HOSTS = ("datumacademy.com", "www.datumacademy.com")
LOGO_TIMEOUT_SECONDS = 30.0
