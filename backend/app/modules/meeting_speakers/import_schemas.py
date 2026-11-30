"""Format du fichier de personnes repris par `scripts/import_intervenants.py`.

Les clés du fichier sont en français : elles sont lues par alias. Les champs
sans colonne en base (`photo_source`, `genere_par`…) sont ignorés à la lecture.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Minuscules, chiffres et tirets simples : le code sert de clé de reprise.
SPEAKER_CODE_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class ImportedPerson(BaseModel):
    """Une personne relevée, et les webinaires où elle intervient (slugs du site)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    code: str = Field(max_length=120, pattern=SPEAKER_CODE_PATTERN)
    full_name: str = Field(alias="nom", min_length=1, max_length=160)
    honorific: str | None = Field(default=None, alias="civilite", max_length=20)
    organizations: list[str] = Field(default_factory=list, alias="organisations")
    roles: list[str] = Field(default_factory=list)
    confidence: Literal["sure", "a_valider"] = Field(alias="confiance")
    sources: list[str] = Field(default_factory=list)
    webinar_slugs: list[str] = Field(default_factory=list, alias="webinaires")
    is_name_partial: bool = Field(default=False, alias="nom_partiel")
    name_variants: list[str] = Field(default_factory=list, alias="variantes")
    excerpt: str | None = Field(default=None, alias="extrait")
    photo: str | None = None


class PeopleExport(BaseModel):
    """Le fichier entier, validé d'un bloc : une entrée fautive, et rien n'est écrit."""

    announced_count: int | None = Field(default=None, alias="nombre")
    people: list[ImportedPerson] = Field(alias="personnes")
