import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { EmailAccountDto, EmailAccountsApi } from '../../../core/api/email-accounts.api';
import {
  MailCategoryDto,
  MailTemplateDto,
  NewsletterApi,
  NewsletterSendDetailDto,
  NewsletterSendDto,
  NewsletterSettingsDto,
  NewsletterStatsDto,
  SendStatusDto,
} from '../../../core/api/newsletter.api';
import { NewsletterAudienceDto, WebinarDto, WebinarsApi } from '../../../core/api/webinars.api';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';

/** Sans valeur, le serveur retire la mention du message : rien ne bloque l'envoi. */
const VARIABLES_FACULTATIVES: readonly string[] = ['duree'];

/** Libellés des variables d'un message, tels qu'on les demande à l'écran. */
const LIBELLES_VARIABLES: Readonly<Record<string, string>> = {
  titre_webinaire: 'Titre du webinaire',
  date: 'Date',
  heure: 'Heure',
  fuseau: 'Fuseau horaire',
  duree: 'Durée',
  echeance: "Échéance (ex. : demain, dans une heure)",
  lien_acces: "Lien d'accès",
  lien_rediffusion: 'Lien de la rediffusion',
  lien_ressources: 'Lien des supports',
  nature_du_changement: 'Nature du changement',
  detail_du_changement: 'Détail du changement',
  ancienne_date: 'Ancienne date',
  points_cles: 'Points clés',
  duree_disponibilite: 'Durée de disponibilité',
};

/** Un destinataire saisi : « Nom <adresse> » ou une adresse seule. */
interface Destinataire {
  readonly email: string;
  readonly display_name: string | null;
}

/**
 * Lit une saisie libre en destinataires.
 *
 * Une ligne par destinataire, parce qu'un nom peut contenir une virgule : la
 * séparer par virgules couperait « Rakoto, Mialy » en deux adresses.
 */
export function lireDestinataires(saisie: string): Destinataire[] {
  const vus = new Set<string>();
  const lignes: Destinataire[] = [];
  for (const brute of saisie.split('\n')) {
    const ligne = brute.trim();
    if (!ligne) continue;
    const avecNom = /^(.*?)<([^>]+)>$/.exec(ligne);
    const email = (avecNom ? avecNom[2] : ligne).trim().toLowerCase();
    const nom = avecNom ? avecNom[1].trim().replace(/^"|"$/g, '') : '';
    if (!email.includes('@') || vus.has(email)) continue;
    vus.add(email);
    lignes.push({ email, display_name: nom || null });
  }
  return lignes;
}

/** Les lignes saisies qui ne sont pas une adresse : elles ne recevraient rien. */
export function lignesInvalides(saisie: string): string[] {
  return saisie
    .split('\n')
    .map((ligne) => ligne.trim())
    .filter((ligne) => {
      if (!ligne) return false;
      const avecNom = /<([^>]+)>$/.exec(ligne);
      return !/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test((avecNom ? avecNom[1] : ligne).trim());
    });
}

/**
 * Boîte d'envois, branchée sur l'API.
 *
 * Le compte d'envoi se choisit en tête : « Tous les comptes » cumule, un
 * compte précis isole ses envois et recalcule ses chiffres. Les chiffres ne
 * sont jamais mis en cache — le bouton Actualiser doit pouvoir montrer l'effet
 * d'un envoi fait à la seconde d'avant.
 */
@Component({
  selector: 'app-send-list',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, DecimalPipe, RouterLink, Topbar, Icon],
  templateUrl: './send-list.html',
  styleUrl: './send-list.scss',
})
export class SendList implements OnInit {
  private readonly api = inject(NewsletterApi);
  private readonly comptesApi = inject(EmailAccountsApi);
  private readonly session = inject(Session);

  protected readonly trail: readonly string[] = ['Événements', 'Newsletter', "Boîte d'envois"];

  protected readonly accounts = signal<readonly EmailAccountDto[]>([]);
  protected readonly categories = signal<readonly MailCategoryDto[]>([]);
  protected readonly statuses = signal<readonly SendStatusDto[]>([]);
  protected readonly templates = signal<readonly MailTemplateDto[]>([]);

  protected readonly stats = signal<NewsletterStatsDto | null>(null);
  protected readonly sends = signal<readonly NewsletterSendDto[]>([]);
  protected readonly total = signal(0);
  protected readonly pages = signal(0);
  protected readonly page = signal(1);
  protected readonly size = 20;

  /** `null` vaut « tous les comptes cumulés ». */
  protected readonly accountFilter = signal<number | null>(null);
  protected readonly categoryFilter = signal<string | null>(null);
  protected readonly statusFilter = signal<string | null>(null);
  protected readonly searchTerm = signal('');

  protected readonly opened = signal<NewsletterSendDetailDto | null>(null);
  protected readonly loading = signal(true);
  protected readonly refreshing = signal(false);
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly report = signal<{ ok: boolean; message: string } | null>(null);

  /** Formulaire d'envoi. `null` quand il est fermé. */
  protected readonly composer = signal<{
    id_mail_templates: number | null;
    id_email_accounts: number | null;
    event_title: string;
    recipients: string;
    /** Webinaire d'où viennent les valeurs préremplies. */
    id_webinars: number | null;
    /** Valeurs du message, par variable : rien n'est inventé, un champ vide bloque l'envoi. */
    variables: Record<string, string>;
    /** Prénom des destinataires saisis sans nom. */
    default_first_name: string;
    /** Tous les inscrits du webinaire, pris au moment de l'envoi. */
    webinar_audience: boolean;
    is_scheduled: boolean;
    /** Valeur d'un champ `datetime-local`, à l'heure du poste. */
    scheduled_at: string;
  } | null>(null);

  protected readonly settings = signal<NewsletterSettingsDto | null>(null);
  private readonly audience = signal<NewsletterAudienceDto | null>(null);
  protected readonly audienceCount = computed(() => this.audience()?.items.length ?? 0);
  protected readonly cancelling = signal(false);
  protected readonly cancelReason = signal('');
  /** Change à chaque ouverture ou fermeture d'une fiche d'envoi. */
  private view = 0;

  /* ---------- destinataires repris d'un webinaire ---------- */

  /** `?webinaire=12` : ouvre le formulaire avec les inscrits de ce webinaire. */
  readonly webinaire = input<string>();
  /** `?avis=1` : préremplit le message de report ou d'annulation de ce webinaire. */
  readonly avis = input<string>();

  private readonly webinarsApi = inject(WebinarsApi);
  protected readonly webinars = signal<readonly WebinarDto[]>([]);
  protected readonly audienceNote = signal<string | null>(null);
  protected readonly audienceLoading = signal(false);
  /** Numéro de la dernière reprise demandée : seule sa réponse compte. */
  private audienceRequest = 0;
  protected readonly canReadAudience = computed(() => this.session.has('manage_webinars'));

  protected readonly canSend = computed(() => this.session.has('send_newsletters'));
  protected readonly canManageAccounts = computed(() =>
    this.session.has('manage_email_accounts'),
  );

  protected readonly activeAccount = computed(
    () => this.accounts().find((compte) => compte.is_default) ?? null,
  );

  protected readonly publishedTemplates = computed(() =>
    this.templates().filter((modele) => modele.status === 'published'),
  );

  protected readonly parsedRecipients = computed(() =>
    lireDestinataires(this.composer()?.recipients ?? ''),
  );

  protected readonly invalidLines = computed(() =>
    lignesInvalides(this.composer()?.recipients ?? ''),
  );

  protected readonly selectedTemplate = computed(() => {
    const id = this.composer()?.id_mail_templates ?? null;
    return this.templates().find((modele) => modele.id_mail_templates === id) ?? null;
  });

  /** Variables à renseigner pour le modèle choisi. */
  protected readonly variablesToFill = computed(
    () => this.selectedTemplate()?.variables_to_fill ?? [],
  );

  /** Le message s'adresse-t-il à chacun par son prénom ? */
  protected readonly usesFirstName = computed(
    // La version qui partirait, pas le brouillon en cours d'édition.
    () => this.selectedTemplate()?.uses_first_name ?? false,
  );

  protected readonly unnamedRecipients = computed<readonly { email: string }[]>(() =>
    this.composer()?.webinar_audience
      ? (this.audience()?.items ?? []).filter((inscrit) => !inscrit.display_name)
      : this.parsedRecipients().filter((destinataire) => destinataire.display_name === null),
  );

  /** Variables encore vides : elles empêchent l'envoi, jamais une valeur d'exemple. */
  protected readonly emptyVariables = computed(() => {
    const valeurs = this.composer()?.variables ?? {};
    return this.variablesToFill().filter(
      (nom) => !this.estFacultative(nom) && !(valeurs[nom] ?? '').trim(),
    );
  });

  protected estFacultative(nom: string): boolean {
    return VARIABLES_FACULTATIVES.includes(nom);
  }

  protected readonly emptyVariableLabels = computed(() =>
    this.emptyVariables().map((nom) => this.libelleVariable(nom)),
  );

  protected readonly needsDefaultFirstName = computed(
    () => this.usesFirstName() && this.unnamedRecipients().length > 0,
  );

  protected libelleVariable(nom: string): string {
    return LIBELLES_VARIABLES[nom] ?? nom;
  }

  protected readonly hasActiveFilters = computed(
    () =>
      this.categoryFilter() !== null ||
      this.statusFilter() !== null ||
      this.searchTerm().trim().length > 0,
  );

  constructor() {
    void this.initialiser();
  }

  async ngOnInit(): Promise<void> {
    if (!this.canReadAudience()) return;
    try {
      const page = await this.webinarsApi.list({ size: 100, sort: 'date', direction: 'desc' });
      this.webinars.set(page.items);
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    }
  }

  /**
   * Choisit un webinaire : ses inscrits (hors désabonnés) deviennent les destinataires, pris au
   * moment de l'envoi. La liste ne se recopie dans la saisie que sur demande.
   */
  protected async chargerInscrits(valeur: string): Promise<void> {
    const id = Number(valeur);
    const numero = this.oublierAudience();
    // Les destinataires précédents partent tout de suite : ils ne doivent pas
    // rester sous le nom du webinaire qu'on vient de choisir.
    this.composer.update((etat) =>
      etat === null
        ? etat
        : { ...etat, recipients: '', id_webinars: null, webinar_audience: false },
    );
    if (!id) return;
    this.audienceLoading.set(true);
    try {
      const audience = await this.webinarsApi.audience(id);
      if (numero !== this.audienceRequest) return;
      // Titre, date, heure, durée et liens du webinaire préremplissent les valeurs du message.
      const fournies = this.canSend() ? (await this.api.webinarVariables(id)).variables : {};
      if (numero !== this.audienceRequest) return;
      this.audience.set(audience);
      this.composer.update((etat) =>
        etat === null
          ? etat
          : {
              ...etat,
              webinar_audience: true,
              event_title: audience.title.slice(0, 200),
              id_webinars: id,
              // Les valeurs du webinaire remplacent celles du précédent ; les autres restent.
              variables: { ...etat.variables, ...fournies },
            },
      );
      this.audienceNote.set(
        `${audience.items.length} inscrit(s)` +
          (audience.excluded_unsubscribed
            ? `, ${audience.excluded_unsubscribed} désabonné(s) écarté(s).`
            : '.'),
      );
    } catch (erreur) {
      if (numero === this.audienceRequest) this.error.set(toApiError(erreur).message);
    } finally {
      if (numero === this.audienceRequest) this.audienceLoading.set(false);
    }
  }

  /** Rend caduque toute reprise en cours et renvoie le numéro de la suivante. */
  private oublierAudience(): number {
    this.audienceNote.set(null);
    this.audience.set(null);
    this.audienceLoading.set(false);
    return ++this.audienceRequest;
  }

  private async initialiser(): Promise<void> {
    try {
      const [comptes, categories, statuts, modeles] = await Promise.all([
        this.comptesApi.list(),
        this.api.categories(),
        this.api.sendStatuses(),
        this.api.templates({ size: 100, status: 'published' }),
      ]);
      this.accounts.set(comptes);
      this.categories.set(categories);
      this.statuses.set(statuts);
      this.templates.set(modeles.items);
      this.settings.set(await this.api.settings());
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    }
    await this.recharger();
    const demande = this.webinaire();
    if (demande && this.canSend() && this.canReadAudience()) {
      this.ouvrirComposer();
      await this.chargerInscrits(demande);
      if (this.avis()) await this.preremplirAvis(Number(demande));
    }
  }

  /** Modèle et valeurs du changement à annoncer. Rien ne part : le formulaire reste à valider. */
  private async preremplirAvis(idWebinars: number): Promise<void> {
    try {
      const avis = await this.api.webinarNotice(idWebinars);
      if (!avis.kind) return;
      this.composer.update((etat) =>
        // Un autre webinaire choisi entre-temps garde la main.
        etat === null || etat.id_webinars !== idWebinars
          ? etat
          : {
              ...etat,
              id_mail_templates: avis.id_mail_templates ?? etat.id_mail_templates,
              variables: { ...etat.variables, ...avis.variables },
            },
      );
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    }
  }

  /** Recharge chiffres et liste ensemble : ils doivent parler du même instant. */
  protected async recharger(): Promise<void> {
    this.refreshing.set(true);
    this.error.set(null);
    try {
      const [stats, page] = await Promise.all([
        this.api.stats(this.accountFilter()),
        this.api.sends({
          page: this.page(),
          size: this.size,
          id_email_accounts: this.accountFilter(),
          category_code: this.categoryFilter(),
          status_code: this.statusFilter(),
          search: this.searchTerm().trim() || null,
        }),
      ]);
      this.stats.set(stats);
      this.sends.set(page.items);
      this.total.set(page.total);
      this.pages.set(page.pages);
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    } finally {
      this.refreshing.set(false);
      this.loading.set(false);
    }
  }

  // -------------------------------------------------------------------------
  // Filtres et pagination
  // -------------------------------------------------------------------------

  protected async choisirCompte(valeur: string): Promise<void> {
    this.accountFilter.set(valeur === '' ? null : Number(valeur));
    this.page.set(1);
    await this.recharger();
  }

  protected async filtrerCategorie(code: string): Promise<void> {
    this.categoryFilter.update((courant) => (courant === code ? null : code));
    this.page.set(1);
    await this.recharger();
  }

  protected async filtrerStatut(code: string): Promise<void> {
    this.statusFilter.update((courant) => (courant === code ? null : code));
    this.page.set(1);
    await this.recharger();
  }

  protected async rechercher(terme: string): Promise<void> {
    this.searchTerm.set(terme);
    this.page.set(1);
    await this.recharger();
  }

  protected async reinitialiser(): Promise<void> {
    this.categoryFilter.set(null);
    this.statusFilter.set(null);
    this.searchTerm.set('');
    this.page.set(1);
    await this.recharger();
  }

  protected async allerPage(numero: number): Promise<void> {
    if (numero < 1 || (this.pages() > 0 && numero > this.pages())) return;
    this.page.set(numero);
    await this.recharger();
  }

  protected compteurCategorie(code: string): number {
    return this.stats()?.by_category.find((ligne) => ligne.code === code)?.count ?? 0;
  }

  protected compteurStatut(code: string): number {
    return this.stats()?.by_status.find((ligne) => ligne.code === code)?.count ?? 0;
  }

  // -------------------------------------------------------------------------
  // Détail d'un envoi
  // -------------------------------------------------------------------------

  protected async ouvrir(envoi: NewsletterSendDto): Promise<void> {
    this.error.set(null);
    const vue = ++this.view;
    try {
      const fiche = await this.api.send(envoi.id_newsletter_sends);
      if (vue === this.view) this.opened.set(fiche);
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    }
  }

  protected fermer(): void {
    this.view += 1;
    this.opened.set(null);
    this.cancelling.set(false);
    this.cancelReason.set('');
  }

  /** Annule un envoi programmé ou en cours ; ce qui est parti ne se rappelle pas. */
  protected annulerEnvoi(): Promise<void> {
    return this.surEnvoiOuvert(async (id) => {
      const envoi = await this.api.cancelSend(id, this.cancelReason().trim() || null);
      this.cancelling.set(false);
      this.cancelReason.set('');
      return envoi;
    });
  }

  /** Renvoie aux seuls destinataires en échec. */
  protected relancer(): Promise<void> {
    return this.surEnvoiOuvert((id) => this.api.retrySend(id));
  }

  private async surEnvoiOuvert(
    action: (id: number) => Promise<NewsletterSendDetailDto>,
  ): Promise<void> {
    const envoi = this.opened();
    if (envoi === null || this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    const vue = this.view;
    try {
      const fiche = await action(envoi.id_newsletter_sends);
      // Fermée ou remplacée entre-temps : la réponse ne la rouvre pas.
      if (vue === this.view) this.opened.set(fiche);
      await this.recharger();
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    } finally {
      this.busy.set(false);
    }
  }

  protected etatDestinataire(ligne: NewsletterSendDetailDto['recipients'][number]): string {
    if (ligne.is_delivered) return 'Accepté';
    if (ligne.sending_until && new Date(ligne.sending_until).getTime() > Date.now()) {
      return 'Envoi en cours';
    }
    if (ligne.retry_after) return 'Nouvel essai prévu';
    if (!ligne.sent_at) return ligne.is_rejected ? 'Écarté' : 'En attente';
    return ligne.is_rejected ? 'Abandonné' : 'Refusé';
  }

  protected classeDestinataire(ligne: NewsletterSendDetailDto['recipients'][number]): string {
    if (ligne.is_delivered) return 'status-published';
    const enDepart =
      !!ligne.sending_until && new Date(ligne.sending_until).getTime() > Date.now();
    return ligne.sent_at && !ligne.retry_after && !enDepart ? 'status-failed' : 'status-scheduled';
  }

  protected majOption(champ: 'webinar_audience' | 'is_scheduled', valeur: boolean): void {
    this.composer.update((etat) => (etat === null ? etat : { ...etat, [champ]: valeur }));
    // Reprendre la main sur la liste : les inscrits sont recopiés dans la saisie.
    if (champ === 'webinar_audience' && !valeur) {
      const lignes = (this.audience()?.items ?? [])
        .map((p) => (p.display_name ? `${p.display_name} <${p.email}>` : p.email))
        .join('\n');
      this.composer.update((etat) => (etat === null ? etat : { ...etat, recipients: lignes }));
    }
  }

  // -------------------------------------------------------------------------
  // Nouvel envoi
  // -------------------------------------------------------------------------

  protected readonly showComposerErrors = signal(false);

  protected ouvrirComposer(): void {
    if (this.busy()) return;
    this.report.set(null);
    this.showComposerErrors.set(false);
    this.oublierAudience();
    this.composer.set({
      id_mail_templates: this.publishedTemplates()[0]?.id_mail_templates ?? null,
      id_email_accounts: this.accountFilter() ?? this.activeAccount()?.id_email_accounts ?? null,
      event_title: '',
      recipients: '',
      id_webinars: null,
      variables: {},
      default_first_name: '',
      webinar_audience: false,
      is_scheduled: false,
      scheduled_at: '',
    });
  }

  protected fermerComposer(): void {
    if (this.busy()) return;
    this.oublierAudience();
    this.composer.set(null);
  }

  protected majVariable(nom: string, valeur: string): void {
    this.composer.update((etat) =>
      etat === null ? etat : { ...etat, variables: { ...etat.variables, [nom]: valeur } },
    );
  }

  protected majComposer(
    champ: 'event_title' | 'recipients' | 'default_first_name' | 'scheduled_at',
    valeur: string,
  ): void {
    this.composer.update((etat) => (etat === null ? etat : { ...etat, [champ]: valeur }));
  }

  protected majComposerId(
    champ: 'id_mail_templates' | 'id_email_accounts',
    valeur: string,
  ): void {
    this.composer.update((etat) =>
      etat === null ? etat : { ...etat, [champ]: valeur === '' ? null : Number(valeur) },
    );
  }

  /** Reprend les destinataires de l'envoi ouvert : on renvoie souvent au même monde. */
  protected reprendreLesDestinataires(): void {
    const envoi = this.opened();
    if (envoi === null) return;
    const lignes = envoi.recipients
      .map((ligne) => (ligne.display_name ? `${ligne.display_name} <${ligne.email}>` : ligne.email))
      .join('\n');
    this.composer.update((etat) =>
      etat === null ? etat : { ...etat, recipients: lignes, webinar_audience: false },
    );
  }

  protected readonly sendBlockers = computed<readonly string[]>(() => {
    const etat = this.composer();
    if (etat === null) return [];
    const manque: string[] = [];
    if (etat.id_mail_templates === null) manque.push('un modèle publié');
    if (this.emptyVariables().length > 0) {
      manque.push(...this.emptyVariableLabels());
    }
    if (etat.webinar_audience) {
      if (!etat.is_scheduled && this.audienceCount() === 0) manque.push('au moins un inscrit');
    } else {
      if (this.parsedRecipients().length === 0) manque.push('au moins un destinataire valide');
      if (this.invalidLines().length > 0) manque.push('la correction des adresses non valides');
    }
    if (etat.is_scheduled && !(new Date(etat.scheduled_at).getTime() > Date.now())) {
      manque.push('une date à venir');
    }
    if (this.needsDefaultFirstName() && etat.default_first_name.trim() === '') {
      manque.push('un prénom par défaut');
    }
    if (this.audienceLoading()) manque.push('la fin du chargement des inscrits');
    return manque;
  });

  protected readonly envoiValide = computed(
    () => this.composer() !== null && this.sendBlockers().length === 0,
  );

  protected async envoyer(): Promise<void> {
    if (this.busy()) return;
    const etat = this.composer();
    if (etat === null) return;
    if (!this.envoiValide() || etat.id_mail_templates === null) {
      this.showComposerErrors.set(true);
      return;
    }

    this.busy.set(true);
    this.error.set(null);
    this.report.set(null);
    try {
      const envoi = await this.api.createSend({
        id_mail_templates: etat.id_mail_templates,
        id_email_accounts: etat.id_email_accounts,
        event_title: etat.event_title.trim() || null,
        id_webinars: etat.id_webinars,
        recipients: etat.webinar_audience ? [] : this.parsedRecipients(),
        webinar_audience: etat.webinar_audience,
        scheduled_at: etat.is_scheduled ? new Date(etat.scheduled_at).toISOString() : null,
        variables: {
          ...etat.variables,
          // Le prénom par défaut ne sert qu'aux destinataires sans nom.
          ...(etat.default_first_name.trim() ? { prenom: etat.default_first_name.trim() } : {}),
        },
      });
      this.composer.set(null);
      const ecartes = envoi.excluded_unsubscribed
        ? ` ${envoi.excluded_unsubscribed} adresse(s) désabonnée(s) écartée(s).`
        : '';
      this.report.set({
        ok: envoi.status_code === 'sent' || envoi.status_code === 'scheduled',
        message:
          (envoi.status_code === 'scheduled'
            ? 'Envoi programmé.'
            : envoi.status_code === 'sent'
              ? `Envoi accepté pour les ${envoi.delivered_count} destinataires.`
              : `${envoi.delivered_count} message(s) accepté(s) sur ${envoi.recipient_count}. ${envoi.failure_note ?? ''}`) +
          ecartes,
      });
      this.page.set(1);
      await this.recharger();
      this.opened.set(envoi);
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    } finally {
      this.busy.set(false);
    }
  }

  // -------------------------------------------------------------------------
  // Affichage
  // -------------------------------------------------------------------------

  protected statutModifier(code: string): string {
    switch (code) {
      case 'sent':
        return 'status-published';
      case 'scheduled':
        return 'status-scheduled';
      case 'in_progress':
        return 'status-review';
      case 'failed':
      case 'partial':
        return 'status-failed';
      default:
        return 'status-draft';
    }
  }

  /** Vrai quand l'envoi a réellement été tenté : sinon ni remis ni rejets. */
  protected tente(envoi: NewsletterSendDto): boolean {
    return ['sent', 'partial', 'failed', 'in_progress'].includes(envoi.status_code);
  }
}
