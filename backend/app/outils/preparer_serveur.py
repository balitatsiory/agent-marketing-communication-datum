"""Prépare une base copiée d'un poste de développement, avant de l'ouvrir sur internet.

    python -m app.outils.preparer_serveur

1. Ferme tous les comptes d'essai (adresses « example.com ») : leurs mots de passe sont écrits
   dans le dépôt, qui est public. Ils sont archivés, sans droit, sans session, avec un mot de
   passe aléatoire. Ils restent les auteurs de ce qu'ils ont fait.
2. Crée votre administrateur, avec tous les droits. Le mot de passe se saisit au clavier.
"""

import asyncio
import getpass
import secrets
import sys
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory
from app.core.security import hash_password
from app.modules.auth.models import USER_ARCHIVED, RefreshToken
from app.modules.users.models import Permission, User, UserPermission
from app.modules.users.schemas import UserCreate

# Domaines réservés : aucune vraie personne n'a d'adresse là.
DOMAINES_D_ESSAI = ("example.com", "example.org", "example.net")
LONGUEUR_MINIMALE = 12


def _est_d_essai() -> ColumnElement[bool]:
    adresse = func.lower(User.email)
    return or_(
        *(adresse.like(f"%{liaison}{domaine}") for domaine in DOMAINES_D_ESSAI for liaison in "@.")
    )


def adresse_d_essai(adresse: str) -> bool:
    domaine = adresse.rsplit("@", 1)[-1].lower()
    return any(domaine == d or domaine.endswith(f".{d}") for d in DOMAINES_D_ESSAI)


async def fermer_les_comptes_d_essai(session: AsyncSession) -> int:
    """Archive les comptes d'essai et leur retire tout. Ne valide pas la transaction."""
    comptes = list((await session.execute(select(User).where(_est_d_essai()))).scalars().all())
    maintenant = datetime.now(UTC)
    identifiants = [c.id_users for c in comptes]
    for compte in comptes:
        compte.password_hash = hash_password(secrets.token_urlsafe(32))
        compte.is_active = False
        compte.deleted_at = compte.deleted_at or maintenant
    if identifiants:
        await session.execute(
            update(UserPermission)
            .where(UserPermission.id_users.in_(identifiants), UserPermission.deleted_at.is_(None))
            .values(deleted_at=maintenant)
        )
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.id_users.in_(identifiants), RefreshToken.revoked_at.is_(None))
            .values(revoked_at=maintenant, revoked_reason=USER_ARCHIVED)
        )
    await session.flush()
    return len(comptes)


async def creer_administrateur(session: AsyncSession, donnees: UserCreate) -> User:
    """Un compte avec tous les droits. Ne valide pas la transaction.

    Raises:
        ValueError: adresse d'essai, déjà prise, ou mot de passe trop court.
    """
    adresse = donnees.email.lower()
    if adresse_d_essai(adresse):
        raise ValueError("Cette adresse est une adresse d'essai : donnez la vôtre.")
    if len(donnees.password) < LONGUEUR_MINIMALE:
        raise ValueError(f"Mot de passe : {LONGUEUR_MINIMALE} caractères au moins.")
    pris = await session.scalar(
        select(User.id_users).where(func.lower(User.email) == adresse, User.deleted_at.is_(None))
    )
    if pris is not None:
        raise ValueError("Un compte actif utilise déjà cette adresse.")
    administrateur = User(
        email=donnees.email,
        password_hash=hash_password(donnees.password),
        first_name=donnees.first_name,
        last_name=donnees.last_name,
        is_active=True,
    )
    session.add(administrateur)
    await session.flush()
    droits = (await session.execute(select(Permission.id_permissions))).scalars().all()
    session.add_all(
        UserPermission(
            id_users=administrateur.id_users,
            id_permissions=droit,
            id_users_created_by=administrateur.id_users,
        )
        for droit in droits
    )
    await session.flush()
    return administrateur


def _saisir() -> UserCreate:
    adresse = input("Votre adresse de connexion : ").strip()
    prenom = input("Prénom : ").strip()
    nom = input("Nom : ").strip()
    mot_de_passe = getpass.getpass(f"Mot de passe ({LONGUEUR_MINIMALE} caractères au moins) : ")
    if mot_de_passe != getpass.getpass("Le même, pour vérifier : "):
        raise ValueError("Les deux saisies diffèrent.")
    return UserCreate(email=adresse, password=mot_de_passe, first_name=prenom, last_name=nom)


def _motif(erreur: ValueError) -> str:
    """La raison, sans la valeur refusée : elle peut être le mot de passe saisi."""
    if not isinstance(erreur, ValidationError):
        return str(erreur)
    return " ".join(
        f"{'.'.join(str(partie) for partie in detail['loc'])} : {detail['msg']}."
        for detail in erreur.errors(include_input=False, include_url=False)
    )


async def _executer() -> int:
    try:
        donnees = _saisir()
    except ValueError as erreur:
        print(f"Rien n'a été changé. {_motif(erreur)}", file=sys.stderr)
        return 1
    async with SessionFactory() as session:
        try:
            await creer_administrateur(session, donnees)
        except ValueError as erreur:
            print(f"Rien n'a été changé. {erreur}", file=sys.stderr)
            return 1
        fermes = await fermer_les_comptes_d_essai(session)
        await session.commit()
    print(f"Administrateur créé. {fermes} compte(s) d'essai fermé(s).")
    return 0


def main() -> None:
    sys.exit(asyncio.run(_executer()))


if __name__ == "__main__":
    main()
