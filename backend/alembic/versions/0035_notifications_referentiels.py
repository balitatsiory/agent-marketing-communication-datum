"""Notifications, lot NT1 : urgences, audiences et types d'événements, avec leurs valeurs.

Trois tables de référence (module 04, D15 à D20, D30 à D36). La table `notifications` actuelle
n'est pas touchée : elle est transformée au lot NT2.

Un type n'est actif que si le code l'émet déjà ; les autres sont semés inactifs et activés avec
leur module. Le texte n'est jamais stocké : il vient du modèle de phrase du type.

Trois textes s'écartent du document de conception, faute de donnée : `AUTORISATION_INCOMPLETE`
(la permission manquante n'est pas connue d'un relevé), `COMPTE_A_RECONNECTER` (le conseil à
suivre est gardé) et `CONFIRMATION_NON_ENVOYEE` (un événement par envoi, D34).

Revision : 0035
Révision précédente : 0034
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PRIORITES = (
    ("critical", "Critique", 1),
    ("to_process", "À traiter", 2),
    ("info", "Information", 3),
)

AUDIENCES = (
    ("author", "Auteur"),
    ("subject_user", "Personne concernée"),
    ("validators", "Relecteurs"),
    ("communication_team", "Équipe de communication"),
    ("administrators", "Administrateurs"),
    ("all_users", "Tout le monde"),
)

_PUBLICATION = "/publications/cycle/{id_publications}"
_COMPTE = "/reseaux/{id_social_accounts}"
# `/webinaires/<id>` n'existe pas : la fiche s'ouvre par ce paramètre (D30).
_WEBINAIRE = "/webinaires?fiche={id_webinars}"
_ENVOI = "/newsletter/envois?detail={id_newsletter_sends}"

CRITIQUE, A_TRAITER, INFO = "critical", "to_process", "info"
INT, PLT = "internal", "platform"

# code, label, urgence, audience, modèle de phrase, module, origine, bouton, adresse, actif
# fmt: off
TYPES = (
    # --- 02 Utilisateurs et droits
    ("INVITATION_ACCEPTEE", "Invitation acceptée", INFO, "administrators",
     "{user_name} a accepté l'invitation à rejoindre IAGORA",
     "02", INT, "Voir les utilisateurs", "/utilisateurs", False),
    ("DROITS_MODIFIES", "Droits modifiés", INFO, "subject_user",
     "Vos droits ont changé : {rights_summary}",
     "02", INT, None, None, False),
    # --- 03 Média
    ("IMPORT_REFUSE", "Import refusé", A_TRAITER, "author",
     "Import de « {file_name} » refusé : {reason}",
     "03", INT, "Ouvrir la médiathèque", "/medias", False),
    ("CONSENTEMENT_IA_MANQUANT", "Consentement IA manquant", CRITIQUE, "administrators",
     "Consentement IA manquant pour la photo de {person_name}",
     "03", INT, None, None, False),
    # --- 05 Comptes réseaux sociaux
    ("COMPTE_A_RECONNECTER", "Compte à reconnecter", CRITIQUE, "all_users",
     "Le compte {account_name} doit être reconnecté. {advice}",
     "05", PLT, "Voir le compte", _COMPTE, True),
    ("AUTORISATION_INCOMPLETE", "Autorisation incomplète", A_TRAITER, "all_users",
     "Autorisation incomplète pour {account_name}. {advice}",
     "05", PLT, "Voir le compte", _COMPTE, True),
    ("PUBLICATIONS_BLOQUEES_COMPTE", "Publications bloquées par un compte débranché",
     CRITIQUE, "author",
     "{count} publication(s) prévue(s) sur {account_name} ne partiront pas",
     "05", PLT, "Voir le compte", _COMPTE, False),
    # --- 06 Génération de contenu
    ("PROPOSITIONS_PRETES", "Propositions prêtes", INFO, "author",
     "{count} propositions prêtes pour {platforms}",
     "06", INT, None, None, False),
    ("GENERATION_ECHOUEE", "Génération échouée", A_TRAITER, "author",
     "La génération a échoué : {cause}",
     "06", INT, None, None, False),
    ("QUOTA_IA_ATTEINT", "Quota IA atteint", CRITIQUE, "all_users",
     "Quota IA atteint : nouvelles générations bloquées",
     "06", INT, None, None, False),
    ("MODELE_IA_INDISPONIBLE", "Modèle IA indisponible", A_TRAITER, "all_users",
     "Le modèle {model_name} ne répond plus",
     "06", INT, "Voir les modèles", "/modeles-ia_v2", False),
    # --- 07 Connecteurs
    ("ECHEC_RESEAU_REPETE", "Échecs réseau répétés", A_TRAITER, "all_users",
     "Échecs répétés vers {platform} : « {title} » en attente",
     "07", PLT, "Voir la publication", _PUBLICATION, False),
    ("REFUS_PLATEFORME", "Refus par la plateforme", A_TRAITER, "author",
     "{platform} a refusé « {title} » : {reason}",
     "07", PLT, "Voir la publication", _PUBLICATION, False),
    ("VERSION_API_FIN_DE_VIE", "Version d'API en fin de vie", A_TRAITER, "all_users",
     "La version {api_version} de {platform} arrive en fin de vie le {end_date}",
     "07", PLT, None, None, False),
    ("QUOTA_PUBLICATION_PROCHE", "Quota de publication proche", INFO, "author",
     "{used}/{limit} publications sur 24 h pour {platform}",
     "07", PLT, None, None, False),
    ("COMPTE_AJOUTE", "Compte ajouté", INFO, "all_users",
     "Le compte {account_name} ({platform}) a été raccordé",
     "07", PLT, "Voir le compte", _COMPTE, False),
    ("COMPTE_RETIRE", "Compte retiré", INFO, "all_users",
     "Le compte {account_name} ({platform}) a été retiré",
     "07", PLT, "Voir les comptes", "/reseaux", False),
    # --- 08 Publications
    ("PUBLICATION_A_VALIDER", "Publication à valider", A_TRAITER, "validators",
     "« {title} » attend votre validation",
     "08", INT, "Voir et valider", _PUBLICATION, True),
    ("PUBLICATION_A_CORRIGER", "Publication à corriger", A_TRAITER, "author",
     "« {title} » doit être corrigée : {reason}",
     "08", INT, "Voir et corriger", _PUBLICATION, True),
    ("PUBLICATION_REFUSEE", "Publication refusée", A_TRAITER, "author",
     "« {title} » a été refusée : {reason}",
     "08", INT, "Voir la publication", _PUBLICATION, True),
    ("PUBLICATION_APPROUVEE", "Publication approuvée", INFO, "author",
     "« {title} » a été approuvée",
     "08", INT, None, _PUBLICATION, True),
    ("PUBLICATION_ANNULEE", "Publication annulée", INFO, "author",
     "« {title} » a été annulée par {actor_name}",
     "08", INT, None, _PUBLICATION, True),
    ("PUBLICATION_NON_VALIDEE", "Publication non validée", CRITIQUE, "author",
     "« {title} » est prévue à {time} sans validation",
     "08", INT, "Voir la publication", _PUBLICATION, False),
    ("PUBLICATION_ECHOUEE", "Publication échouée", CRITIQUE, "author",
     "« {title} » n'a pas été publiée sur {platform} : {reason}",
     "08", PLT, "Voir la publication", _PUBLICATION, True),
    ("PUBLICATION_REPORTEE", "Publication reportée", A_TRAITER, "author",
     "« {title} » reportée à {new_time} (quota {platform})",
     "08", PLT, "Voir la publication", _PUBLICATION, False),
    ("PUBLICATION_CONFIRMEE", "Publication confirmée", INFO, "author",
     "« {title} » est publiée sur {platform}",
     "08", PLT, "Voir la publication", _PUBLICATION, True),
    # --- 10 Webinaires
    ("WEBINAIRE_CREE", "Webinaire créé", INFO, "all_users",
     "Webinaire « {title} » créé le {date}",
     "10", INT, "Voir le webinaire", _WEBINAIRE, False),
    ("WEBINAIRE_MODIFIE", "Webinaire modifié", INFO, "all_users",
     "Webinaire « {title} » modifié : {change}",
     "10", INT, "Voir le webinaire", _WEBINAIRE, False),
    ("WEBINAIRE_RETIRE", "Webinaire retiré", A_TRAITER, "all_users",
     "Webinaire « {title} » retiré : {publications_count} publication(s) liée(s) à revoir",
     "10", INT, "Voir le webinaire", _WEBINAIRE, False),
    ("CONFIRMATION_NON_ENVOYEE", "Confirmation non envoyée", CRITIQUE, "communication_team",
     "La confirmation de {recipient_count} inscrit(s) à « {title} » n'a pas pu être envoyée",
     "10", INT, "Voir l'envoi", _ENVOI, False),
    ("RAPPEL_NON_ENVOYE", "Rappel non envoyé", A_TRAITER, "communication_team",
     "Rappel non envoyé à {recipient_count} inscrit(s) pour « {title} »",
     "10", INT, "Voir l'envoi", _ENVOI, False),
    ("ZOOM_INJOIGNABLE", "Zoom injoignable", CRITIQUE, "all_users",
     "Création de la réunion Zoom impossible pour « {title} »",
     "10", PLT, "Voir le webinaire", _WEBINAIRE, False),
    # --- 11 Newsletters
    ("LOT_A_VALIDER", "Lot à valider", A_TRAITER, "validators",
     "La newsletter « {subject} » attend votre validation",
     "11", INT, "Voir l'envoi", _ENVOI, False),
    ("LOT_ENVOYE", "Lot envoyé", INFO, "communication_team",
     "Lot « {subject} » envoyé à {count} destinataires",
     "11", INT, "Voir l'envoi", _ENVOI, False),
    ("LIMITE_ENVOI_ATTEINTE", "Limite d'envoi atteinte", A_TRAITER, "communication_team",
     "Envoi suspendu : limite horaire atteinte, reprise à {resume_time}",
     "11", INT, "Voir l'envoi", _ENVOI, False),
    ("CONTACTS_AJOUTES", "Contacts ajoutés", INFO, "communication_team",
     "{count} contacts ajoutés à la liste depuis « {source} »",
     "11", INT, None, None, False),
    # --- 12 Messagerie
    ("MESSAGE_ENTRANT", "Message entrant", A_TRAITER, "communication_team",
     "Nouveau message de {sender} sur {platform}",
     "12", PLT, "Voir les messages", "/messages", False),
    ("FENETRE_BIENTOT_FERMEE", "Fenêtre de réponse bientôt fermée", CRITIQUE, "communication_team",
     "Il reste {hours} h pour répondre à {sender} sur {platform}",
     "12", PLT, "Voir les messages", "/messages", False),
    ("FENETRE_EXPIREE", "Fenêtre de réponse expirée", INFO, "communication_team",
     "La fenêtre de réponse avec {sender} sur {platform} est expirée",
     "12", PLT, "Voir les messages", "/messages", False),
    ("MESSAGE_LINKEDIN_LECTURE_SEULE", "Message LinkedIn (lecture seule)",
     INFO, "communication_team",
     "Message LinkedIn de {sender} : réponse hors IAGORA uniquement",
     "12", PLT, "Voir les messages", "/messages", False),
    ("REPONSE_PROPOSEE_A_VALIDER", "Réponse proposée à valider", A_TRAITER, "communication_team",
     "Une réponse proposée à {sender} attend validation",
     "12", INT, "Voir les messages", "/messages", False),
    # --- 13 Tableau de bord
    ("DONNEES_MANQUANTES", "Données manquantes", A_TRAITER, "all_users",
     "Données {platform} non reçues depuis {days} jours",
     "13", PLT, "Voir les comptes", "/reseaux", False),
    # --- 15 Base de connaissances
    ("INDEXATION_ECHOUEE", "Indexation échouée", A_TRAITER, "all_users",
     "Le document « {document} » n'a pas pu être indexé",
     "15", INT, None, None, False),
    # --- reprise des lignes de l'ancienne table (NT2), jamais émis
    ("NOTIFICATION_ANCIENNE", "Ancienne notification", INFO, "subject_user",
     "{title} — {body}",
     "04", INT, "Ouvrir", "{action_url}", False),
)
# fmt: on


def upgrade() -> None:
    priorites = op.create_table(
        "notification_priorities",
        sa.Column(
            "id_notification_priorities", sa.Integer, sa.Identity(always=False), nullable=False
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("label", sa.String(64), nullable=False),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="1 = le plus urgent."),
        sa.PrimaryKeyConstraint("id_notification_priorities", name="pk_notification_priorities"),
        sa.UniqueConstraint("code", name="uq_notification_priorities_code"),
        comment="Urgences d'une notification.",
    )
    audiences = op.create_table(
        "notification_audiences",
        sa.Column(
            "id_notification_audiences", sa.Integer, sa.Identity(always=False), nullable=False
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("label", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("id_notification_audiences", name="pk_notification_audiences"),
        sa.UniqueConstraint("code", name="uq_notification_audiences_code"),
        comment="Qui une notification concerne.",
    )
    types = op.create_table(
        "notification_event_types",
        sa.Column(
            "id_notification_event_types", sa.Integer, sa.Identity(always=False), nullable=False
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=False, comment="Nom du type et titre affiche."),
        sa.Column(
            "message_template",
            sa.String(255),
            nullable=False,
            comment="Phrase dont les {variables} viennent des valeurs de l'evenement.",
        ),
        sa.Column("source_module", sa.String(8), nullable=False, comment="Numero du module."),
        sa.Column("source_scope", sa.String(20), nullable=False, comment="internal ou platform."),
        sa.Column("id_notification_priorities", sa.Integer, nullable=False),
        sa.Column("id_notification_audiences", sa.Integer, nullable=False),
        sa.Column(
            "id_permissions",
            sa.Integer,
            comment="Droit dont les titulaires sont destinataires, a la place de l'audience.",
        ),
        sa.Column("action_label", sa.String(80), comment="Texte du bouton. Vide : pas de bouton."),
        sa.Column("action_route", sa.String(255), comment="Adresse de l'ecran, avec {variables}."),
        sa.Column(
            "is_active",
            sa.Boolean,
            nullable=False,
            server_default=sa.true(),
            comment="Faux tant que rien n'emet ce type.",
        ),
        sa.CheckConstraint(
            "source_scope IN ('internal', 'platform')",
            name="source_scope",
        ),
        sa.PrimaryKeyConstraint("id_notification_event_types", name="pk_notification_event_types"),
        sa.UniqueConstraint("code", name="uq_notification_event_types_code"),
        sa.ForeignKeyConstraint(
            ["id_notification_priorities"],
            ["notification_priorities.id_notification_priorities"],
            name="fk_notification_event_types_priority",
        ),
        sa.ForeignKeyConstraint(
            ["id_notification_audiences"],
            ["notification_audiences.id_notification_audiences"],
            name="fk_notification_event_types_audience",
        ),
        sa.ForeignKeyConstraint(
            ["id_permissions"],
            ["permissions.id_permissions"],
            name="fk_notification_event_types_permission",
        ),
        comment="Types d'evenements : leur phrase, leur urgence et leurs destinataires.",
    )

    op.bulk_insert(
        priorites,
        [{"code": code, "label": label, "sort_order": rang} for code, label, rang in PRIORITES],
    )
    op.bulk_insert(audiences, [{"code": code, "label": label} for code, label in AUDIENCES])
    connexion = op.get_bind()
    id_priorite = dict(
        connexion.execute(
            sa.text("SELECT code, id_notification_priorities FROM notification_priorities")
        ).all()
    )
    id_audience = dict(
        connexion.execute(
            sa.text("SELECT code, id_notification_audiences FROM notification_audiences")
        ).all()
    )
    op.bulk_insert(
        types,
        [
            {
                "code": code,
                "label": label,
                "message_template": phrase,
                "source_module": module,
                "source_scope": origine,
                "id_notification_priorities": id_priorite[urgence],
                "id_notification_audiences": id_audience[audience],
                "action_label": bouton,
                "action_route": adresse,
                "is_active": actif,
            }
            for (
                code,
                label,
                urgence,
                audience,
                phrase,
                module,
                origine,
                bouton,
                adresse,
                actif,
            ) in TYPES
        ],
    )


def downgrade() -> None:
    op.drop_table("notification_event_types")
    op.drop_table("notification_audiences")
    op.drop_table("notification_priorities")
