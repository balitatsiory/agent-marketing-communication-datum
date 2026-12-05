"""Traduit un événement Meta enregistré en un message d'un fil. Aucune base, aucun réseau."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.modules.messages import constants as c

AJOUT = "add"
MODIFICATION = "edit"
RETRAIT = "remove"


@dataclass(frozen=True)
class Evenement:
    """Ce qu'un événement change dans un fil."""

    canal: str
    fil: str | None
    message_id: str
    quand: datetime
    action: str = AJOUT
    sens: str = c.ENTRANT
    texte: str | None = None
    pieces: tuple[str, ...] = ()
    contact: str | None = None
    nom: str | None = None
    publication: str | None = None


def _dict(valeur: Any) -> dict[str, Any]:
    return valeur if isinstance(valeur, dict) else {}


def _id(valeur: Any) -> str | None:
    return str(valeur)[:190] if valeur not in (None, "") else None


def _nom(valeur: Any) -> str | None:
    return str(valeur)[:160] if valeur else None


def _instant(valeur: Any, defaut: datetime) -> datetime:
    """Meta donne des secondes ou des millisecondes selon l'événement."""
    if not isinstance(valeur, int | float) or valeur <= 0:
        return defaut
    secondes = valeur / 1000 if valeur > 10**11 else valeur
    try:
        # Jamais dans le futur : une horloge en avance ne doit pas fausser l'ordre.
        return min(datetime.fromtimestamp(secondes, UTC), datetime.now(UTC))
    except (OverflowError, OSError, ValueError):
        return defaut


def _message_prive(compte: str, contenu: dict[str, Any], recu_le: datetime) -> Evenement | None:
    expediteur = _id(_dict(contenu.get("sender")).get("id"))
    destinataire = _id(_dict(contenu.get("recipient")).get("id"))
    message = _dict(contenu.get("message"))
    postback = _dict(contenu.get("postback"))
    identifiant = _id(message.get("mid") or postback.get("mid"))
    if identifiant is None or expediteur is None:
        return None  # accusés de lecture, réactions, etc.
    echo = bool(message.get("is_echo")) or expediteur == compte
    contact = destinataire if echo else expediteur
    if contact is None:
        return None
    pieces = tuple(
        str(_dict(piece).get("type") or "fichier")[:30]
        for piece in message.get("attachments") or []
    )
    return Evenement(
        canal=c.CANAL_PRIVE,
        fil=contact,
        contact=contact,
        message_id=identifiant,
        quand=_instant(contenu.get("timestamp"), recu_le),
        action=RETRAIT if message.get("is_deleted") else AJOUT,
        sens=c.SORTANT if echo else c.ENTRANT,
        texte=message.get("text") or postback.get("title"),
        pieces=pieces,
    )


def _commentaire_facebook(
    compte: str, valeur: dict[str, Any], recu_le: datetime
) -> Evenement | None:
    identifiant = _id(valeur.get("comment_id"))
    verbe = valeur.get("verb")
    actions = {"add": AJOUT, "edited": MODIFICATION, "remove": RETRAIT}
    if valeur.get("item") != "comment" or identifiant is None or verbe not in actions:
        return None
    publication = _id(valeur.get("post_id"))
    parent = _id(valeur.get("parent_id"))
    auteur = _dict(valeur.get("from"))
    contact = _id(auteur.get("id"))
    racine = identifiant if parent in (None, publication) else parent
    return Evenement(
        canal=c.CANAL_COMMENTAIRE,
        fil=racine,
        publication=publication,
        message_id=identifiant,
        quand=_instant(valeur.get("created_time"), recu_le),
        action=actions[verbe],
        sens=c.SORTANT if contact == compte else c.ENTRANT,
        contact=contact,
        nom=_nom(auteur.get("name")),
        texte=valeur.get("message"),
    )


def _commentaire_instagram(
    compte: str, valeur: dict[str, Any], recu_le: datetime
) -> Evenement | None:
    identifiant = _id(valeur.get("id"))
    if identifiant is None:
        return None
    auteur = _dict(valeur.get("from"))
    contact = _id(auteur.get("id"))
    return Evenement(
        canal=c.CANAL_COMMENTAIRE,
        fil=_id(valeur.get("parent_id")) or identifiant,
        publication=_id(_dict(valeur.get("media")).get("id")),
        message_id=identifiant,
        quand=recu_le,
        sens=c.SORTANT if contact == compte else c.ENTRANT,
        contact=contact,
        nom=_nom(auteur.get("username")),
        texte=valeur.get("text"),
    )


def _mention(
    objet: str, compte: str, valeur: dict[str, Any], recu_le: datetime
) -> Evenement | None:
    if objet == "instagram":
        publication = _id(valeur.get("media_id"))
        commentaire = _id(valeur.get("comment_id"))
        fil = commentaire or publication
        if fil is None:
            return None
        # Meta ne donne ici ni texte ni auteur.
        return Evenement(
            canal=c.CANAL_MENTION,
            fil=fil,
            publication=publication,
            message_id=f"mention:{compte}:{fil}"[:190],
            quand=recu_le,
        )
    publication = _id(valeur.get("post_id"))
    fil = _id(valeur.get("comment_id")) or publication
    contact = _id(valeur.get("sender_id"))
    if fil is None or contact == compte:
        return None
    return Evenement(
        canal=c.CANAL_MENTION,
        fil=fil,
        publication=publication,
        message_id=f"mention:{compte}:{fil}"[:190],
        quand=_instant(valeur.get("created_time"), recu_le),
        action=RETRAIT if valeur.get("verb") == "remove" else AJOUT,
        contact=contact,
        nom=_nom(valeur.get("sender_name")),
        texte=valeur.get("message"),
    )


def lire(objet: str, compte: str, contenu: dict[str, Any], recu_le: datetime) -> Evenement | None:
    """Le message que porte l'événement, ou `None` s'il ne concerne pas la messagerie.

    Args:
        objet: « page » (Facebook) ou « instagram ».
        compte: la Page ou le compte Instagram, tel que Meta le nomme.
        contenu: `{"kind": …, "data": …}`, tel qu'enregistré par le webhook.
    """
    genre, donnees = contenu.get("kind"), _dict(contenu.get("data"))
    if genre in ("messaging", "standby"):
        return _message_prive(compte, donnees, recu_le)
    if genre != "changes":
        return None
    champ, valeur = donnees.get("field"), _dict(donnees.get("value"))
    if champ == "messages":
        return _message_prive(compte, valeur, recu_le)
    if champ == "feed" and objet == "page":
        return _commentaire_facebook(compte, valeur, recu_le)
    if champ == "comments" and objet == "instagram":
        return _commentaire_instagram(compte, valeur, recu_le)
    if champ in ("mention", "mentions"):
        return _mention(objet, compte, valeur, recu_le)
    return None
