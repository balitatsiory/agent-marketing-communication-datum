"""Notifications, lot NT1 : les trois tables de référence et le texte des types."""

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications import textes
from app.modules.notifications.models import (
    NotificationAudience,
    NotificationEventType,
    NotificationPriority,
)
from app.modules.users.models import Permission

pytestmark = pytest.mark.asyncio

ACTIFS = {
    "PUBLICATION_A_VALIDER",
    "PUBLICATION_A_CORRIGER",
    "PUBLICATION_REFUSEE",
    "PUBLICATION_APPROUVEE",
    "PUBLICATION_ANNULEE",
    "PUBLICATION_ECHOUEE",
    "PUBLICATION_CONFIRMEE",
    "COMPTE_A_RECONNECTER",
    "AUTORISATION_INCOMPLETE",
    # NT4
    "DROITS_MODIFIES",
    "IMPORT_REFUSE",
    "PUBLICATIONS_BLOQUEES_COMPTE",
    "COMPTE_AJOUTE",
    "COMPTE_RETIRE",
    "PROPOSITIONS_PRETES",
    "GENERATION_ECHOUEE",
    "MODELE_IA_INDISPONIBLE",
    "PUBLICATION_NON_VALIDEE",
    "WEBINAIRE_CREE",
    "WEBINAIRE_MODIFIE",
    "WEBINAIRE_RETIRE",
    "ZOOM_INJOIGNABLE",
    "CONFIRMATION_NON_ENVOYEE",
    "RAPPEL_NON_ENVOYE",
    "LOT_ENVOYE",
    "DONNEES_MANQUANTES",
    # Messagerie (M5)
    "MESSAGE_ENTRANT",
    "FENETRE_BIENTOT_FERMEE",
    "FENETRE_EXPIREE",
}
# Les liens qu'un événement peut porter (D30), plus l'adresse gardée d'une ancienne ligne.
VARIABLES_D_ADRESSE = {
    "id_webinars",
    "id_publications",
    "id_publication_targets",
    "id_social_accounts",
    "id_newsletter_sends",
    "id_message_conversations",
    "action_url",
}


async def _types(session: AsyncSession) -> dict[str, NotificationEventType]:
    lignes = (await session.execute(select(NotificationEventType))).scalars().all()
    return {ligne.code: ligne for ligne in lignes}


async def _codes(session: AsyncSession, modele: Any, cle: str) -> dict[int, str]:
    lignes = (await session.execute(select(modele))).scalars().all()
    return {getattr(ligne, cle): ligne.code for ligne in lignes}


async def test_les_urgences_et_les_audiences_sont_semees(session: AsyncSession) -> None:
    urgences = (
        await session.execute(
            select(NotificationPriority.code).order_by(NotificationPriority.sort_order)
        )
    ).scalars()
    audiences = (await session.execute(select(NotificationAudience.code))).scalars()

    assert list(urgences) == ["critical", "to_process", "info"]
    assert set(audiences) == {
        "author",
        "subject_user",
        "validators",
        "communication_team",
        "administrators",
        "all_users",
    }


async def test_les_44_types_et_seuls_ceux_deja_emis_sont_actifs(session: AsyncSession) -> None:
    types = await _types(session)

    assert len(types) == 44
    assert {code for code, ligne in types.items() if ligne.is_active} == ACTIFS


async def test_chaque_phrase_se_remplit_et_refuse_une_valeur_absente(
    session: AsyncSession,
) -> None:
    for code, ligne in (await _types(session)).items():
        noms = textes.variables(ligne.message_template)
        completes = {nom: f"<{nom}>" for nom in noms}

        phrase = textes.texte(ligne.message_template, completes)
        assert "{" not in phrase and all(f"<{nom}>" in phrase for nom in noms), code

        for absente in noms:
            partielles = {nom: v for nom, v in completes.items() if nom != absente}
            with pytest.raises(textes.ValeursManquantesError) as refus:
                textes.texte(ligne.message_template, partielles)
            assert refus.value.manquantes == [absente], code


async def test_les_adresses_ne_citent_que_des_liens_que_l_evenement_porte(
    session: AsyncSession,
) -> None:
    for code, ligne in (await _types(session)).items():
        if ligne.action_route is None:
            assert ligne.action_label is None, code
            continue
        assert set(textes.variables(ligne.action_route)) <= VARIABLES_D_ADRESSE, code
        # `/webinaires/<id>` n'existe pas dans l'application (D30).
        assert not ligne.action_route.startswith("/webinaires/"), code


async def test_les_decisions_sur_les_destinataires_et_les_urgences(session: AsyncSession) -> None:
    types = await _types(session)
    audiences = await _codes(session, NotificationAudience, "id_notification_audiences")
    urgences = await _codes(session, NotificationPriority, "id_notification_priorities")

    def resume(code: str) -> tuple[str, str, str]:
        ligne = types[code]
        return (
            audiences[ligne.id_notification_audiences],
            urgences[ligne.id_notification_priorities],
            ligne.source_scope,
        )

    # D31 : tout le monde, comme les autres alertes de compte (D18).
    assert resume("AUTORISATION_INCOMPLETE") == ("all_users", "to_process", "platform")
    assert resume("COMPTE_A_RECONNECTER") == ("all_users", "critical", "platform")
    assert resume("PUBLICATION_A_VALIDER") == ("validators", "to_process", "internal")
    assert resume("PUBLICATION_ECHOUEE") == ("author", "critical", "platform")
    # D56 : les avis de messagerie ne vont qu'à qui peut répondre ; les autres à leur audience.
    droit = await session.scalar(
        select(Permission.id_permissions).where(Permission.code == "reply_messages")
    )
    assert {c: x.id_permissions for c, x in types.items() if x.id_permissions is not None} == {
        "MESSAGE_ENTRANT": droit,
        "FENETRE_BIENTOT_FERMEE": droit,
        "FENETRE_EXPIREE": droit,
    }


async def test_un_code_ne_se_repete_pas(session: AsyncSession) -> None:
    existant = (await _types(session))["PUBLICATION_A_VALIDER"]
    session.add(
        NotificationEventType(
            code=existant.code,
            label="Copie",
            message_template="x",
            source_module="08",
            source_scope="internal",
            id_notification_priorities=existant.id_notification_priorities,
            id_notification_audiences=existant.id_notification_audiences,
        )
    )
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_le_texte_ne_reinterprete_pas_les_valeurs() -> None:
    assert textes.texte("« {title} »", {"title": "Le {code} et {title}"}) == (
        "« Le {code} et {title} »"
    )


async def test_une_adresse_sans_son_objet_ne_donne_pas_de_bouton() -> None:
    assert textes.adresse("/webinaires?fiche={id_webinars}", {"id_webinars": 12}) == (
        "/webinaires?fiche=12"
    )
    assert textes.adresse("/webinaires?fiche={id_webinars}", {"id_webinars": None}) is None
    assert textes.adresse(None, {}) is None
