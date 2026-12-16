import { Routes } from '@angular/router';

import { authGuard } from './core/guards/auth-guard';
import { permissionGuard } from './core/guards/permission-guard';
import { AppShell } from './layout/app-shell/app-shell';

/**
 * Routes de l'application.
 *
 * Les URL sont en français : ce sont des libellés visibles par
 * l'utilisateur, au même titre qu'un titre d'écran. Les identifiants du
 * code, eux, restent en anglais.
 *
 * Les écrans encore à construire passent par `PendingScreen` : leur
 * route existe, ce qui garde la navigation vérifiable de bout en bout.
 * Les valeurs de `data` de ces routes sont liées aux entrées de
 * `PendingScreen` par `withComponentInputBinding()`, activé dans
 * `app.config.ts`.
 */
export const routes: Routes = [
  {
    path: 'connexion',
    title: 'Connexion · IAGORA',
    loadComponent: () => import('./features/auth/login/login').then((m) => m.Login),
  },
  /* Formulaire public d'inscription : hors de la coquille, sans session. */
  {
    path: 'desabonnement/:token',
    title: 'Désinscription · IAGORA',
    loadComponent: () => import('./features/unsubscribe/unsubscribe').then((m) => m.Unsubscribe),
  },
  {
    path: 'inscription/:slug',
    title: 'Inscription · Datum Academy',
    loadComponent: () =>
      import('./features/public-registration/public-registration').then(
        (m) => m.PublicRegistration,
      ),
  },
  {
    path: '',
    component: AppShell,
    // Tous les écrans de la coquille exigent une session ouverte.
    canActivate: [authGuard],
    children: [
      {
        path: 'tableau-de-bord',
        title: 'Tableau de bord · IAGORA',
        loadComponent: () =>
          import('./features/dashboard/overview/overview').then((m) => m.Overview),
      },


      {
        path: 'publications',
        title: 'Publications · IAGORA',
        loadComponent: () =>
          import('./features/publications/publication-list/publication-list').then(
            (m) => m.PublicationList,
          ),
      },


      {
        path: 'publications/nouvelle',
        title: 'Créer une publication · IAGORA',
        canActivate: [permissionGuard('create_publications')],
        loadComponent: () =>
          import('./features/generation/publication-composer/publication-composer').then(
            (m) => m.PublicationComposer,
          ),
      },


      // « Générer » ouvre une demande et redirige vers son adresse : /publications/generer/:id.
      {
        path: 'publications/generer',
        title: 'Générer une publication · IAGORA',
        canActivate: [permissionGuard('create_publications')],
        loadComponent: () =>
          import('./features/generation/generation-start/generation-start').then(
            (m) => m.GenerationStart,
          ),
      },
      {
        path: 'publications/generer/:id',
        title: 'Générer une publication · IAGORA',
        canActivate: [permissionGuard('create_publications')],
        loadComponent: () =>
          import('./features/generation/publication-generator/publication-generator').then(
            (m) => m.PublicationGenerator,
          ),
      },
      // Ancienne adresse de la version 2, gardée pour les favoris.
      { path: 'publications/generer_v2', redirectTo: 'publications/generer', pathMatch: 'full' },
      {
        path: 'publications/generations',
        title: 'Historique des générations · IAGORA',
        canActivate: [permissionGuard('create_publications')],
        loadComponent: () =>
          import('./features/generation/generation-history/generation-history').then(
            (m) => m.GenerationHistory,
          ),
      },

      // Nouveau cycle de vie (lot P3a), à côté de l'ancien jusqu'à P3b et P5.
      {
        path: 'publications/cycle',
        title: 'Cycle de validation · IAGORA',
        loadComponent: () =>
          import('./features/publications/publication-cycle-list/publication-cycle-list').then(
            (m) => m.PublicationCycleList,
          ),
      },
      {
        path: 'publications/cycle/:id',
        title: 'Publication · IAGORA',
        loadComponent: () =>
          import('./features/publications/publication-cycle-detail/publication-cycle-detail').then(
            (m) => m.PublicationCycleDetail,
          ),
      },
      {
        // Les fiches de l'ancien circuit n'existent plus (lot P5) : ses numéros ne
        // correspondent à rien dans le nouveau, on revient à la liste.
        path: 'publications/:id',
        redirectTo: 'publications',
      },


      {
        path: 'medias',
        title: 'Médiathèque · IAGORA',
        canActivate: [permissionGuard('manage_media')],
        loadComponent: () =>
          import('./features/media/media-library/media-library').then((m) => m.MediaLibrary),
      },

      {
        path: 'medias-de-reference',
        title: 'Médias de référence · IAGORA',
        canActivate: [permissionGuard('manage_media_reference')],
        loadComponent: () =>
          import('./features/media-references/media-reference-list/media-reference-list').then(
            (m) => m.MediaReferenceList,
          ),
      },


      {
        path: 'calendrier',
        title: 'Calendrier éditorial · IAGORA',
        loadComponent: () =>
          import('./features/calendar/editorial-calendar/editorial-calendar').then(
            (m) => m.EditorialCalendar,
          ),
      },

      {
        path: 'messages',
        title: 'Messages unifiés · IAGORA',
        canActivate: [permissionGuard('read_messages')],
        loadComponent: () =>
          import('./features/messages/unified-inbox/unified-inbox').then((m) => m.UnifiedInbox),
      },

      {
        path: 'webinaires/nouveau',
        title: 'Nouveau webinaire · IAGORA',
        canActivate: [permissionGuard('manage_webinars')],
        loadComponent: () =>
          import('./features/webinars/webinar-editor/webinar-editor').then(
            (m) => m.WebinarEditor,
          ),
      },


      {
        path: 'webinaires/:id/modifier',
        title: 'Modifier un webinaire · IAGORA',
        canActivate: [permissionGuard('manage_webinars')],
        loadComponent: () =>
          import('./features/webinars/webinar-editor/webinar-editor').then(
            (m) => m.WebinarEditor,
          ),
      },


      {
        path: 'webinaires/comptes-zoom',
        title: 'Comptes Zoom · IAGORA',
        canActivate: [permissionGuard('manage_zoom_accounts')],
        loadComponent: () =>
          import('./features/webinars/zoom-accounts/zoom-accounts').then(
            (m) => m.ZoomAccounts,
          ),
      },


      {
        path: 'webinaires',
        title: 'Webinaires · IAGORA',
        loadComponent: () =>
          import('./features/webinars/webinar-directory/webinar-directory').then(
            (m) => m.WebinarDirectory,
          ),
      },


      {
        path: 'newsletter/envois',
        title: "Boîte d'envois · IAGORA",
        loadComponent: () =>
          import('./features/newsletter/send-list/send-list').then((m) => m.SendList),
      },

      {
        path: 'newsletter/modeles',
        title: 'Modèles de mail · IAGORA',
        loadComponent: () =>
          import('./features/newsletter/template-library/template-library').then(
            (m) => m.TemplateLibrary,
          ),
      },

      {
        path: 'newsletter/comptes-envoi',
        title: "Comptes d'envoi · IAGORA",
        canActivate: [permissionGuard('manage_email_accounts')],
        loadComponent: () =>
          import('./features/newsletter/sender-accounts/sender-accounts').then(
            (m) => m.SenderAccounts,
          ),
      },

      { path: 'newsletter', pathMatch: 'full', redirectTo: 'newsletter/envois' },

      {
        path: 'reseaux/retour-linkedin',
        title: 'Connexion LinkedIn · IAGORA',
        canActivate: [permissionGuard('manage_social_accounts')],
        loadComponent: () =>
          import('./features/networks/linkedin-return/linkedin-return').then(
            (m) => m.LinkedinReturn,
          ),
      },
      {
        path: 'reseaux/:id',
        title: 'Fiche compte réseau social · IAGORA',
        loadComponent: () =>
          import('./features/networks/network-detail/network-detail').then((m) => m.NetworkDetail),
      },
      {
        path: 'reseaux',
        title: 'Réseaux & plateformes · IAGORA',
        loadComponent: () =>
          import('./features/networks/network-list/network-list').then((m) => m.NetworkList),
      },



      /* ---------- écrans prévus, pages à construire ---------- */
      {
        path: 'historique',
        title: 'Historique des activités · IAGORA',
        data: {
          title: 'Historique des activités',
          trail: ['Mesurer', 'Historique des activités'],
          icon: 'history',
          mockup: '7b',
        },


        loadComponent: () =>
          import('./features/placeholder/pending-screen').then((m) => m.PendingScreen),
      },


      {
        path: 'notifications',
        title: 'Notifications · IAGORA',
        loadComponent: () =>
          import('./features/notifications/notification-center/notification-center').then(
            (m) => m.NotificationCenter,
          ),
      },


      {
        path: 'modeles-ia',
        title: 'Modèles IA · IAGORA',
        loadComponent: () =>
          import('./features/admin/ai-models/ai-models').then((m) => m.AiModels),
      },

      {
        path: 'modeles-ia_v2',
        title: 'Modèles IA v2 (OpenRouter) · IAGORA',
        canActivate: [permissionGuard('manage_ai_models')],
        loadComponent: () =>
          import('./features/admin/ai-models-v2/ai-models-v2').then((m) => m.AiModelsV2),
      },

      {
        path: 'bac-a-sable-ia',
        title: 'Bac à sable IA · IAGORA',
        canActivate: [permissionGuard('manage_ai_models')],
        loadComponent: () =>
          import('./features/admin/ai-sandbox/ai-sandbox').then((m) => m.AiSandbox),
      },

      {
        path: 'admin/prompts/system',
        title: 'Prompts système · IAGORA',
        canActivate: [permissionGuard('manage_ai_models')],
        data: { kind: 'system' },
        loadComponent: () =>
          import('./features/admin/ai-prompts/ai-prompts').then((m) => m.AiPrompts),
      },

      {
        path: 'admin/prompts/templates',
        title: 'Prompt templates · IAGORA',
        canActivate: [permissionGuard('manage_ai_models')],
        data: { kind: 'template' },
        loadComponent: () =>
          import('./features/admin/ai-prompts/ai-prompts').then((m) => m.AiPrompts),
      },


      {
        path: 'parametres/modeles-ia',
        pathMatch: 'full',
        redirectTo: 'modeles-ia',
      },


      {
        path: 'utilisateurs',
        title: 'Habilitations et utilisateurs · IAGORA',
        canActivate: [permissionGuard('manage_users')],
        loadComponent: () =>
          import('./features/admin/user-list/user-list').then((m) => m.UserList),
      },

      {
        path: 'droits',
        title: 'Référentiel des droits · IAGORA',
        canActivate: [permissionGuard('manage_users')],
        loadComponent: () =>
          import('./features/admin/permission-list/permission-list').then(
            (m) => m.PermissionList,
          ),
      },

      {
        path: 'acces-refuse',
        title: 'Accès refusé · IAGORA',
        loadComponent: () =>
          import('./features/auth/access-denied/access-denied').then((m) => m.AccessDenied),
      },


      {
        path: 'profil',
        title: 'Profil · IAGORA',
        data: {
          title: 'Profil',
          trail: ['Mon compte', 'Profil'],
          icon: 'users',
          /* `mockup` est omis : « non maquettée » est déjà la valeur
             par défaut de PendingScreen. */
        },
        loadComponent: () =>
          import('./features/placeholder/pending-screen').then((m) => m.PendingScreen),
      },

      {
        path: 'parametres',
        title: 'Paramètres · IAGORA',
        data: {
          title: 'Paramètres',
          trail: ['Administrer', 'Paramètres'],
          icon: 'gear',
          mockup: 'non maquettée',
        },


        loadComponent: () =>
          import('./features/placeholder/pending-screen').then((m) => m.PendingScreen),
      },



      { path: '', pathMatch: 'full', redirectTo: 'tableau-de-bord' },
    ],
  },

  { path: '**', redirectTo: 'tableau-de-bord' },
];
