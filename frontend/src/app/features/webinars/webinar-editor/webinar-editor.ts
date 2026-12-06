import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { ApiError, toApiError } from '../../../core/api/api-error';
import {
  LinkMode,
  MeetingSettings,
  PublicationLinkCreate,
  RegistrationMode,
  RegistrationPageDto,
  WebinarDetailDto,
  WebinarInput,
  WebinarReferenceDto,
  WebinarsApi,
  ChangeNoticeDto,
  ChangeNoticeInput,
} from '../../../core/api/webinars.api';
import { ZoomAccountDto, ZoomAccountsApi } from '../../../core/api/zoom-accounts.api';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Dialog } from '../../../shared/dialog/dialog';
import { Icon } from '../../../shared/icon/icon';
import { ChangeNoticeDialog } from '../change-notice/change-notice';
import { SpeakerPicker } from '../speaker-picker/speaker-picker';
import { VisualPicker } from '../visual-picker/visual-picker';
import { longSchedule } from '../webinar-format';

const DUREES = [30, 45, 60, 90] as const;
/** Délai minimal (en minutes) avant le début d'un webinaire. */
const MIN_WEBINAR_LEAD_MINUTES = 60;
const MIN_WEBINAR_LEAD_MS = MIN_WEBINAR_LEAD_MINUTES * 60_000;
/** Fuseaux affichés par Zoom ; l'heure saisie, elle, est toujours en GMT. */
const FUSEAUX = [
  'UTC',
  'Africa/Dakar',
  'Africa/Casablanca',
  'Africa/Porto-Novo',
  'Europe/Paris',
  'Indian/Antananarivo',
] as const;
const MOT_DE_PASSE = /^[A-Za-z0-9@\-_*]{1,10}$/;

const REGLAGES_PAR_DEFAUT: MeetingSettings = {
  passcode: null,
  waiting_room: true,
  join_before_host: false,
  mute_upon_entry: true,
  host_video: true,
  participant_video: false,
  auto_recording: 'none',
  email_notification: true,
};

type BooleanSetting =
  | 'waiting_room'
  | 'join_before_host'
  | 'mute_upon_entry'
  | 'host_video'
  | 'participant_video'
  | 'email_notification';

/**
 * Nouveau webinaire, ou modification d'une fiche.
 *
 * - Un brouillon ne demande que le titre ; « Valider » exige catégorie, date,
 *   heure et lien (décisions du 11/11/2026).
 * - La date et l'heure se saisissent en GMT.
 * - Valider un webinaire « Zoom » crée la réunion sur le compte choisi. Une
 *   fois créée, titre, date, durée et lien se modifient sur zoom.us : IAGORA
 *   n'a pas le droit de les changer, et les grise.
 */
@Component({
  selector: 'app-webinar-editor',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Topbar, Icon, Dialog, VisualPicker, SpeakerPicker, ChangeNoticeDialog],
  templateUrl: './webinar-editor.html',
  styleUrl: './webinar-editor.scss',
})
export class WebinarEditor implements OnInit {
  /** Identifiant de la fiche à modifier, lié à la route `webinaires/:id/modifier`. */
  readonly id = input<string>();
  /** Date pré-sélectionnée (AAAA-MM-JJ), transmise par exemple depuis le calendrier. */
  readonly dateParam = input<string | undefined>(undefined, { alias: 'date' });

  private readonly api = inject(WebinarsApi);
  private readonly zoomApi = inject(ZoomAccountsApi);
  private readonly session = inject(Session);
  private readonly router = inject(Router);

  /** Report en attente de son message aux inscrits (WEB-13). */
  protected readonly rescheduleNotice = signal<ChangeNoticeDto | null>(null);
  protected readonly noticeError = signal<string | null>(null);

  protected readonly durations = DUREES;
  protected readonly timezones = FUSEAUX;

  protected readonly canManage = computed(() => this.session.has('manage_webinars'));
  protected readonly canCreateMeetings = computed(() =>
    this.session.has('create_zoom_meetings'),
  );

  protected readonly reference = signal<WebinarReferenceDto | null>(null);
  protected readonly accounts = signal<readonly ZoomAccountDto[]>([]);
  protected readonly freePages = signal<readonly RegistrationPageDto[]>([]);
  protected readonly existing = signal<WebinarDetailDto | null>(null);
  protected readonly loading = signal(true);
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly isSummaryOpen = signal(false);
  protected readonly showSaveValidation = signal(false);
  protected readonly showValidation = signal(false);
  protected readonly titleTouched = signal(false);
  protected readonly joinUrlTouched = signal(false);
  protected readonly registrationUrlTouched = signal(false);

  /* ---------- saisie ---------- */

  protected readonly title = signal('');
  protected readonly description = signal('');
  protected readonly categories = signal<ReadonlySet<string>>(new Set());
  protected readonly isCreatingCategory = signal(false);
  protected readonly newCategoryLabel = signal('');
  protected readonly creatingCategory = signal(false);
  protected readonly categoryError = signal<string | null>(null);
  protected readonly speakerIds = signal<readonly number[]>([]);
  protected readonly date = signal('');
  protected readonly time = signal('');
  /** Motif d'un report, demandé quand la date d'une fiche existante change. */
  protected readonly changeReason = signal('');
  protected readonly isDateChanged = computed(
    () => this.isEditing() && `${this.date()}T${this.time()}` !== this.loadedDate(),
  );
  protected readonly duration = signal<number | null>(null);
  protected readonly timezone = signal<string>('UTC');
  protected readonly linkMode = signal<LinkMode>('zoom_auto');
  protected readonly accountId = signal<number | null>(null);
  protected readonly joinUrl = signal('');
  protected readonly settings = signal<MeetingSettings>(REGLAGES_PAR_DEFAUT);
  protected readonly registrationMode = signal<RegistrationMode>('none');
  protected readonly registrationUrl = signal('');
  protected readonly replayUrl = signal('');
  /** À la création, seules des adresses se saisissent. */
  protected readonly links = signal<readonly (PublicationLinkCreate & { url: string })[]>([]);
  protected readonly linkDraft = signal({ type_code: 'promotion', platform_code: '', url: '' });
  /** Visuel choisi, ou retrait demandé : appliqués à l'enregistrement. */
  protected readonly visualFile = signal<File | null>(null);
  protected readonly visualRemoved = signal(false);

  /** Date et heure telles que chargées : on ne renvoie qu'une date réellement changée. */
  /** Date et heure telles que chargées : ce qui a changé depuis. */
  private readonly loadedDate = signal('');

  protected readonly isEditing = computed(() => this.existing() !== null);
  protected readonly isDraft = computed(
    () => !this.existing() || this.existing()!.status_code === 'draft',
  );
  protected readonly lockedByZoom = computed(
    () => !!this.existing()?.external_zoom_meeting_id,
  );

  protected readonly trail = computed<readonly string[]>(() => [
    'Événements',
    'Webinaires',
    this.isEditing() ? 'Modifier' : 'Nouveau webinaire',
  ]);

  private readonly now = signal(Date.now());

  private readonly earliestUtcParts = computed(() => {
    const earliestMs = Math.ceil((this.now() + MIN_WEBINAR_LEAD_MS) / 60_000) * 60_000;
    const iso = new Date(earliestMs).toISOString();
    return { date: iso.slice(0, 10), time: iso.slice(11, 16) };
  });

  protected readonly minDate = computed(() => this.earliestUtcParts().date);

  protected readonly minTime = computed(() =>
    this.date() === this.earliestUtcParts().date ? this.earliestUtcParts().time : null,
  );

  protected readonly startsAt = computed(() => {
    if (!this.date() || !this.time()) return null;
    const instant = new Date(`${this.date()}T${this.time()}:00Z`);
    return Number.isNaN(instant.getTime()) ? null : instant;
  });

  private readonly scheduleTimingError = computed<string | null>(() => {
    if (this.lockedByZoom()) return null;
    const dateVal = this.date().trim();
    const debut = this.startsAt();
    const nowMs = this.now();
    if (debut) {
      if (debut.getTime() <= nowMs) {
        return "La date et l'heure ne peuvent pas être dans le passé.";
      }
      if (debut.getTime() < nowMs + MIN_WEBINAR_LEAD_MS) {
        return "L'heure du webinaire doit être au moins 1 heure après l'heure actuelle.";
      }
      return null;
    }
    if (dateVal && dateVal < this.minDate()) {
      return 'La date ne peut pas être dans le passé.';
    }
    return null;
  });

  protected readonly localLabel = computed(() => {
    const debut = this.startsAt();
    if (!debut) return null;
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return `${longSchedule({ starts_at: debut.toISOString(), is_time_known: true })} (${zone})`;
  });

  protected readonly passcodeError = computed(() => {
    const saisi = this.settings().passcode;
    return !!saisi && !MOT_DE_PASSE.test(saisi);
  });

  /** Le code secret n'existe que pour une réunion Zoom : ailleurs il est masqué. */
  protected readonly blockingPasscode = computed(
    () => this.linkMode() === 'zoom_auto' && this.passcodeError(),
  );

  protected readonly saveBlockers = computed<readonly string[]>(() => {
    const manque: string[] = [];
    if (!this.title().trim()) manque.push('un titre');
    if (this.scheduleTimingError()) {
      manque.push('une date et une heure à au moins 1 heure de maintenant');
    }
    if (this.blockingPasscode()) manque.push('un code secret valide');
    return manque;
  });

  protected readonly canSave = computed(
    () => this.saveBlockers().length === 0 && !this.busy(),
  );

  /** Une fiche déjà validée sans Zoom ne peut plus y passer : rien n'y créerait la réunion. */
  protected readonly zoomUnavailable = computed(
    () => !this.isDraft() && this.existing()?.link_mode === 'manual',
  );

  /** Ce qui manque pour valider, listé sous les boutons. */
  protected readonly missing = computed<readonly string[]>(() => {
    const manque: string[] = [];
    if (!this.title().trim()) manque.push('un titre');
    if (!this.categories().size) manque.push('au moins une catégorie');
    const debut = this.startsAt();
    const nowMs = this.now();
    if (!debut) manque.push('une date et une heure');
    else if (debut.getTime() <= nowMs) manque.push('une date dans le futur');
    else if (debut.getTime() < nowMs + MIN_WEBINAR_LEAD_MS) {
      manque.push('une date à au moins 1 heure de maintenant');
    }
    if (this.linkMode() === 'manual') {
      if (!/^https:\/\/\S+$/.test(this.joinUrl().trim())) {
        manque.push('un lien de visioconférence en https');
      }
    } else if (this.accountId() === null) {
      manque.push('un compte Zoom');
    }
    if (this.blockingPasscode()) manque.push('un code secret valide');
    if (this.registrationMode() === 'external' && !this.registrationUrl().trim()) {
      manque.push('l’adresse de la page d’inscription');
    }
    return manque;
  });

  protected readonly needsZoomRight = computed(
    () => this.linkMode() === 'zoom_auto' && !this.canCreateMeetings(),
  );

  /** Toutes les raisons qui bloquent « Valider » (champs manquants + droit Zoom). */
  protected readonly validateBlockers = computed<readonly string[]>(() => [
    ...this.missing(),
    ...(this.needsZoomRight() ? ['le droit « Créer des réunions Zoom »'] : []),
  ]);

  protected readonly canValidate = computed(
    () => this.validateBlockers().length === 0 && !this.busy(),
  );

  /* ---------- erreurs inline par champ ---------- */

  protected readonly titleError = computed<string | null>(() =>
    !this.title().trim() && (this.titleTouched() || this.showSaveValidation() || this.showValidation())
      ? 'Saisissez un titre pour le webinaire.'
      : null,
  );

  protected readonly categoriesError = computed<string | null>(() =>
    this.isDraft() && !this.categories().size && this.showValidation()
      ? 'Sélectionnez au moins une catégorie pour valider.'
      : null,
  );

  protected readonly scheduleError = computed<string | null>(() => {
    const timingErr = this.scheduleTimingError();
    if (timingErr) return timingErr;
    if ((this.date() !== '' && this.time() === '') || (this.date() === '' && this.time() !== '')) {
      if (this.showSaveValidation() || this.showValidation()) {
        return "Indiquez à la fois la date et l'heure.";
      }
      return null;
    }
    if (!this.startsAt() && this.isDraft() && this.showValidation()) {
      return "Indiquez une date et une heure pour valider.";
    }
    return null;
  });

  protected readonly joinUrlError = computed<string | null>(() => {
    if (this.linkMode() !== 'manual') return null;
    const url = this.joinUrl().trim();
    if (url && !/^https:\/\/\S+$/.test(url)) {
      return 'Le lien de visioconférence doit commencer par https://.';
    }
    if (!url && this.isDraft() && (this.showValidation() || this.joinUrlTouched())) {
      return 'Indiquez un lien de visioconférence en https:// pour valider.';
    }
    return null;
  });

  protected readonly accountError = computed<string | null>(() =>
    this.linkMode() === 'zoom_auto' &&
    this.accountId() === null &&
    this.isDraft() &&
    this.showValidation()
      ? 'Choisissez ou raccordez un compte Zoom pour valider.'
      : null,
  );

  protected readonly registrationUrlError = computed<string | null>(() =>
    this.registrationMode() === 'external' &&
    !this.registrationUrl().trim() &&
    this.isDraft() &&
    (this.showValidation() || this.registrationUrlTouched())
      ? 'Indiquez l’adresse de la page d’inscription.'
      : null,
  );

  protected readonly accountLabel = computed(
    () => this.accounts().find((c) => c.id_zoom_accounts === this.accountId())?.label ?? '—',
  );

  protected readonly visualLabel = computed(() => {
    const choisi = this.visualFile();
    if (choisi) return choisi.name;
    return this.existing()?.flyer_url && !this.visualRemoved() ? 'Visuel actuel' : 'Aucun';
  });

  protected readonly registrationLabel = computed(
    () =>
      ({
        none: 'Aucune',
        zoom_page: 'Page d’inscription Zoom',
        iagora_form: 'Formulaire IAGORA (e-mail, prénom, nom)',
        external: 'Page existante',
      })[this.registrationMode()],
  );

  constructor() {
    const clock = setInterval(() => this.now.set(Date.now()), 30_000);
    inject(DestroyRef).onDestroy(() => clearInterval(clock));
  }

  async ngOnInit(): Promise<void> {
    try {
      const [reference, accounts, pages] = await Promise.all([
        this.api.reference(),
        this.zoomApi.list(),
        this.api.registrationPages(),
      ]);
      this.reference.set(reference);
      this.accounts.set(accounts);
      this.freePages.set(pages.filter((page) => page.kind === 'external' && page.url));
      const brut = this.id();
      if (brut === undefined) {
        this.accountId.set(accounts[0]?.id_zoom_accounts ?? null);
        const prefill = this.dateParam()?.trim();
        if (prefill && /^\d{4}-\d{2}-\d{2}$/.test(prefill) && !Number.isNaN(new Date(`${prefill}T00:00:00Z`).getTime())) {
          this.date.set(prefill);
        }
      } else {
        this.remplir(await this.api.get(Number(brut)));
      }
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    } finally {
      this.loading.set(false);
    }
  }

  private remplir(fiche: WebinarDetailDto): void {
    this.existing.set(fiche);
    this.title.set(fiche.title);
    this.description.set(fiche.description ?? '');
    this.categories.set(new Set(fiche.categories.map((c) => c.code)));
    this.speakerIds.set(fiche.speakers.map((speaker) => speaker.id_meeting_speakers));
    const debut = fiche.starts_at ? new Date(fiche.starts_at).toISOString() : '';
    this.date.set(debut.slice(0, 10));
    this.time.set(debut && fiche.is_time_known ? debut.slice(11, 16) : '');
    this.loadedDate.set(`${this.date()}T${this.time()}`);
    this.duration.set(fiche.duration_minutes);
    this.timezone.set(fiche.timezone ?? 'UTC');
    this.linkMode.set(fiche.link_mode);
    this.accountId.set(fiche.id_zoom_accounts);
    this.joinUrl.set(fiche.join_url ?? '');
    this.settings.set(fiche.meeting_settings ?? REGLAGES_PAR_DEFAUT);
    this.registrationMode.set(fiche.registration_mode);
    this.registrationUrl.set(fiche.registration_url ?? '');
    this.replayUrl.set(fiche.replay_url ?? '');
  }

  /* ---------- saisie ---------- */

  protected toggleCategory(code: string): void {
    this.categories.update((choisies) => {
      const suite = new Set(choisies);
      if (!suite.delete(code)) suite.add(code);
      return suite;
    });
  }

  protected openNewCategory(): void {
    this.newCategoryLabel.set('');
    this.categoryError.set(null);
    this.isCreatingCategory.set(true);
  }

  protected cancelNewCategory(): void {
    this.isCreatingCategory.set(false);
    this.newCategoryLabel.set('');
    this.categoryError.set(null);
  }

  protected async createCategory(): Promise<void> {
    const label = this.newCategoryLabel().trim();
    if (!label || this.creatingCategory()) return;
    this.creatingCategory.set(true);
    this.categoryError.set(null);
    try {
      const created = await this.api.createCategory(label);
      this.reference.update((ref) =>
        ref ? { ...ref, categories: [...ref.categories, created] } : ref,
      );
      this.categories.update((current) => new Set(current).add(created.code));
      this.isCreatingCategory.set(false);
      this.newCategoryLabel.set('');
    } catch (err) {
      this.categoryError.set(toApiError(err).message);
    } finally {
      this.creatingCategory.set(false);
    }
  }

  protected setDate(valeur: string): void {
    this.now.set(Date.now());
    this.date.set(valeur);
  }

  protected setTime(valeur: string): void {
    this.now.set(Date.now());
    this.time.set(valeur);
  }

  protected setDuration(valeur: string): void {
    const minutes = Number.parseInt(valeur, 10);
    this.duration.set(Number.isFinite(minutes) && minutes > 0 ? Math.min(minutes, 1440) : null);
  }

  protected toggleDuration(preset: number): void {
    this.duration.set(this.duration() === preset ? null : preset);
  }

  protected setLinkMode(mode: LinkMode): void {
    this.linkMode.set(mode);
    if (mode === 'manual' && this.registrationMode() === 'zoom_page') {
      this.registrationMode.set('none');
    }
  }

  protected setSetting(nom: BooleanSetting, valeur: boolean): void {
    this.settings.update((reglages) => ({ ...reglages, [nom]: valeur }));
  }

  protected setPasscode(valeur: string): void {
    this.settings.update((reglages) => ({ ...reglages, passcode: valeur || null }));
  }

  protected setRecording(valeur: string): void {
    this.settings.update((reglages) => ({
      ...reglages,
      auto_recording: valeur as MeetingSettings['auto_recording'],
    }));
  }

  protected typeLink(champ: 'type_code' | 'platform_code' | 'url', valeur: string): void {
    this.linkDraft.update((lien) => ({ ...lien, [champ]: valeur }));
  }

  protected addLink(): void {
    const saisie = this.linkDraft();
    const url = saisie.url.trim();
    if (!/^https?:\/\/\S+$/.test(url) || this.links().some((lien) => lien.url === url)) return;
    this.links.update((liste) => [
      ...liste,
      { type_code: saisie.type_code, url, platform_code: saisie.platform_code || null, label: null },
    ]);
    this.linkDraft.set({ ...saisie, url: '' });
  }

  protected removeLink(url: string): void {
    this.links.update((liste) => liste.filter((lien) => lien.url !== url));
  }

  protected labelOf(liste: 'publication_types' | 'platforms', code: string | null): string {
    return this.reference()?.[liste].find((item) => item.code === code)?.label ?? code ?? '';
  }

  /* ---------- enregistrement ---------- */

  private saisie(): WebinarInput {
    const manuel = this.linkMode() === 'manual';
    const commun: WebinarInput = {
      category_codes: [...this.categories()],
      speaker_ids: this.speakerIds(),
      registration_mode: this.registrationMode(),
      ...(this.registrationMode() === 'external'
        ? { registration_url: this.registrationUrl().trim() || null }
        : {}),
      ...(this.isEditing() ? { replay_url: this.replayUrl().trim() || null } : {}),
    };
    if (this.lockedByZoom()) return commun;

    const dateChangee = `${this.date()}T${this.time()}` !== this.loadedDate();
    const debut = this.startsAt();
    return {
      ...commun,
      title: this.title().trim(),
      description: this.description().trim() || null,
      duration_minutes: this.duration(),
      timezone: this.timezone(),
      link_mode: this.linkMode(),
      id_zoom_accounts: manuel ? null : this.accountId(),
      join_url: manuel ? this.joinUrl().trim() || null : null,
      ...(manuel ? {} : { meeting_settings: this.settings() }),
      // Une date incomplète n'écrase pas celle qui est enregistrée.
      ...(!this.isEditing() || (dateChangee && (debut || (!this.date() && !this.time())))
        ? { starts_at: debut?.toISOString() ?? null }
        : {}),
      ...(this.isDateChanged() ? { change_comment: this.changeReason().trim() || null } : {}),
    };
  }

  /** Crée ou met à jour, et garde la fiche : un second clic ne la double pas. */
  private async enregistrer(message: ChangeNoticeInput | null = null): Promise<WebinarDetailDto> {
    const courante = this.existing();
    const fiche = courante
      ? await this.api.update(courante.id_webinars, {
          ...this.saisie(),
          ...(message ? { notice: message } : {}),
        })
      : await this.api.create({
          ...this.saisie(),
          publication_links: this.links(),
        });
    this.remplir(fiche);
    this.links.set([]);
    await this.appliquerVisuel(fiche.id_webinars);
    return fiche;
  }

  /** Le visuel part après la fiche : un webinaire neuf n'a pas encore d'identifiant avant. */
  private async appliquerVisuel(id: number): Promise<void> {
    const fichier = this.visualFile();
    if (!fichier && !this.visualRemoved()) return;
    try {
      if (fichier) {
        this.existing.set(await this.api.uploadFlyer(id, fichier));
      } else {
        await this.api.removeFlyer(id);
        this.existing.update((fiche) => fiche && { ...fiche, flyer_url: null });
      }
    } catch (erreur) {
      const motif = toApiError(erreur);
      throw new ApiError(
        'flyer_not_saved',
        `Le visuel n’a pas été enregistré. ${motif.message}`,
        motif.status,
      );
    }
    this.visualFile.set(null);
    this.visualRemoved.set(false);
  }

  protected openSummary(): void {
    if (this.loading() || this.busy()) return;
    this.now.set(Date.now());
    if (!this.canValidate()) {
      this.showValidation.set(true);
      this.scrollToFirstBlocker('validate');
      return;
    }
    this.showValidation.set(false);
    this.isSummaryOpen.set(true);
  }

  private scrollToFirstBlocker(mode: 'save' | 'validate'): void {
    let targetId: string | null = null;
    if (!this.title().trim()) {
      targetId = 'sec-info';
    } else if (mode === 'save') {
      if (this.scheduleTimingError()) targetId = 'sec-schedule';
      else if (this.blockingPasscode()) targetId = 'sec-visio';
    } else {
      const debut = this.startsAt();
      if (!this.categories().size) {
        targetId = 'sec-categories';
      } else if (!debut || this.scheduleTimingError() !== null) {
        targetId = 'sec-schedule';
      } else if (
        (this.linkMode() === 'manual' && !/^https:\/\/\S+$/.test(this.joinUrl().trim())) ||
        (this.linkMode() === 'zoom_auto' && (this.accountId() === null || this.needsZoomRight())) ||
        this.blockingPasscode()
      ) {
        targetId = 'sec-visio';
      } else if (this.registrationMode() === 'external' && !this.registrationUrl().trim()) {
        targetId = 'sec-registration';
      }
    }
    if (targetId) {
      document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  protected async save(): Promise<void> {
    if (this.loading() || this.busy()) return;
    this.now.set(Date.now());
    if (!this.canSave()) {
      this.showSaveValidation.set(true);
      this.scrollToFirstBlocker('save');
      return;
    }
    if (this.date() !== '' && this.time() === '' && `${this.date()}T` !== this.loadedDate()) {
      this.showSaveValidation.set(true);
      this.error.set('Saisissez aussi l’heure, ou effacez la date.');
      document.getElementById('sec-schedule')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    this.busy.set(true);
    this.error.set(null);
    try {
      // WEB-13 : un report ne s'enregistre qu'avec son message aux inscrits.
      const courante = this.existing();
      const debut = this.saisie().starts_at;
      if (courante && courante.status_code !== 'draft' && debut !== undefined) {
        const preparation = await this.api.changeNotice(courante.id_webinars, 'reschedule', debut);
        if (preparation.required) {
          this.noticeError.set(null);
          this.rescheduleNotice.set(preparation);
          return;
        }
      }
      const fiche = await this.enregistrer();
      await this.router.navigate(['/webinaires'], { queryParams: { fiche: fiche.id_webinars } });
    } catch (erreur) {
      const motif = toApiError(erreur);
      this.error.set(
        motif.code === 'flyer_not_saved'
          ? `La fiche est enregistrée. ${motif.message}`
          : motif.message,
      );
    } finally {
      this.busy.set(false);
    }
  }

  protected async saveWithNotice(variables: Record<string, string>): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.noticeError.set(null);
    try {
      const fiche = await this.enregistrer({ variables });
      this.rescheduleNotice.set(null);
      await this.router.navigate(['/webinaires'], { queryParams: { fiche: fiche.id_webinars } });
    } catch (erreur) {
      const motif = toApiError(erreur);
      if (motif.code === 'notice_not_delivered') {
        // La date est enregistrée : la fiche se relit, et l'échec du message reste affiché.
        this.rescheduleNotice.set(null);
        this.error.set(motif.message);
        const courante = this.existing();
        if (courante) {
          try {
            this.remplir(await this.api.get(courante.id_webinars));
          } catch {
            // La saisie reste telle quelle ; le message ci-dessus aussi.
          }
        }
      } else if (motif.code === 'flyer_not_saved') {
        // Le report et son message sont faits ; seul le visuel manque.
        this.rescheduleNotice.set(null);
        this.error.set(`La fiche est enregistrée et les inscrits prévenus. ${motif.message}`);
      } else {
        this.noticeError.set(motif.message);
      }
    } finally {
      this.busy.set(false);
    }
  }

  protected async validate(): Promise<void> {
    this.now.set(Date.now());
    if (this.missing().length || this.needsZoomRight() || this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    try {
      const fiche = await this.enregistrer();
      await this.api.schedule(fiche.id_webinars);
      await this.router.navigate(['/webinaires'], { queryParams: { fiche: fiche.id_webinars } });
    } catch (erreur) {
      const motif = toApiError(erreur).message;
      this.error.set(
        this.existing() ? `Brouillon enregistré, mais non validé. ${motif}` : motif,
      );
    } finally {
      this.busy.set(false);
      this.isSummaryOpen.set(false);
    }
  }
}
