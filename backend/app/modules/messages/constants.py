"""Constantes du module Messagerie."""

from datetime import timedelta

DROIT_LIRE = "read_messages"
DROIT_REPONDRE = "reply_messages"

RESEAUX = ("facebook", "instagram")

CANAL_PRIVE = "dm"
CANAL_COMMENTAIRE = "comment"
CANAL_MENTION = "mention"
CANAUX = (CANAL_PRIVE, CANAL_COMMENTAIRE, CANAL_MENTION)

# Une conversation attend une réponse tant que la dernière parole est au contact.
A_REPONDRE = "pending"
REPONDUE = "replied"
STATUTS = (A_REPONDRE, REPONDUE)

ENTRANT = "in"
SORTANT = "out"
SENS = (ENTRANT, SORTANT)

RECU = "received"
EN_COURS = "sending"
ENVOYE = "sent"
ECHEC = "failed"
ETATS_ENVOI = (RECU, EN_COURS, ENVOYE, ECHEC)

BROUILLON_PRET = "done"
BROUILLON_ECHOUE = "failed"
ETATS_BROUILLON = (BROUILLON_PRET, BROUILLON_ECHOUE)

# Meta : 24 heures après le dernier message de la personne pour lui répondre en privé.
# Les commentaires et les mentions n'ont pas cette limite.
FENETRE = timedelta(hours=24)

# Longueur maximale d'une réponse, par réseau et par canal (limites de Meta).
LONGUEURS_MAX = {
    ("facebook", CANAL_PRIVE): 2000,
    ("instagram", CANAL_PRIVE): 1000,
    ("facebook", CANAL_COMMENTAIRE): 8000,
    ("instagram", CANAL_COMMENTAIRE): 2200,
    ("facebook", CANAL_MENTION): 8000,
    ("instagram", CANAL_MENTION): 2200,
}
LONGUEUR_MAX = max(LONGUEURS_MAX.values())

# Un envoi resté « en cours » aussi longtemps a été interrompu : son sort est inconnu.
ENVOI_ABANDONNE = timedelta(minutes=5)
# Un événement qui échoue autant de fois n'est plus repris tout seul.
ESSAIS_MAX = 5

# Ce que Meta doit nous envoyer : à cocher dans le tableau de bord de l'application.
CHAMPS_PAGE = ("messages", "messaging_postbacks", "message_echoes", "feed", "mention")
CHAMPS_INSTAGRAM = ("messages", "comments", "mentions")
# Droits que doit porter le jeton enregistré, en plus de ceux de la publication.
DROITS_DU_JETON = (
    ("Messages privés", ("pages_messaging", "pages_manage_metadata", "instagram_manage_messages")),
    (
        "Commentaires et mentions",
        ("pages_read_user_content", "pages_manage_engagement", "instagram_manage_comments"),
    ),
)
COMMANDE_ABONNEMENT = "docker compose exec api python -m app.outils.abonner_page_meta --abonner"
