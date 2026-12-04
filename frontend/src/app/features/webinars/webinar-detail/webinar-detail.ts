import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import {
  NewsletterApi,
  NewsletterSendDto,
  WebinarNoticeDto,
} from '../../../core/api/newsletter.api';
import {
  PublicationsApi,
  PublicationSummaryDto,
} from '../../../core/api/publications.api';
import {
  RegistrationDto,
  WebinarDetailDto,
  WebinarReferenceDto,
  WebinarsApi,
  ChangeNoticeDto,
  ChangeNoticeInput,
} from '../../../core/api/webinars.api';
import { speakerName, speakerSubtitle } from '../../../core/models/speaker';
import { publicationLinkTarget } from './publication-link-url';
import { Session } from '../../../core/services/session';
import { Dialog } from '../../../shared/dialog/dialog';
import { downloadFile, fileSlug } from '../../../shared/download';
import { Icon } from '../../../shared/icon/icon';
import { Pager } from '../../../shared/pager/pager';
import { SpeakerAvatar } from '../../../shared/speaker-avatar/speaker-avatar';
import { RegistrationChart } from '../registration-chart/registration-chart';
import { ChangeNoticeDialog } from '../change-notice/change-notice';
import { WebinarSends } from '../webinar-sends/webinar-sends';
import {
  ANOMALY_LABELS,
  dateBlock,
  durationLabel,
  longSchedule,
  publicFormUrl,
  statusModifier,
} from '../webinar-format';

type Tab = 'detail' | 'registrations' | 'sends' | 'publications';

const TAILLES_INSCRITS = [10, 25, 50] as const;

/** Réglages de la réunion Zoom, dans les mots de l'équipe. */
const ZOOM_SETTINGS: Readonly<Record<string, string>> = {
  waiting_room: 'Salle d’attente',
  join_before_host: 'Entrée avant l’hôte',
  mute_upon_entry: 'Micros coupés à l’entrée',
  host_video: 'Caméra de l’hôte',
  participant_video: 'Caméra des participants',
  auto_recording: 'Enregistrement',
  approval_type: 'Inscription',
  meeting_authentication: 'Authentification exigée',
  registrants_email_notification: 'Courriel aux inscrits',
};
const APPROBATION: Readonly<Record<number, string>> = {
  0: 'approbation automatique',
  1: 'approbation manuelle',
  2: 'non demandée',
};
const TYPES_ZOOM: Readonly<Record<number, string>> = {
  1: 'instantanée',
  2: 'programmée',
  3: 'récurrente sans horaire fixe',
  8: 'récurrente à horaire fixe',
};
const ENREGISTREMENT: Readonly<Record<string, string>> = {
  none: 'aucun',
  local: 'sur l’ordinateur',
  cloud: 'dans le cloud Zoom',
};

function valeurReglage(nom: string, valeur: string | number | boolean): string {
  if (nom === 'approval_type') return APPROBATION[Number(valeur)] ?? String(valeur);
  if (nom === 'auto_recording') return ENREGISTREMENT[String(valeur)] ?? String(valeur);
  if (typeof valeur === 'boolean') return valeur ? 'oui' : 'non';
  return String(valeur);
}

/**
 * Fiche d'un webinaire — pop-up de la maquette 12b.
 *
 * Une réunion Zoom est relue à l'ouverture : la fiche gardée en base
 * s'affiche tout de suite, la réponse de Zoom la remplace quand elle arrive.
 */
@Component({
  selector: 'app-webinar-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    DatePipe,
    RouterLink,
    Dialog,
    Icon,
    Pager,
    RegistrationChart,
    SpeakerAvatar,
    WebinarSends,
    ChangeNoticeDialog,
  ],
  templateUrl: './webinar-detail.html',
  styleUrl: './webinar-detail.scss',
})
export class WebinarDetailDialog {
  readonly id = input.required<number>();
  readonly closed = output<void>();
  /** La fiche a changé : la liste doit se relire. */
  readonly changed = output<void>();

  private readonly api = inject(WebinarsApi);
  private readonly publicationsApi = inject(PublicationsApi);
  private readonly newsletterApi = inject(NewsletterApi);
  private readonly session = inject(Session);

  protected readonly dateBlock = dateBlock;
  protected readonly durationLabel = durationLabel;
  protected readonly longSchedule = longSchedule;
  protected readonly statusModifier = statusModifier;
  protected readonly publicFormUrl = publicFormUrl;
  protected readonly speakerName = speakerName;
  protected readonly speakerSubtitle = speakerSubtitle;

  protected readonly canManage = computed(() => this.session.has('manage_webinars'));
  protected readonly canReadPublications = computed(() => this.session.has('read_publications'));
  protected readonly canSend = computed(() => this.session.has('send_newsletters'));
  protected readonly canManageTemplates = computed(() =>
    this.session.has('manage_mail_templates'),
  );
  protected readonly canCreateMeetings = computed(() =>
    this.session.has('create_zoom_meetings'),
  );

  protected readonly webinar = signal<WebinarDetailDto | null>(null);
  protected readonly reference = signal<WebinarReferenceDto | null>(null);
  protected readonly tab = signal<Tab>('detail');
  protected readonly language = signal<'fr' | 'en'>('fr');
  protected readonly error = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly busy = signal(false);
  /** Fiche en cours de relecture sur Zoom : une autre peut l'être en même temps. */
  private readonly refreshingId = signal<number | null>(null);
  protected readonly refreshing = computed(() => this.refreshingId() === this.id());
  /** Compte les écritures terminées : une relecture partie avant est périmée. */
  private writes = 0;
  protected readonly zoomError = signal<string | null>(null);
  protected readonly copied = signal<string | null>(null);
  protected readonly confirming = signal<'archive' | 'schedule' | 'cancel' | null>(null);
  protected readonly cancelReason = signal('');
  /** Annulation en attente de son message aux inscrits (WEB-13). */
  protected readonly cancelNotice = signal<ChangeNoticeDto | null>(null);
  protected readonly cancelError = signal<string | null>(null);

  /* ---------- envois ---------- */

  protected readonly canSeeSends = computed(() => this.canManage() || this.canSend());
  protected readonly sends = signal<readonly NewsletterSendDto[] | null>(null);
  protected readonly sendsTotal = signal(0);
  protected readonly sendsLoading = signal(false);
  protected readonly automaticSending = signal<boolean | null>(null);
  /** Numéro de la dernière lecture demandée : seule sa réponse compte. */
  private sendsRequest = 0;

  /** Report ou annulation que les inscrits n'ont pas reçu. `null` : rien à proposer. */
  protected readonly toAnnounce = signal<WebinarNoticeDto | null>(null);
  /** Ce qui peut changer la réponse : la fiche, son état, sa date. */
  private readonly noticeKey = computed(() => {
    const fiche = this.webinar();
    return fiche ? `${fiche.id_webinars}|${fiche.status_code}|${fiche.starts_at}` : null;
  });
  protected readonly visualExpanded = signal(false);

  /* ---------- inscrits ---------- */

  protected readonly registrations = signal<readonly RegistrationDto[]>([]);
  protected readonly registrationPage = signal(1);
  protected readonly registrationPages = signal(0);
  protected readonly registrationTotal = signal(0);
  protected readonly registrationSizes = TAILLES_INSCRITS;
  protected readonly registrationSize = signal<number>(TAILLES_INSCRITS[0]);
  protected readonly exporting = signal(false);
  /** Numéro de la dernière lecture demandée : seule sa réponse compte. */
  private registrationRequest = 0;
  protected readonly erasing = signal<number | null>(null);
  protected readonly newRegistration = signal({
    email: '',
    first_name: '',
    last_name: '',
    has_newsletter_consent: false,
  });

  /* ---------- publications ---------- */

  protected readonly newLink = signal({ type_code: '', platform_code: '', url: '', label: '' });
  protected readonly catalogPublications = signal<readonly PublicationSummaryDto[]>([]);
  protected readonly catalogLoading = signal(false);
  protected readonly catalogError = signal<string | null>(null);
  protected readonly catalogSearch = signal('');
  protected readonly catalogTypeCode = signal('');
  private catalogLoaded = false;

  /** Ce qui est déjà lié : les publications par identifiant, les posts par adresse. */
  private readonly linked = computed(() => {
    const links = this.webinar()?.publication_links ?? [];
    return {
      ids: new Set(links.flatMap((l) => (l.id_publications ? [l.id_publications] : []))),
      urls: new Set(links.flatMap((l) => (l.url ? [l.url.trim()] : []))),
    };
  });

  protected readonly filteredCatalogPublications = computed<readonly PublicationSummaryDto[]>(() => {
    const term = this.catalogSearch().trim().toLowerCase();
    const list = this.catalogPublications();
    if (!term) return list;
    return list.filter(
      (pub) =>
        pub.title.toLowerCase().includes(term) ||
        pub.caption.toLowerCase().includes(term) ||
        (pub.account_display_name?.toLowerCase().includes(term) ?? false) ||
        pub.platform_codes.some((code) => code.toLowerCase().includes(term)),
    );
  });

  protected readonly publicationTypes = computed(() => {
    const passe = this.webinar()?.status_code === 'past';
    return (this.reference()?.publication_types ?? []).filter(
      (type) => passe || (type.code !== 'summary' && type.code !== 'replay'),
    );
  });

  protected readonly description = computed(() => {
    const fiche = this.webinar();
    if (!fiche) return null;
    return this.language() === 'en'
      ? fiche.description_en
      : (fiche.description ?? null);
  });

  protected readonly hasEnglish = computed(() => !!this.webinar()?.description_en);

  protected readonly zoomSettings = computed(() => {
    const reglages = this.webinar()?.zoom_meeting?.settings ?? {};
    return Object.entries(reglages)
      .filter(([nom]) => nom in ZOOM_SETTINGS)
      .map(([nom, valeur]) => ({ label: ZOOM_SETTINGS[nom], value: valeurReglage(nom, valeur) }));
  });

  /** L'export préfixe ses motifs par « a_valider : » ; le libellé le dit déjà. */
  protected readonly dateHint = computed(() =>
    this.webinar()?.date_hint?.replace(/^a_valider\s*:\s*/, ''),
  );

  protected readonly zoomType = computed(() => {
    const type = this.webinar()?.zoom_meeting?.type;
    return type ? (TYPES_ZOOM[type] ?? String(type)) : null;
  });

  protected readonly anomalies = computed(() =>
    (this.webinar()?.anomalies ?? []).map((code) => ANOMALY_LABELS[code] ?? code),
  );

  /** Le format de l'adresse d'inscription dépend du mode choisi. */
  protected readonly registrationLink = computed(() => {
    const fiche = this.webinar();
    if (!fiche) return null;
    return fiche.form_slug ? publicFormUrl(fiche.form_slug) : fiche.registration_url;
  });

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => void this.ouvrir(id));
    });
    effect(() => {
      const cle = this.noticeKey();
      untracked(() => {
        void this.chargerAvis(cle);
        void this.chargerEnvois(cle);
      });
    });
    void this.api
      .reference()
      .then((reference) => this.reference.set(reference))
      .catch((erreur) => this.error.set(toApiError(erreur).message));
  }

  private async ouvrir(id: number): Promise<void> {
    this.webinar.set(null);
    this.tab.set('detail');
    this.language.set('fr');
    this.error.set(null);
    this.notice.set(null);
    this.zoomError.set(null);
    this.confirming.set(null);
    this.cancelNotice.set(null);
    this.cancelReason.set('');
    this.visualExpanded.set(false);
    // La liste d'une autre fiche ne doit pas rester sous ce titre.
    this.registrations.set([]);
    this.registrationTotal.set(0);
    this.erasing.set(null);
    try {
      const fiche = await this.api.get(id);
      if (this.id() !== id) return;
      this.webinar.set(fiche);
      if (fiche.external_zoom_meeting_id && fiche.id_zoom_accounts && this.canManage()) {
        void this.refreshFromZoom();
      }
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    }
  }

  private async chargerAvis(cle: string | null): Promise<void> {
    this.toAnnounce.set(null);
    if (cle === null || !this.canManage() || !this.canSend()) return;
    try {
      const avis = await this.newsletterApi.webinarNotice(Number(cle.split('|')[0]));
      // Une autre fiche, ou une autre date, depuis la demande : réponse périmée.
      if (this.noticeKey() === cle) this.toAnnounce.set(avis.kind ? avis : null);
    } catch (erreur) {
      if (this.noticeKey() === cle) this.error.set(toApiError(erreur).message);
    }
  }

  /** Les envois suivent la fiche : une date ou un état changé les déplace ou les annule. */
  private async chargerEnvois(cle: string | null): Promise<void> {
    const numero = ++this.sendsRequest;
    this.sends.set(null);
    this.sendsTotal.set(0);
    this.sendsLoading.set(false);
    if (cle !== null) await this.lireEnvois(Number(cle.split('|')[0]), numero);
  }

  protected async actualiserEnvois(): Promise<void> {
    await this.lireEnvois(this.id(), ++this.sendsRequest);
  }

  private async lireEnvois(id: number, numero: number): Promise<void> {
    if (!this.canSeeSends()) return;
    this.sendsLoading.set(true);
    try {
      const [page, reglages] = await Promise.all([
        this.newsletterApi.sends({ id_webinars: id, size: 100 }),
        this.newsletterApi.settings(),
      ]);
      if (numero !== this.sendsRequest) return;
      this.sends.set(page.items);
      this.sendsTotal.set(page.total);
      this.automaticSending.set(reglages.automatic_sending);
    } catch (erreur) {
      if (numero === this.sendsRequest) this.error.set(toApiError(erreur).message);
    } finally {
      if (numero === this.sendsRequest) this.sendsLoading.set(false);
    }
  }

  protected installerModeleAnnulation(): Promise<void> {
    return this.agir(async () => {
      await this.newsletterApi.installCancellationTemplate();
      await this.chargerAvis(this.noticeKey());
    });
  }

  private async relire(): Promise<void> {
    const id = this.id();
    const fiche = await this.api.get(id);
    if (this.id() === id) this.webinar.set(fiche);
  }

  /** Exécute une écriture : un seul geste à la fois, l'erreur affichée telle quelle. */
  private async agir(geste: () => Promise<void>): Promise<void> {
    if (this.busy()) return;
    const id = this.id();
    this.busy.set(true);
    this.error.set(null);
    this.notice.set(null);
    try {
      await geste();
    } catch (erreur) {
      if (this.id() === id) this.error.set(toApiError(erreur).message);
    } finally {
      this.writes++;
      this.busy.set(false);
    }
  }

  protected async refreshFromZoom(): Promise<void> {
    const id = this.id();
    if (this.refreshingId() === id) return;
    const writes = this.writes;
    this.refreshingId.set(id);
    this.zoomError.set(null);
    try {
      const fiche = await this.api.refreshFromZoom(id);
      if (this.id() === id && this.writes === writes) this.webinar.set(fiche);
      this.changed.emit();
    } catch (erreur) {
      if (this.id() === id) this.zoomError.set(toApiError(erreur).message);
    } finally {
      if (this.refreshingId() === id) this.refreshingId.set(null);
    }
  }

  protected setTab(tab: Tab): void {
    this.tab.set(tab);
    this.error.set(null);
    this.notice.set(null);
    if (tab === 'registrations') void this.loadRegistrations(1);
    // Le serveur déplace et fait partir les envois de son côté : on relit à l'ouverture.
    if (tab === 'sends') void this.actualiserEnvois();
    if (tab === 'publications') {
      const defaultType = this.publicationTypes()[0]?.code ?? '';
      this.newLink.update((lien) => ({
        ...lien,
        type_code: defaultType,
      }));
      if (!this.catalogTypeCode()) this.catalogTypeCode.set(defaultType);
      if (this.canManage() && this.canReadPublications() && !this.catalogLoaded) {
        void this.loadCatalogPublications();
      }
    }
  }

  protected async copy(texte: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(texte);
      this.copied.set(texte);
      setTimeout(() => this.copied.set(null), 1500);
    } catch {
      this.error.set('Copie impossible : sélectionnez l’adresse à la main.');
    }
  }

  /* ---------- fiche ---------- */

  protected schedule(): Promise<void> {
    const id = this.id();
    return this.agir(async () => {
      this.confirming.set(null);
      const fiche = await this.api.schedule(id);
      // La liste se relit même si une autre fiche a été ouverte entre-temps.
      this.changed.emit();
      if (this.id() !== id) return;
      this.webinar.set(fiche);
      this.notice.set('Webinaire validé.');
    });
  }

  /**
   * WEB-1 : annule, avec un motif facultatif gardé au journal. S'il y a des
   * inscrits à prévenir, le message se valide d'abord (WEB-13).
   */
  protected cancelWebinar(): Promise<void> {
    const id = this.id();
    return this.agir(async () => {
      const preparation = await this.api.changeNotice(id, 'cancellation');
      if (this.id() !== id) return;
      if (preparation.required) {
        this.cancelError.set(null);
        this.cancelNotice.set(preparation);
        return;
      }
      await this.annuler(id, null);
    });
  }

  protected async cancelWithNotice(variables: Record<string, string>): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.cancelError.set(null);
    // La fiche ouverte peut changer pendant l'envoi : le résultat reste celui de celle-ci.
    const id = this.id();
    try {
      await this.annuler(id, { variables });
    } catch (erreur) {
      const motif = toApiError(erreur);
      if (motif.code !== 'notice_not_delivered') {
        if (this.id() === id) this.cancelError.set(motif.message);
        return;
      }
      // Le webinaire est annulé : la fiche se relit, et l'échec du message reste affiché.
      this.changed.emit();
      if (this.id() !== id) return;
      this.cancelNotice.set(null);
      this.confirming.set(null);
      // Dit avant la relecture, pour ne pas être perdu si elle échoue.
      this.error.set(motif.message);
      try {
        const fiche = await this.api.get(id);
        if (this.id() === id) this.webinar.set(fiche);
      } catch {
        // La fiche affichée date d'avant l'annulation ; le message ci-dessus reste.
      }
    } finally {
      this.busy.set(false);
    }
  }

  private async annuler(id: number, message: ChangeNoticeInput | null): Promise<void> {
    const fiche = await this.api.cancel(id, this.cancelReason().trim() || null, message);
    this.changed.emit();
    // Une autre fiche est ouverte : sa confirmation et son motif restent les siens.
    if (this.id() !== id) return;
    this.confirming.set(null);
    this.cancelNotice.set(null);
    this.cancelReason.set('');
    this.webinar.set(fiche);
    this.notice.set(
      message ? 'Webinaire annulé : le message aux inscrits est parti.' : 'Webinaire annulé.',
    );
  }

  protected archive(): Promise<void> {
    const id = this.id();
    return this.agir(async () => {
      await this.api.archive(id);
      this.changed.emit();
      if (this.id() === id) this.closed.emit();
    });
  }

  protected confirmDate(): Promise<void> {
    const id = this.id();
    return this.agir(async () => {
      const fiche = await this.api.update(id, { is_date_confirmed: true });
      this.changed.emit();
      if (this.id() === id) this.webinar.set(fiche);
    });
  }

  protected linkPage(idPage: number): Promise<void> {
    return this.agir(async () => {
      await this.api.linkPage(idPage, this.id());
      await this.relire();
      this.changed.emit();
    });
  }

  /* ---------- inscrits ---------- */

  protected async loadRegistrations(
    page: number,
    taille: number = this.registrationSize(),
  ): Promise<void> {
    const id = this.id();
    const numero = ++this.registrationRequest;
    const perime = (): boolean => numero !== this.registrationRequest || this.id() !== id;
    try {
      const reponse = await this.api.registrations(id, page, taille);
      if (perime()) return;
      // La dernière ligne de la dernière page vient de partir : on recule.
      if (reponse.pages > 0 && page > reponse.pages) {
        await this.loadRegistrations(reponse.pages, taille);
        return;
      }
      this.registrations.set(reponse.items);
      this.registrationPage.set(reponse.page);
      this.registrationPages.set(reponse.pages);
      this.registrationTotal.set(reponse.total);
      // La taille suit les lignes affichées : une demande ratée ne la change pas.
      this.registrationSize.set(taille);
    } catch (erreur) {
      if (!perime()) this.error.set(toApiError(erreur).message);
    }
  }

  protected chooseRegistrationSize(taille: number): Promise<void> {
    return this.loadRegistrations(1, taille);
  }

  protected async exportRegistrations(): Promise<void> {
    const fiche = this.webinar();
    if (!fiche || this.exporting()) return;
    this.exporting.set(true);
    this.error.set(null);
    this.notice.set(null);
    try {
      const fichier = await this.api.exportRegistrations(fiche.id_webinars);
      const nom = fileSlug(fiche.title) || String(fiche.id_webinars);
      // « sv-SE » écrit la date du poste au format AAAA-MM-JJ ; toISOString donnerait celle d'UTC.
      const jour = new Date().toLocaleDateString('sv-SE');
      downloadFile(fichier, `inscrits-${nom}-${jour}.csv`);
    } catch (erreur) {
      if (this.id() === fiche.id_webinars) this.error.set(toApiError(erreur).message);
    } finally {
      this.exporting.set(false);
    }
  }

  protected typeRegistration(champ: 'email' | 'first_name' | 'last_name', valeur: string): void {
    this.newRegistration.update((saisie) => ({ ...saisie, [champ]: valeur }));
  }

  protected setNewConsent(accord: boolean): void {
    this.newRegistration.update((saisie) => ({ ...saisie, has_newsletter_consent: accord }));
  }

  protected addRegistration(): Promise<void> {
    return this.agir(async () => {
      const ajoute = await this.api.addRegistration(this.id(), this.newRegistration());
      this.newRegistration.set({
        email: '',
        first_name: '',
        last_name: '',
        has_newsletter_consent: false,
      });
      this.notice.set(
        ajoute.zoom_error
          ? `Inscription enregistrée, mais refusée par Zoom : ${ajoute.zoom_error}`
          : 'Inscription enregistrée.',
      );
      await this.apresInscription(1);
    });
  }

  protected syncRegistrants(): Promise<void> {
    return this.agir(async () => {
      const bilan = await this.api.syncRegistrants(this.id());
      this.notice.set(
        `${bilan.found} inscrit(s) lu(s) sur Zoom, ${bilan.created} ajouté(s).`,
      );
      await this.apresInscription(1);
    });
  }

  protected toggleConsent(inscription: RegistrationDto): Promise<void> {
    return this.agir(async () => {
      await this.api.setConsent(
        this.id(),
        inscription.id_webinar_registrations,
        !inscription.has_newsletter_consent,
      );
      await this.apresInscription(this.registrationPage());
    });
  }

  protected retryZoom(inscription: RegistrationDto): Promise<void> {
    return this.agir(async () => {
      await this.api.pushToZoom(this.id(), inscription.id_webinar_registrations);
      await this.apresInscription(this.registrationPage());
    });
  }

  protected erase(inscription: RegistrationDto): Promise<void> {
    return this.agir(async () => {
      await this.api.anonymize(this.id(), inscription.id_webinar_registrations);
      this.erasing.set(null);
      await this.apresInscription(this.registrationPage());
    });
  }

  private async apresInscription(page: number): Promise<void> {
    await Promise.all([this.loadRegistrations(page), this.relire()]);
    this.changed.emit();
  }

  /* ---------- publications ---------- */

  protected typeLink(champ: 'type_code' | 'platform_code' | 'url' | 'label', valeur: string): void {
    this.newLink.update((lien) => ({ ...lien, [champ]: valeur }));
  }

  protected addLink(): Promise<void> {
    return this.agir(async () => {
      const saisie = this.newLink();
      await this.api.addPublicationLink(this.id(), {
        type_code: saisie.type_code,
        url: saisie.url.trim(),
        platform_code: saisie.platform_code || null,
        label: saisie.label.trim() || null,
      });
      this.newLink.set({ ...saisie, url: '', label: '' });
      await this.relire();
    });
  }

  protected removeLink(idLink: number): Promise<void> {
    return this.agir(async () => {
      await this.api.removePublicationLink(this.id(), idLink);
      await this.relire();
    });
  }

  protected async loadCatalogPublications(): Promise<void> {
    this.catalogLoading.set(true);
    this.catalogError.set(null);
    try {
      const page = await this.publicationsApi.list({ page: 1, size: 50, sort: 'recent' });
      // Un post importé sans adresse n'a aucune page : il ne peut pas être lié.
      this.catalogPublications.set(
        page.items.filter((pub) => publicationLinkTarget(pub) !== null),
      );
      this.catalogLoaded = true;
    } catch (erreur) {
      this.catalogError.set(toApiError(erreur).message);
    } finally {
      this.catalogLoading.set(false);
    }
  }

  protected isPublicationLinked(pub: PublicationSummaryDto): boolean {
    const target = publicationLinkTarget(pub);
    if (target === null) return false;
    return 'url' in target
      ? this.linked().urls.has(target.url)
      : this.linked().ids.has(target.id_publications);
  }

  protected publicationLabel(pub: PublicationSummaryDto): string {
    const title = pub.title.trim();
    if (title) return title.slice(0, 200);
    const firstLine = pub.caption.split('\n').map((l) => l.trim()).find(Boolean) ?? '';
    return (firstLine || `Publication #${pub.id_publications}`).slice(0, 200);
  }

  protected linkExistingPublication(pub: PublicationSummaryDto): Promise<void> {
    const typeCode = this.catalogTypeCode() || this.publicationTypes()[0]?.code || 'promotion';
    const knownPlatforms = new Set((this.reference()?.platforms ?? []).map((p) => p.code));
    const platformCode = pub.platform_codes.find((c) => knownPlatforms.has(c)) ?? null;
    const label = this.publicationLabel(pub);
    const target = publicationLinkTarget(pub);
    if (target === null) return Promise.resolve();
    return this.agir(async () => {
      await this.api.addPublicationLink(this.id(), {
        type_code: typeCode,
        ...target,
        platform_code: platformCode,
        label,
      });
      this.notice.set(`« ${label} » liée au webinaire.`);
      await this.relire();
    });
  }
}
