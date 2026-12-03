"""La durée d'un webinaire est facultative : aucun message ni aucun envoi ne l'attend."""

# ruff: noqa: F401, F811  (les fixtures `bureau` et `reglages_par_defaut` viennent de test_lots)

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.newsletter import automatisation, renderer
from tests.modules.newsletter.test_lots import (
    NL,
    SMTP,
    Bureau,
    bureau,
    envois_de,
    inscrire,
    partis,
    reglages_par_defaut,
    smtp,
    statut,
    webinaire,
)

pytestmark = pytest.mark.asyncio

SEANCE = {
    "prenom": "Aina",
    "titre_webinaire": "Atelier",
    "date": "lundi 7 décembre 2026",
    "heure": "18 h 00",
    "fuseau": "GMT+3",
    "lien_acces": "https://visio.example.com/salle",
    "lien_rediffusion": "https://visio.example.com/revoir",
    "lien_ressources": "https://visio.example.com/supports",
    "duree_disponibilite": "pendant 90 jours",
}
STANDARDS_QUI_CITENT_LA_DUREE = ("registration_confirmation", "reminder", "replay")


def _page(corps: str, valeurs: dict[str, str]) -> str:
    return renderer.rendre_html(corps, "Objet", None, valeurs)


@pytest.mark.parametrize("modele", STANDARDS_QUI_CITENT_LA_DUREE)
async def test_un_modele_standard_perd_sa_ligne_de_duree_et_rien_d_autre(modele: str) -> None:
    corps = renderer.corps_standard(f"{modele}.html")

    sans = renderer.rendre_texte(_page(corps, SEANCE))
    avec = renderer.rendre_texte(_page(corps, {**SEANCE, "duree": "1 h 30"}))

    assert "{{duree}}" not in sans and "Durée" not in sans
    assert "1 h 30" in avec and "Durée" in avec
    # La seule différence est la ligne de la durée.
    perdues = [ligne for ligne in avec.splitlines() if ligne not in sans.splitlines()]
    assert all("Durée" in ligne or "1 h 30" in ligne for ligne in perdues), perdues


@pytest.mark.parametrize(
    ("corps", "reste", "disparu"),
    [
        # Une phrase qui ne parle que de la durée disparaît.
        (
            "<tr><td><p>Bienvenue.</p><p>La séance dure {{duree}}.</p></td></tr>",
            "Bienvenue.",
            "dure",
        ),
        # Elle porte une autre valeur : on ne retire que la durée.
        ("<tr><td><p>Le {{date}}, {{duree}}</p></td></tr>", "lundi 7 décembre", "{{duree}}"),
        # Elle porte un lien : il reste.
        (
            '<tr><td><p>{{duree}} <a href="{{lien_acces}}">Rejoindre</a></p></td></tr>',
            "Rejoindre",
            "{{duree}}",
        ),
        # La valeur seule dans un bloc : la ligne part avec son libellé.
        (
            "<tr><td>Durée</td><td><div>{{ duree }}</div></td></tr><tr><td>Suite</td></tr>",
            "Suite",
            "Durée",
        ),
    ],
)
async def test_seule_la_mention_de_la_duree_est_retiree(
    corps: str, reste: str, disparu: str
) -> None:
    page = renderer.retirer_les_mentions(corps, {})
    page = renderer.substituer(page, SEANCE)

    assert reste in page and disparu not in page


async def test_l_objet_se_passe_aussi_de_la_duree() -> None:
    for objet in ("Atelier ({{duree}})", "Atelier — {{duree}}"):
        assert renderer.composer_objet(objet, {}) == "Atelier"
        assert "1 h" in renderer.composer_objet(objet, {"duree": "1 h"})


async def test_un_envoi_a_la_main_part_sans_duree_mais_pas_sans_le_reste(
    client: AsyncClient, session: AsyncSession, bureau: Bureau
) -> None:
    fiche = await webinaire(client, bureau, timedelta(days=5), duration_minutes=None)
    await inscrire(client, fiche, "a@exemple.fr")
    corps: dict[str, Any] = {
        "id_mail_templates": bureau.modeles["reminder"],
        "id_email_accounts": bureau.compte,
        "id_webinars": fiche["id_webinars"],
        "webinar_audience": True,
    }

    # L'échéance, elle, reste exigée.
    refuse = await client.post(f"{NL}/sends", headers=bureau.entetes, json=corps)
    assert refuse.status_code == 422
    assert "echeance" in refuse.text and "duree" not in refuse.text

    faux = smtp()
    with patch(SMTP, faux):
        reponse = await client.post(
            f"{NL}/sends",
            headers=bureau.entetes,
            json={**corps, "variables": {"echeance": "demain"}},
        )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["status_code"] == "sent"
    message = str(partis(faux)[0].get_body(preferencelist=("plain",)).get_content())
    assert "Rendez-vous" in message and "Durée" not in message and "{{" not in message


async def test_la_confirmation_et_les_rappels_partent_sans_duree(
    client: AsyncClient,
    session: AsyncSession,
    bureau: Bureau,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "NEWSLETTER_AUTOMATIC_SENDING", True)
    fiche = await webinaire(client, bureau, timedelta(days=3), duration_minutes=None)
    await inscrire(client, fiche, "a@exemple.fr")
    faux = smtp()
    with patch(SMTP, faux):
        # Deux jours avant la séance : la confirmation, puis le rappel de la veille.
        await automatisation.passer(session)
        await automatisation.passer(session, datetime.now(UTC) + timedelta(days=2, minutes=5))

    envois = await envois_de(session, id_webinars=fiche["id_webinars"])
    partis_ = [await statut(client, bureau, e.id_newsletter_sends) for e in envois if e.sent_at]
    assert len(partis_) >= 2
    assert all(e["delivered_count"] == e["recipient_count"] == 1 for e in partis_), partis_
    for courriel in partis(faux):
        assert "{{" not in str(courriel.get_body(preferencelist=("html",)).get_content())
