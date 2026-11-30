"""Constantes métier du module Messagerie unifiée (module 12)."""

PLATFORMS_MESSAGERIE = ("instagram", "facebook")
CHANNELS_MESSAGERIE = ("dm", "comment", "mention")
STATUSES_CONVERSATION = ("pending", "replied")
ORIGINS_CONVERSATION = (
    "organic",
    "click_to_direct",
    "comment_private_reply",
    "story_mention",
)
AI_STATES = ("none", "generating", "ready", "error")
SENDER_TYPES = ("user", "agent")

# Modèles IA de référence avec tarif indicatif par 1M de tokens (USD)
DEFAULT_AI_MODELS: tuple[dict[str, object], ...] = (
    {
        "model_id": "gemini-2.5-flash",
        "label": "gemini-2.5-flash",
        "rate_per_million": 0.15,
    },
    {
        "model_id": "gemini-4-hydrogen",
        "label": "gemini-4-hydrogen",
        "rate_per_million": 0.40,
    },
    {
        "model_id": "claude-sonnet-4.6",
        "label": "claude-sonnet-4.6",
        "rate_per_million": 3.00,
    },
    {
        "model_id": "gpt-5.2",
        "label": "gpt-5.2",
        "rate_per_million": 2.50,
    },
)

DEFAULT_MODEL_RATES: dict[str, float] = {
    str(m["model_id"]): float(m["rate_per_million"]) for m in DEFAULT_AI_MODELS
}

# Base documentaire DATUM Academy pour la réponse assistée (RAG)
DATUM_KNOWLEDGE_BASE: tuple[dict[str, object], ...] = (
    {
        "keywords": ("frais", "scolarit", "tarif", "prix", "paiement", "mensualit", "master", "coût"),
        "confidence": 97,
        "tokens_used": 1940,
        "sources": [
            {
                "title": "Catalogue_Formations_2026.pdf",
                "section": "p. 11 — Master Intelligence Artificielle",
            },
            {
                "title": "FAQ_Admissions_DATUM.md",
                "section": "Échelonnement sans frais",
            },
        ],
        "draft": (
            "Bonjour {first_name} ! Merci pour votre intérêt envers notre Master Intelligence Artificielle.\n\n"
            "Les frais de scolarité s'élèvent à 2 800 000 Ar (ou 620 € à l'international) pour l'année complète, "
            "payables en 4 mensualités sans frais dès validation de votre dossier.\n\n"
            "Souhaitez-vous que je vous envoie la brochure détaillée ?"
        ),
    },
    {
        "keywords": ("certification", "diplôme", "reconnu", "international", "accréditation"),
        "confidence": 94,
        "tokens_used": 1820,
        "sources": [
            {
                "title": "Catalogue_Formations_2026.pdf",
                "section": "Certifications & Accréditations",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Nos certifications DATUM Academy sont vérifiables en ligne "
            "et reconnues par nos 45 entreprises partenaires à Madagascar et à l'international."
        ),
    },
    {
        "keywords": ("en ligne", "distanciel", "présentiel", "bootcamp", "cours", "hybride"),
        "confidence": 96,
        "tokens_used": 1760,
        "sources": [
            {
                "title": "Catalogue_Formations_2026.pdf",
                "section": "Format Hybride & Distanciel Live",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Oui, le Bootcamp Data Analyst est accessible 100 % en ligne "
            "en classes virtuelles interactives (avec replays et mentorat individuel), ainsi qu'en "
            "présentiel sur notre campus à Antananarivo."
        ),
    },
    {
        "keywords": ("stage", "emploi", "insertion", "carrière", "partenaire", "débouché"),
        "confidence": 96,
        "tokens_used": 1850,
        "sources": [
            {
                "title": "FAQ_Admissions_DATUM.md",
                "section": "Insertion professionnelle & Stages",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Oui, notre cellule Carrière accompagne chaque apprenant "
            "pendant 3 mois après la soutenance auprès de nos 45 entreprises partenaires."
        ),
    },
    {
        "keywords": ("python", "prérequis", "débutant", "niveau", "math"),
        "confidence": 95,
        "tokens_used": 1910,
        "sources": [
            {
                "title": "Catalogue_Formations_2026.pdf",
                "section": "Prérequis & Remise à niveau",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Un niveau débutant suffit : un module préparatoire intensif "
            "de 2 semaines sur Python et les bases mathématiques est inclus."
        ),
    },
    {
        "keywords": ("slide", "replay", "conférence", "webinaire", "support"),
        "confidence": 92,
        "tokens_used": 1420,
        "sources": [
            {
                "title": "FAQ_Admissions_DATUM.md",
                "section": "Événements & Replays",
            }
        ],
        "draft": (
            "Merci beaucoup {first_name} ! Oui, le support de présentation et le replay viennent "
            "d'être envoyés par email à tous les inscrits."
        ),
    },
    {
        "keywords": ("sql", "power bi", "courte", "soir", "samedi", "professionnel"),
        "confidence": 96,
        "tokens_used": 1690,
        "sources": [
            {
                "title": "Catalogue_Formations_2026.pdf",
                "section": "Certificat SQL & Power BI",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Oui, notre certificat SQL & Business Intelligence dure 4 semaines "
            "en format cours du soir et samedi matin."
        ),
    },
    {
        "keywords": ("date", "limite", "inscription", "rentrée", "cohorte", "candidature"),
        "confidence": 96,
        "tokens_used": 1720,
        "sources": [
            {
                "title": "FAQ_Admissions_DATUM.md",
                "section": "Calendrier des rentrées 2026",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Les inscriptions pour la prochaine cohorte sont ouvertes "
            "jusqu'au vendredi 12 décembre à 18h.\n\n"
            "Souhaitez-vous le lien direct vers le formulaire de candidature ?"
        ),
    },
    {
        "keywords": ("ordinateur", "pc", "matériel", "puissant", "gpu", "travaux pratiques"),
        "confidence": 94,
        "tokens_used": 1650,
        "sources": [
            {
                "title": "FAQ_Admissions_DATUM.md",
                "section": "Matériel requis & Cloud GPU",
            }
        ],
        "draft": (
            "Bonjour {first_name} ! Un ordinateur standard avec une connexion internet suffit : "
            "nous fournissons des environnements cloud préconfigurés (GPU inclus) pour tous les ateliers IA."
        ),
    },
)

DEFAULT_RAG_FALLBACK: dict[str, object] = {
    "confidence": 91,
    "tokens_used": 1180,
    "sources": [
        {
            "title": "FAQ_Admissions_DATUM.md",
            "section": "Accueil & Orientation candidats",
        }
    ],
    "draft": (
        "Bonjour {first_name} ! Bienvenue chez DATUM Academy. Comment pouvons-nous vous "
        "accompagner aujourd'hui dans votre projet de formation en Data Science ou "
        "Intelligence Artificielle ?"
    ),
}
