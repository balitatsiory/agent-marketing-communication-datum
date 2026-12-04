"""Premier compte administrateur d'une installation.

Pourquoi ce script existe : créer un utilisateur passe par
``POST /api/v1/users``, qui exige le droit ``manage_users``. Sur une base
neuve, personne ne l'a — il n'y a aucun compte. Rien ne permettrait donc de se
connecter la première fois.

``scripts/seed_dev.py`` ne remplace pas ce script : il refuse de s'exécuter
hors de ``ENVIRONMENT=local``, et ses cinq comptes fictifs n'ont rien à faire
sur la base de DATUM Academy.

Le mot de passe n'est NI un argument de la commande NI affiché : saisi dans
l'invite, il n'apparaît donc ni dans ``ps``, ni dans l'historique du shell, ni
dans le journal du terminal. Pour un déploiement automatisé, la variable
d'environnement ``ADMIN_PASSWORD`` est lue à sa place.

    # sur le VPS, depuis la racine du dépôt
    docker compose -f docker-compose.prod.yml exec api \
        python -m scripts.creer_administrateur \
        --email prenom.nom@datumacademy.com --prenom Prenom --nom Nom

    # redonner un mot de passe à un compte existant
    docker compose -f docker-compose.prod.yml exec api \
        python -m scripts.creer_administrateur \
        --email prenom.nom@datumacademy.com --reinitialiser

Le script est idempotent : relancé sur un compte déjà présent, il complète les
droits manquants et ne touche au mot de passe que si ``--reinitialiser`` est
donné.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from sqlalchemy import text

from app.core.database import SessionFactory
from app.core.security import MOT_DE_PASSE_OCTETS_MAX, hash_password

# Même plancher que l'API (users/schemas.py) : un mot de passe accepté ici doit
# rester changeable par l'interface ensuite.
LONGUEUR_MINIMALE = 10


def lire_le_mot_de_passe() -> str:
    """Obtient le mot de passe, sans jamais l'écrire à l'écran.

    ``ADMIN_PASSWORD`` prend le pas sur l'invite : c'est la porte d'entrée d'un
    déploiement non interactif, où aucun terminal ne peut répondre.
    """
    depuis_environnement = os.environ.get("ADMIN_PASSWORD")
    if depuis_environnement:
        return depuis_environnement

    if not sys.stdin.isatty():
        print(
            "Pas de terminal pour saisir le mot de passe.\n"
            "Soit ajouter « -it » à la commande docker compose exec, soit "
            "passer le mot de passe par la variable ADMIN_PASSWORD.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    premier = getpass.getpass("Mot de passe (non affiché) : ")
    second = getpass.getpass("Le confirmer                : ")
    if premier != second:
        print("Les deux saisies diffèrent.", file=sys.stderr)
        raise SystemExit(1)
    return premier


def verifier_le_mot_de_passe(mot_de_passe: str) -> None:
    """Applique les mêmes limites que l'API, avant d'écrire en base."""
    if len(mot_de_passe) < LONGUEUR_MINIMALE:
        print(
            f"Mot de passe trop court : {LONGUEUR_MINIMALE} caractères au moins.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    # bcrypt tronque silencieusement au-delà de 72 OCTETS. Un mot de passe de
    # 40 caractères accentués dépasse la limite sans en avoir l'air : chaque
    # accent compte double en UTF-8.
    if len(mot_de_passe.encode("utf-8")) > MOT_DE_PASSE_OCTETS_MAX:
        print(
            f"Mot de passe trop long : {MOT_DE_PASSE_OCTETS_MAX} octets au plus "
            "(un caractère accentué en compte deux).",
            file=sys.stderr,
        )
        raise SystemExit(1)


async def creer(arguments: argparse.Namespace) -> int:
    async with SessionFactory() as session:
        # Les droits sont créés par les migrations. Une table vide signifie
        # qu'elles n'ont pas été jouées : le compte serait créé sans aucun
        # droit, et son titulaire ne verrait qu'un écran vide.
        nombre_de_droits = (
            await session.execute(text("SELECT count(*) FROM permissions"))
        ).scalar_one()
        if not nombre_de_droits:
            print(
                "La table « permissions » est vide : les migrations n'ont pas "
                "été appliquées. Les jouer d'abord :\n"
                "  docker compose -f docker-compose.prod.yml run --rm api "
                "alembic upgrade head",
                file=sys.stderr,
            )
            return 1

        existant = (
            await session.execute(
                text(
                    "SELECT id_users, deleted_at IS NOT NULL AS archive "
                    "FROM users WHERE lower(email) = lower(:e)"
                ),
                {"e": arguments.email},
            )
        ).first()

        if existant is None:
            if arguments.reinitialiser:
                print(
                    f"Aucun compte pour « {arguments.email} » : "
                    "--reinitialiser ne s'applique qu'à un compte existant.",
                    file=sys.stderr,
                )
                return 1
            if not arguments.prenom or not arguments.nom:
                print(
                    "--prenom et --nom sont nécessaires pour créer un compte.",
                    file=sys.stderr,
                )
                return 1

            mot_de_passe = lire_le_mot_de_passe()
            verifier_le_mot_de_passe(mot_de_passe)

            id_users = int(
                (
                    await session.execute(
                        text(
                            """
                            INSERT INTO users
                                (email, password_hash, first_name, last_name, is_active)
                            VALUES
                                (:email, :empreinte, :prenom, :nom, true)
                            RETURNING id_users
                            """
                        ),
                        {
                            "email": arguments.email,
                            "empreinte": hash_password(mot_de_passe),
                            "prenom": arguments.prenom,
                            "nom": arguments.nom,
                        },
                    )
                ).scalar_one()
            )
            action = "créé"
        else:
            id_users = int(existant[0])
            action = "déjà présent"

            if existant[1]:
                # Un compte archivé est exclu des listes de l'interface. Le
                # réactiver ici évite de créer un doublon de la même personne.
                await session.execute(
                    text(
                        "UPDATE users SET deleted_at = NULL, id_users_deleted_by = NULL, "
                        "is_active = true WHERE id_users = :i"
                    ),
                    {"i": id_users},
                )
                action = "désarchivé et réactivé"

            if arguments.reinitialiser:
                mot_de_passe = lire_le_mot_de_passe()
                verifier_le_mot_de_passe(mot_de_passe)
                await session.execute(
                    text("UPDATE users SET password_hash = :h WHERE id_users = :i"),
                    {"h": hash_password(mot_de_passe), "i": id_users},
                )
                action = "mot de passe remplacé"

        # Tous les droits de la table, et pas une liste écrite ici : un droit
        # ajouté par une migration future serait sinon oublié, et l'écran
        # correspondant resterait inaccessible au seul compte capable de
        # distribuer les droits.
        #
        # Le NOT EXISTS rend l'opération rejouable sans créer de doublon.
        accordes = await session.execute(
            text(
                """
                INSERT INTO user_permissions (id_users, id_permissions)
                SELECT :i, p.id_permissions
                FROM permissions p
                WHERE NOT EXISTS (
                    SELECT 1 FROM user_permissions up
                    WHERE up.id_users = :i
                      AND up.id_permissions = p.id_permissions
                      AND up.deleted_at IS NULL
                )
                """
            ),
            {"i": id_users},
        )
        await session.commit()

    print(
        f"Compte « {arguments.email} » : {action}.\n"
        f"Droits accordés à l'instant : {accordes.rowcount}, "
        f"sur {nombre_de_droits} existants."
    )
    print("\nSe connecter sur https://marketing.datumacademy.com")
    return 0


def main() -> int:
    analyseur = argparse.ArgumentParser(
        description="Crée (ou répare) le compte administrateur d'une installation.",
        epilog="Le mot de passe est demandé dans l'invite, ou lu dans ADMIN_PASSWORD.",
    )
    analyseur.add_argument("--email", required=True, help="Adresse de connexion.")
    analyseur.add_argument("--prenom", help="Prénom (création seulement).")
    analyseur.add_argument("--nom", help="Nom (création seulement).")
    analyseur.add_argument(
        "--reinitialiser",
        action="store_true",
        help="Remplace le mot de passe d'un compte existant.",
    )
    return asyncio.run(creer(analyseur.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
