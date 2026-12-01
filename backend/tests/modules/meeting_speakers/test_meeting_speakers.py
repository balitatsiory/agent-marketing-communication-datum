"""Intervenants : reprise du relevé, rattachement aux webinaires, photo.

Les sites qui servent les photos et leur résolution DNS sont simulés
(`faux_site`, `faux_dns`) : aucun test n'appelle dehors.
"""

import io
from typing import Any

import pytest
from httpx import AsyncClient, Response
from PIL import Image
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.media.models import Media, MediaReference
from app.modules.meeting_speakers.import_schemas import PeopleExport
from app.modules.meeting_speakers.importer import SpeakerImportReport, import_people
from app.modules.meeting_speakers.models import MeetingSpeaker
from app.modules.meeting_speakers.service import SaveOutcome
from app.modules.webinars.models import WebinarMeetingSpeaker
from tests.conftest import entete

RIGHTS = ["manage_webinars", "manage_media", "manage_media_reference"]
PHOTO_LINK = "https://images.example.com/portraits/serge.png"


def image(colour: str = "red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (30, 40), colour).save(buffer, format="PNG")
    return buffer.getvalue()


def person(code: str, **fields: Any) -> dict[str, Any]:
    return {
        "code": code,
        "nom": code.replace("-", " ").title(),
        "civilite": "Pr",
        "organisations": [],
        "roles": [],
        "confiance": "sure",
        "sources": ["agenda"],
        "webinaires": [],
        "nom_partiel": False,
        "variantes": [],
        "extrait": "…",
        "photo": None,
        **fields,
    }


def export(*people: dict[str, Any]) -> PeopleExport:
    return PeopleExport.model_validate({"nombre": len(people), "personnes": list(people)})


@pytest.fixture
async def tokens(fabrique_utilisateur, connexion) -> dict[str, str]:  # type: ignore[no-untyped-def]
    manager = await fabrique_utilisateur(droits=RIGHTS)
    return dict(await connexion(manager.email))


@pytest.fixture
async def webinar(session: AsyncSession):  # type: ignore[no-untyped-def]
    """Pose en base un webinaire repris du site, retrouvé par son slug."""

    async def create(slug: str) -> int:
        row = await session.execute(
            text(
                """
                INSERT INTO webinars (id_webinar_statuses, id_webinar_types, origin, title,
                                      external_site_slug)
                SELECT s.id_webinar_statuses, t.id_webinar_types, 'site_import', :title, :slug
                FROM webinar_statuses s, webinar_types t
                WHERE s.code = 'past' AND t.code = 'site_webinar'
                RETURNING id_webinars
                """
            ),
            {"title": f"Titre {slug}", "slug": slug},
        )
        return int(row.scalar_one())

    return create


async def run_import(session: AsyncSession, *people: dict[str, Any]) -> SpeakerImportReport:
    return await import_people(session, export(*people))


async def list_speakers(
    client: AsyncClient, tokens: dict[str, str], **params: Any
) -> list[dict[str, Any]]:
    response = await client.get("/api/v1/meeting-speakers", headers=entete(tokens), params=params)
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


async def set_photo(
    client: AsyncClient, tokens: dict[str, str], id_speaker: int, url: str = PHOTO_LINK
) -> Response:
    return await client.post(
        f"/api/v1/meeting-speakers/{id_speaker}/photo",
        headers=entete(tokens),
        json={"url": url},
    )


async def read_webinar(
    client: AsyncClient, tokens: dict[str, str], id_webinars: int
) -> dict[str, Any]:
    response = await client.get(f"/api/v1/webinars/{id_webinars}", headers=entete(tokens))
    assert response.status_code == 200, response.text
    return dict(response.json())


async def count(session: AsyncSession, model: type) -> int:
    return int(await session.scalar(select(func.count()).select_from(model)) or 0)


class TestImport:
    async def test_import_creates_people_and_links_them_to_webinars_by_site_slug(
        self,
        session: AsyncSession,
        client: AsyncClient,
        tokens: dict[str, str],
        webinar: Any,
    ) -> None:
        id_webinar = await webinar("ia-en-sant%C3%A9")

        report = await run_import(
            session,
            person("zineb-zahir", confiance="a_valider", civilite=None),
            person(
                "serge-miranda",
                webinaires=["ia-en-sant%C3%A9", "absent-de-la-base"],
                organisations=["AFRIA"],
                roles=["Professeur"],
            ),
        )

        assert report.outcomes[SaveOutcome.CREATED] == 2
        assert report.links_created == 1
        assert report.missing_webinars == {"absent-de-la-base": ["serge-miranda"]}
        assert report.people_without_webinar == ["zineb-zahir"]
        serge, zineb = await list_speakers(client, tokens)
        assert serge["code"] == "serge-miranda"
        assert (serge["status_code"], zineb["status_code"]) == ("confirmed", "to_review")
        assert (serge["organizations"], serge["roles"]) == (["AFRIA"], ["Professeur"])
        assert serge["webinars"] == [{"id_webinars": id_webinar, "title": "Titre ia-en-sant%C3%A9"}]
        assert (serge["photo_url"], serge["id_media_references"]) == (None, None)
        assert zineb["honorific"] is None

    async def test_import_replayed_creates_no_duplicate(
        self, session: AsyncSession, webinar: Any
    ) -> None:
        await webinar("un")
        people = (person("serge-miranda", webinaires=["un"]), person("eric-adja"))
        await run_import(session, *people)

        report = await run_import(session, *people)

        assert report.outcomes == {SaveOutcome.UNCHANGED: 2}
        assert (report.links_created, report.links_already_handled) == (0, 1)
        assert await count(session, MeetingSpeaker) == 2
        assert await count(session, WebinarMeetingSpeaker) == 1

    async def test_import_replayed_links_a_webinar_that_arrived_since(
        self, session: AsyncSession, webinar: Any
    ) -> None:
        people = (person("serge-miranda", webinaires=["tardif"]),)
        first = await run_import(session, *people)
        await webinar("tardif")

        second = await run_import(session, *people)

        assert list(first.missing_webinars) == ["tardif"]
        assert (second.links_created, second.missing_webinars) == (1, {})

    async def test_import_replayed_does_not_restore_a_speaker_removed_on_screen(
        self,
        session: AsyncSession,
        client: AsyncClient,
        tokens: dict[str, str],
        webinar: Any,
    ) -> None:
        id_webinar = await webinar("un")
        people = (person("serge-miranda", webinaires=["un"]),)
        await run_import(session, *people)
        removed = await client.patch(
            f"/api/v1/webinars/{id_webinar}", headers=entete(tokens), json={"speaker_ids": []}
        )
        assert removed.status_code == 200, removed.text

        report = await run_import(session, *people)

        assert report.links_created == 0
        assert (await read_webinar(client, tokens, id_webinar))["speakers"] == []

    async def test_import_updates_a_changed_record_and_keeps_the_photo(
        self,
        session: AsyncSession,
        client: AsyncClient,
        tokens: dict[str, str],
        faux_site: dict[str, bytes],
    ) -> None:
        await run_import(session, person("serge-miranda", confiance="a_valider"))
        [speaker] = await list_speakers(client, tokens)
        faux_site[PHOTO_LINK] = image()
        photo = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()

        report = await run_import(session, person("serge-miranda", nom="Serge MIRANDA"))

        assert report.outcomes == {SaveOutcome.UPDATED: 1}
        [updated] = await list_speakers(client, tokens)
        assert (updated["full_name"], updated["status_code"]) == ("Serge MIRANDA", "confirmed")
        assert updated["photo_url"] == photo["photo_url"]

    async def test_import_ignores_a_photo_found_in_the_file(self, session: AsyncSession) -> None:
        report = await run_import(session, person("serge-miranda", photo=PHOTO_LINK))

        assert "photo" in report.warnings[0]
        assert await count(session, Media) == 0


class TestList:
    async def test_list_speakers_filters_by_name_and_status(
        self, session: AsyncSession, client: AsyncClient, tokens: dict[str, str]
    ) -> None:
        await run_import(
            session, person("serge-miranda"), person("yann-chemin", confiance="a_valider")
        )

        by_name = await list_speakers(client, tokens, q="mirand")
        to_review = await list_speakers(client, tokens, status="to_review")

        assert [s["code"] for s in by_name] == ["serge-miranda"]
        assert [s["code"] for s in to_review] == ["yann-chemin"]

    async def test_list_speakers_without_session_is_refused(self, client: AsyncClient) -> None:
        response = await client.get("/api/v1/meeting-speakers")

        assert response.status_code == 401


class TestDescription:
    @pytest.fixture
    async def speaker(
        self, session: AsyncSession, client: AsyncClient, tokens: dict[str, str]
    ) -> dict[str, Any]:
        await run_import(session, person("serge-miranda"))
        [speaker] = await list_speakers(client, tokens)
        return speaker

    async def describe(
        self, client: AsyncClient, tokens: dict[str, str], id_speaker: int, text: str | None
    ) -> Response:
        return await client.patch(
            f"/api/v1/meeting-speakers/{id_speaker}",
            headers=entete(tokens),
            json={"description": text},
        )

    async def test_set_description_trims_and_returns_it_in_the_list(
        self, client: AsyncClient, tokens: dict[str, str], speaker: dict[str, Any]
    ) -> None:
        assert speaker["description"] is None

        response = await self.describe(
            client, tokens, speaker["id_meeting_speakers"], "  Professeur de big data.\n "
        )

        assert response.status_code == 200, response.text
        assert response.json()["description"] == "Professeur de big data."
        [listed] = await list_speakers(client, tokens)
        assert listed["description"] == "Professeur de big data."

    @pytest.mark.parametrize("empty", [None, "", "   "])
    async def test_set_description_empty_erases_it(
        self,
        client: AsyncClient,
        tokens: dict[str, str],
        speaker: dict[str, Any],
        empty: str | None,
    ) -> None:
        await self.describe(client, tokens, speaker["id_meeting_speakers"], "À effacer.")

        response = await self.describe(client, tokens, speaker["id_meeting_speakers"], empty)

        assert response.status_code == 200, response.text
        assert response.json()["description"] is None

    async def test_set_description_too_long_is_refused(
        self, client: AsyncClient, tokens: dict[str, str], speaker: dict[str, Any]
    ) -> None:
        response = await self.describe(client, tokens, speaker["id_meeting_speakers"], "a" * 4001)

        assert response.status_code == 422

    async def test_set_description_of_unknown_speaker_is_not_found(
        self, client: AsyncClient, tokens: dict[str, str]
    ) -> None:
        response = await self.describe(client, tokens, 987654, "Personne")

        assert response.status_code == 404

    async def test_set_description_without_reference_right_is_forbidden(
        self,
        client: AsyncClient,
        fabrique_utilisateur,  # type: ignore[no-untyped-def]
        connexion,  # type: ignore[no-untyped-def]
        speaker: dict[str, Any],
    ) -> None:
        limited = await fabrique_utilisateur(droits=["manage_media", "manage_webinars"])

        response = await self.describe(
            client, await connexion(limited.email), speaker["id_meeting_speakers"], "Refusé"
        )

        assert response.status_code == 403

    async def test_import_replayed_keeps_the_description(
        self,
        session: AsyncSession,
        client: AsyncClient,
        tokens: dict[str, str],
        speaker: dict[str, Any],
    ) -> None:
        await self.describe(client, tokens, speaker["id_meeting_speakers"], "Saisie à la main.")

        await run_import(session, person("serge-miranda", nom="Serge MIRANDA"))

        [updated] = await list_speakers(client, tokens)
        assert (updated["full_name"], updated["description"]) == (
            "Serge MIRANDA",
            "Saisie à la main.",
        )


class TestWebinarSpeakers:
    async def test_create_webinar_keeps_the_chosen_order_without_duplicate(
        self, session: AsyncSession, client: AsyncClient, tokens: dict[str, str]
    ) -> None:
        await run_import(session, person("adama-konate"), person("serge-miranda"))
        adama, serge = [s["id_meeting_speakers"] for s in await list_speakers(client, tokens)]

        response = await client.post(
            "/api/v1/webinars",
            headers=entete(tokens),
            json={"title": "Atelier", "speaker_ids": [serge, adama, serge]},
        )

        assert response.status_code == 201, response.text
        created = response.json()
        assert [s["id_meeting_speakers"] for s in created["speakers"]] == [serge, adama]
        listing = await client.get("/api/v1/webinars", headers=entete(tokens))
        [item] = listing.json()["items"]
        assert [s["full_name"] for s in item["speakers"]] == ["Serge Miranda", "Adama Konate"]

    async def test_create_webinar_with_unknown_speaker_writes_nothing(
        self, client: AsyncClient, tokens: dict[str, str]
    ) -> None:
        response = await client.post(
            "/api/v1/webinars",
            headers=entete(tokens),
            json={"title": "Atelier", "speaker_ids": [987654]},
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "unknown_speaker"

    async def test_update_webinar_without_speaker_ids_keeps_the_speakers(
        self,
        session: AsyncSession,
        client: AsyncClient,
        tokens: dict[str, str],
        webinar: Any,
    ) -> None:
        id_webinar = await webinar("un")
        await run_import(session, person("serge-miranda", webinaires=["un"]))

        response = await client.patch(
            f"/api/v1/webinars/{id_webinar}",
            headers=entete(tokens),
            json={"replay_url": "https://video.example.com/a"},
        )

        assert response.status_code == 200, response.text
        assert [s["full_name"] for s in response.json()["speakers"]] == ["Serge Miranda"]


class TestPhoto:
    @pytest.fixture
    async def speaker(
        self, session: AsyncSession, client: AsyncClient, tokens: dict[str, str]
    ) -> dict[str, Any]:
        await run_import(session, person("serge-miranda"))
        [speaker] = await list_speakers(client, tokens)
        return speaker

    async def test_set_photo_declares_a_person_reference(
        self,
        client: AsyncClient,
        tokens: dict[str, str],
        faux_site: dict[str, bytes],
        speaker: dict[str, Any],
    ) -> None:
        faux_site[PHOTO_LINK] = image()

        response = await set_photo(client, tokens, speaker["id_meeting_speakers"])

        assert response.status_code == 200, response.text
        updated = response.json()
        assert updated["photo_url"].startswith("https://medias.test/")
        listing = await client.get("/api/v1/media-references", headers=entete(tokens))
        [reference] = listing.json()["items"]
        assert (reference["nature_code"], reference["label"]) == ("personne", "Serge Miranda")
        assert reference["id_media_references"] == updated["id_media_references"]
        assert reference["id_media"] == updated["id_media"]

    async def test_set_photo_again_replaces_the_image_of_the_same_reference(
        self,
        client: AsyncClient,
        session: AsyncSession,
        tokens: dict[str, str],
        faux_site: dict[str, bytes],
        speaker: dict[str, Any],
    ) -> None:
        faux_site[PHOTO_LINK] = image("red")
        first = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()
        faux_site[PHOTO_LINK] = image("blue")

        second = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()

        assert second["id_media_references"] == first["id_media_references"]
        assert second["id_media"] != first["id_media"]
        assert await count(session, MediaReference) == 1

    async def test_set_photo_shows_on_the_webinar_card(
        self,
        client: AsyncClient,
        tokens: dict[str, str],
        faux_site: dict[str, bytes],
        speaker: dict[str, Any],
    ) -> None:
        faux_site[PHOTO_LINK] = image()
        photo = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()

        created = await client.post(
            "/api/v1/webinars",
            headers=entete(tokens),
            json={"title": "Atelier", "speaker_ids": [speaker["id_meeting_speakers"]]},
        )

        assert created.json()["speakers"][0]["photo_url"] == photo["photo_url"]

    async def test_set_photo_from_a_page_that_is_not_an_image_writes_nothing(
        self,
        client: AsyncClient,
        session: AsyncSession,
        tokens: dict[str, str],
        faux_site: dict[str, bytes],
        speaker: dict[str, Any],
    ) -> None:
        faux_site[PHOTO_LINK] = b"<html>profil</html>"

        response = await set_photo(client, tokens, speaker["id_meeting_speakers"])

        assert response.status_code == 415, response.text
        assert await count(session, Media) == 0
        assert await count(session, MediaReference) == 0

    async def test_set_photo_without_https_is_refused(
        self, client: AsyncClient, tokens: dict[str, str], speaker: dict[str, Any]
    ) -> None:
        response = await set_photo(
            client, tokens, speaker["id_meeting_speakers"], "http://images.example.com/a.png"
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "image_link_refused"

    async def test_set_photo_of_unknown_speaker_is_not_found(
        self, client: AsyncClient, tokens: dict[str, str]
    ) -> None:
        response = await set_photo(client, tokens, 987654)

        assert response.status_code == 404

    @pytest.mark.parametrize("right", ["manage_media", "manage_media_reference"])
    async def test_set_photo_with_a_single_media_right_is_forbidden(
        self,
        client: AsyncClient,
        fabrique_utilisateur,  # type: ignore[no-untyped-def]
        connexion,  # type: ignore[no-untyped-def]
        speaker: dict[str, Any],
        right: str,
    ) -> None:
        limited = await fabrique_utilisateur(droits=[right])

        response = await set_photo(
            client, await connexion(limited.email), speaker["id_meeting_speakers"]
        )

        assert response.status_code == 403

    async def test_removing_the_reference_hides_the_photo_and_a_new_link_restores_one(
        self,
        client: AsyncClient,
        tokens: dict[str, str],
        faux_site: dict[str, bytes],
        speaker: dict[str, Any],
    ) -> None:
        faux_site[PHOTO_LINK] = image()
        first = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()
        removed = await client.delete(
            f"/api/v1/media-references/{first['id_media_references']}", headers=entete(tokens)
        )
        assert removed.status_code == 204, removed.text
        [without] = await list_speakers(client, tokens)

        second = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()

        assert (without["photo_url"], without["id_media_references"]) == (None, None)
        assert second["id_media_references"] != first["id_media_references"]
        assert second["photo_url"] is not None

    async def test_purging_the_photo_keeps_the_person(
        self,
        client: AsyncClient,
        session: AsyncSession,
        fabrique_utilisateur,  # type: ignore[no-untyped-def]
        connexion,  # type: ignore[no-untyped-def]
        faux_site: dict[str, bytes],
        speaker: dict[str, Any],
    ) -> None:
        purger = await fabrique_utilisateur(droits=[*RIGHTS, "purge_media"])
        tokens = await connexion(purger.email)
        faux_site[PHOTO_LINK] = image()
        photo = (await set_photo(client, tokens, speaker["id_meeting_speakers"])).json()
        media = f"/api/v1/media/{photo['id_media']}"
        assert (await client.delete(media, headers=entete(tokens))).status_code == 204

        response = await client.delete(f"{media}/purge", headers=entete(tokens))

        assert response.status_code == 204, response.text
        [kept] = await list_speakers(client, tokens)
        assert (kept["full_name"], kept["photo_url"]) == ("Serge Miranda", None)
        row = await session.execute(select(MeetingSpeaker.id_media_references))
        assert row.scalar_one() is None
