import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { MediaApi } from '../../../core/api/media.api';
import {
  DeliveryStatus,
  PublicationAction,
  PublicationDetailDto,
  PublicationMediaItemDto,
  PublicationOptionsDto,
  PublicationUpdateInput,
  PublicationsApi,
  ValidatorOptionDto,
  WebinarOptionDto,
  WebinarRoleOptionDto,
} from '../../../core/api/publications.api';
import { SOCIAL_NETWORKS } from '../../../core/data/social-networks.data';
import { PUBLICATION_FORMAT_LABELS, PublicationStatus } from '../../../core/models/publication';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { NotificationBadgeStore } from '../../../core/services/notification-badge-store';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import { StatusBadge } from '../../../shared/status-badge/status-badge';

const KNOWN_NETWORKS = new Set<string>(SOCIAL_NETWORKS.map((n) => n.code));

/** Décalage d'Antananarivo par rapport à GMT, en heures. */
const LOCAL_UTC_OFFSET = 3;
const UPCOMING_ROLES: readonly string[] = ['promotion', 'other'];
const PAST_ROLES: readonly string[] = ['summary', 'replay', 'other'];

const DELIVERY_LABELS: Readonly<Record<DeliveryStatus, string>> = {
  pending: 'En attente d’envoi',
  sending: 'Envoi en cours',
  published: 'Publié',
  failed: 'Échec',
  unknown: 'À vérifier sur la Page',
  cancelled: 'Annulé',
};

/** Un média de la liste en cours d'édition : déjà en Médiathèque, ou fichier à y déposer. */
interface EditMedia {
  readonly key: string;
  readonly idMedia: number | null;
  readonly name: string;
  readonly sizeLabel: string;
  readonly file: File | null;
  /** Ancien fichier jamais déposé en Médiathèque : renvoyé tel quel pour ne pas bloquer l'enregistrement. */
  readonly legacy: PublicationMediaItemDto | null;
}

class DepositError extends Error {}

function localToday(): string {
  return new Date(Date.now() + LOCAL_UTC_OFFSET * 3_600_000).toISOString().slice(0, 10);
}

@Component({
  selector: 'app-publication-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, Topbar, Icon, NetworkLogo, StatusBadge],
  templateUrl: './publication-detail.html',
  styleUrl: './publication-detail.scss',
})
export class PublicationDetail implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(PublicationsApi);
  private readonly mediaApi = inject(MediaApi);
  private readonly badgeStore = inject(NotificationBadgeStore);
  protected readonly session = inject(Session);

  /** Joindre un fichier : `manage_media` ou `create_publications` (décision D12 du plan). */
  protected readonly canUploadMedia = computed(
    () => this.session.has('manage_media') || this.session.has('create_publications'),
  );

  protected readonly formatLabels = PUBLICATION_FORMAT_LABELS;
  protected readonly deliveryLabels = DELIVERY_LABELS;
  protected readonly minDate = localToday();

  protected readonly publication = signal<PublicationDetailDto | null>(null);
  protected readonly validators = signal<readonly ValidatorOptionDto[]>([]);
  protected readonly options = signal<PublicationOptionsDto | null>(null);
  protected readonly isLoading = signal(true);
  protected readonly isSubmitting = signal(false);
  protected readonly errorMessage = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly uploadProgress = signal<string | null>(null);

  /* ---------- formulaires validation / commentaire / édition ---------- */
  protected readonly correctionComment = signal('');
  protected readonly approvalComment = signal('');
  protected readonly discussionComment = signal('');

  protected readonly isEditing = signal(false);
  protected readonly editTitle = signal('');
  protected readonly editCaption = signal('');
  protected readonly editValidatorId = signal<string>('');
  protected readonly resubmitNote = signal('');
  protected readonly editNetworks = signal<ReadonlySet<string>>(new Set());
  protected readonly editCaptions = signal<Readonly<Record<string, string>>>({});
  protected readonly editTiming = signal<'now' | 'scheduled'>('now');
  protected readonly editDate = signal('');
  protected readonly editTime = signal('09:00');
  protected readonly editWebinarId = signal('');
  protected readonly editWebinarRole = signal('');
  protected readonly editMedia = signal<readonly EditMedia[]>([]);

  /* ---------- retrait ---------- */
  protected readonly isWithdrawing = signal(false);
  protected readonly withdrawReason = signal('');

  protected readonly trail = computed<readonly string[]>(() => {
    const pub = this.publication();
    return pub ? ['Publier', 'Publications', pub.title] : ['Publier', 'Publications', 'Détail'];
  });

  protected readonly latestCorrection = computed(() => {
    const events = this.publication()?.events ?? [];
    for (let i = events.length - 1; i >= 0; i--) {
      if (events[i].kind === 'changes_requested') return events[i];
    }
    return null;
  });

  protected readonly platformCaptionEntries = computed(() => {
    const pub = this.publication();
    const map = pub?.captions_by_platform;
    if (!pub || !map) return [];
    // Une variante identique à la légende commune n'apporte rien à l'écran.
    return Object.entries(map).filter(
      ([, text]) => text.trim().length > 0 && text.trim() !== pub.caption.trim(),
    );
  });

  protected readonly isAuthor = computed(() => {
    const me = this.session.user();
    const pub = this.publication();
    return me !== null && pub !== null && me.id_users === pub.id_users_author;
  });

  /* ---------- gestes permis : décidés par le serveur ---------- */

  private readonly allowedActions = computed<ReadonlySet<PublicationAction>>(
    () => new Set(this.publication()?.allowed_actions ?? []),
  );

  protected can(action: PublicationAction): boolean {
    return this.allowedActions().has(action);
  }

  /** Un réseau a peut-être reçu la publication : à vérifier avant toute relance. */
  protected readonly hasUnknownDelivery = computed(() =>
    (this.publication()?.deliveries ?? []).some((delivery) => delivery.status_code === 'unknown'),
  );

  protected readonly canValidate = computed(
    () => this.can('approve') || this.can('request_changes'),
  );
  protected readonly canEditContent = computed(() => this.can('edit'));
  /** Programmer sans toucher au contenu : réservé à qui publie, quand l'auteur n'est pas lui. */
  protected readonly canRescheduleOnly = computed(
    () => this.can('reschedule') && !this.can('edit'),
  );
  protected readonly canSubmit = computed(() => this.can('submit'));
  protected readonly hasAuthorStep = computed(() => this.can('edit') || this.can('submit'));
  protected readonly canPublishScheduled = computed(
    () => this.can('publish_now') || this.can('retry'),
  );

  /** Réseaux proposés à l'édition : ceux qui sont raccordés + ceux déjà choisis. */
  protected readonly editNetworkChoices = computed(() => {
    const connected = new Set((this.options()?.platforms ?? []).map((p) => p.code));
    const current = new Set(this.publication()?.platform_codes ?? []);
    return SOCIAL_NETWORKS.filter((n) => connected.has(n.code) || current.has(n.code)).map(
      (n) => ({ code: n.code, label: n.label, connected: connected.has(n.code) }),
    );
  });

  protected readonly webinarOptions = computed<readonly WebinarOptionDto[]>(
    () => this.options()?.webinars ?? [],
  );

  protected readonly editWebinar = computed(
    () => this.webinarOptions().find((w) => String(w.id_webinars) === this.editWebinarId()) ?? null,
  );

  protected readonly editRoles = computed<readonly WebinarRoleOptionDto[]>(() => {
    const webinar = this.editWebinar();
    if (!webinar) return [];
    const allowed = webinar.status_code === 'past' ? PAST_ROLES : UPCOMING_ROLES;
    return (this.options()?.webinar_roles ?? []).filter((role) => allowed.includes(role.code));
  });

  protected readonly isEditDateInFuture = computed(() => {
    const instant = this.editInstant();
    return instant !== null && instant.getTime() > Date.now();
  });

  /** Ce qui manque pour enregistrer, dit en clair. */
  protected readonly editProblems = computed<readonly string[]>(() => {
    const problems: string[] = [];
    if (this.canEditContent()) {
      if (this.editNetworks().size === 0) problems.push('choisissez au moins un réseau');
      if (this.editWebinarId() !== '' && this.editWebinarRole() === '') {
        problems.push("choisissez le type de publication pour l'événement lié");
      }
    }
    if (this.editTiming() === 'scheduled' && !this.isEditDateInFuture()) {
      problems.push('choisissez une date de publication dans le futur');
    }
    return problems;
  });

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      const id = Number(params.get('id'));
      if (!Number.isFinite(id) || id <= 0) {
        this.errorMessage.set('Identifiant de publication invalide.');
        this.isLoading.set(false);
        return;
      }
      void this.load(id);
    });
  }

  protected async load(id: number): Promise<void> {
    this.isLoading.set(true);
    this.errorMessage.set(null);
    try {
      const [detail, validatorList, options] = await Promise.all([
        this.api.get(id),
        this.api.validators().catch(() => [] as readonly ValidatorOptionDto[]),
        // Seuls les rédacteurs ont droit aux options : on ne les demande pas aux autres.
        this.session.has('create_publications') ? this.api.options().catch(() => null) : null,
      ]);
      this.publication.set(detail);
      this.validators.set(validatorList);
      this.options.set(options);
      this.syncEditFields(detail);
      void this.badgeStore.refresh();
    } catch (error) {
      this.errorMessage.set(this.messageOf(error, 'Impossible de charger cette publication.'));
    } finally {
      this.isLoading.set(false);
    }
  }

  private syncEditFields(detail: PublicationDetailDto): void {
    this.editTitle.set(detail.title);
    this.editCaption.set(detail.caption);
    this.editValidatorId.set(detail.id_users_validator ? String(detail.id_users_validator) : '');
    this.editNetworks.set(new Set(detail.platform_codes));
    this.editCaptions.set({ ...(detail.captions_by_platform ?? {}) });
    if (detail.scheduled_at) {
      const local = new Date(new Date(detail.scheduled_at).getTime() + LOCAL_UTC_OFFSET * 3_600_000);
      const iso = local.toISOString();
      this.editTiming.set('scheduled');
      this.editDate.set(iso.slice(0, 10));
      this.editTime.set(iso.slice(11, 16));
    } else {
      this.editTiming.set('now');
      this.editDate.set(localToday());
      this.editTime.set('09:00');
    }
    this.editWebinarId.set(detail.id_webinars === null ? '' : String(detail.id_webinars));
    this.editWebinarRole.set(detail.webinar_role_code ?? '');
    this.editMedia.set(
      (detail.media_items ?? []).map((item, index) => ({
        key: `lib-${item.id_media ?? 'ancien'}-${index}`,
        idMedia: item.id_media ?? null,
        name: item.name ?? (item.id_media ? `Média ${item.id_media}` : 'Ancien fichier'),
        sizeLabel: item.size_label ?? '',
        file: null,
        legacy: item.id_media === undefined ? item : null,
      })),
    );
  }

  private editInstant(): Date | null {
    const [year, month, day] = this.editDate().split('-').map(Number);
    const [hour, minute] = this.editTime().split(':').map(Number);
    if ([year, month, day, hour, minute].some(Number.isNaN)) return null;
    return new Date(Date.UTC(year, month - 1, day, hour - LOCAL_UTC_OFFSET, minute));
  }

  /* ---------- édition ---------- */

  protected startEdit(): void {
    const pub = this.publication();
    if (pub) this.syncEditFields(pub);
    this.errorMessage.set(null);
    this.isEditing.set(true);
  }

  protected cancelEdit(): void {
    const pub = this.publication();
    if (pub) this.syncEditFields(pub);
    this.isEditing.set(false);
  }

  protected toggleEditNetwork(code: string): void {
    this.editNetworks.update((current) => {
      const next = new Set(current);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  }

  protected setNetworkCaption(code: string, text: string): void {
    this.editCaptions.update((current) => ({ ...current, [code]: text }));
  }

  protected chooseEditWebinar(value: string): void {
    this.editWebinarId.set(value);
    const roles = this.editRoles();
    this.editWebinarRole.set(roles.length === 1 ? roles[0].code : '');
  }

  protected webinarOptionLabel(webinar: WebinarOptionDto): string {
    const when = webinar.starts_at
      ? new Date(webinar.starts_at).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' })
      : 'sans date';
    return `${webinar.title} — ${when}`;
  }

  protected addMediaFiles(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    input.value = '';
    // Pas de dépôt sans le droit, ni pendant un enregistrement : la liste ne doit pas bouger.
    if (!this.canUploadMedia() || this.isSubmitting()) return;
    this.editMedia.update((current) => [
      ...current,
      ...files.map((file, index) => ({
        key: `new-${Date.now()}-${index}`,
        idMedia: null,
        name: file.name,
        sizeLabel: `${(file.size / (1024 * 1024)).toFixed(1)} Mo`,
        file,
        legacy: null,
      })),
    ]);
  }

  protected removeMedia(key: string): void {
    this.editMedia.update((current) => current.filter((item) => item.key !== key));
  }

  private async depositMedia(): Promise<PublicationMediaItemDto[]> {
    const pending = this.editMedia().filter((item) => item.idMedia === null && item.file);
    let done = 0;
    for (const item of pending) {
      done += 1;
      this.uploadProgress.set(`Dépôt dans la Médiathèque : ${done} sur ${pending.length}…`);
      try {
        const stored = await this.mediaApi.upload(item.file as File);
        this.editMedia.update((current) =>
          current.map((entry) =>
            entry.key === item.key ? { ...entry, idMedia: stored.id_media } : entry,
          ),
        );
      } catch (error) {
        throw new DepositError(
          `« ${item.name} » n'a pas pu être déposé dans la Médiathèque : ${toApiError(error).message}`,
        );
      }
    }
    // Dans l'ordre de l'écran : un fichier de la Médiathèque par son identifiant, un ancien
    // fichier tel que le serveur l'avait.
    return this.editMedia().flatMap((item) => {
      if (item.legacy) return [item.legacy];
      return item.idMedia === null ? [] : [{ id_media: item.idMedia }];
    });
  }

  private buildUpdate(mediaItems: PublicationMediaItemDto[] | null): PublicationUpdateInput {
    const scheduledAt =
      this.editTiming() === 'scheduled' ? (this.editInstant()?.toISOString() ?? null) : null;
    if (!this.canEditContent() || mediaItems === null) {
      // Programmer sans toucher au contenu.
      return { scheduled_at: scheduledAt };
    }
    const selected = [...this.editNetworks()];
    const legend = this.editCaption();
    const variants: Record<string, string> = {};
    for (const code of selected) {
      const text = (this.editCaptions()[code] ?? '').trim();
      // Une variante identique à la légende commune n'a pas lieu d'être enregistrée.
      if (text && text !== legend.trim()) variants[code] = text;
    }
    const webinarId = this.editWebinarId() === '' ? null : Number(this.editWebinarId());
    return {
      title: this.editTitle().trim() || this.publication()?.title,
      caption: legend,
      captions_by_platform: variants,
      platform_codes: selected,
      media_items: mediaItems,
      scheduled_at: scheduledAt,
      id_users_validator: this.editValidatorId() ? Number(this.editValidatorId()) : null,
      id_webinars: webinarId,
      webinar_role_code: webinarId === null ? null : this.editWebinarRole() || null,
    };
  }

  /** Enregistre les changements ; `resubmit` renvoie ensuite la publication à la validation. */
  protected async saveEdit(resubmit: boolean): Promise<void> {
    const pub = this.publication();
    if (!pub || this.isSubmitting() || this.editProblems().length > 0) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    this.notice.set(null);
    try {
      const mediaItems = this.canEditContent() ? await this.depositMedia() : null;
      let updated = await this.api.update(pub.id_publications, this.buildUpdate(mediaItems));
      // Le contenu est enregistré (et la publication peut être repartie en validation) : l'écran
      // le montre tout de suite, même si le renvoi à la validation échoue ensuite.
      this.publication.set(updated);
      if (resubmit) {
        updated = await this.api.submit(pub.id_publications, {
          id_users_validator: this.editValidatorId() ? Number(this.editValidatorId()) : null,
          comment: this.resubmitNote().trim() || null,
        });
      }
      this.publication.set(updated);
      this.syncEditFields(updated);
      this.isEditing.set(false);
      this.resubmitNote.set('');
      this.notice.set(
        resubmit
          ? 'Publication mise à jour et renvoyée à la validation. Le validateur a été notifié.'
          : updated.status_code === 'review' && pub.status_code !== 'review'
            ? 'Modifications enregistrées. La publication est repassée en validation : il faut la réapprouver avant tout envoi.'
            : 'Modifications enregistrées.',
      );
      void this.badgeStore.refresh();
    } catch (error) {
      this.errorMessage.set(this.messageOf(error, "Impossible d'enregistrer les modifications."));
    } finally {
      this.uploadProgress.set(null);
      this.isSubmitting.set(false);
    }
  }

  /* ---------- actions du cycle de validation ---------- */

  protected async suggestCorrection(): Promise<void> {
    const pub = this.publication();
    const comment = this.correctionComment().trim();
    if (!pub || !comment || this.isSubmitting()) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    this.notice.set(null);
    try {
      const updated = await this.api.requestChanges(pub.id_publications, comment);
      this.publication.set(updated);
      this.syncEditFields(updated);
      this.correctionComment.set('');
      this.notice.set(
        `Correction suggérée envoyée à ${updated.author_name}. Une notification lui a été transmise.`,
      );
      void this.badgeStore.refresh();
    } catch (error) {
      this.errorMessage.set(
        this.messageOf(error, "Impossible d'envoyer la suggestion de correction."),
      );
    } finally {
      this.isSubmitting.set(false);
    }
  }

  protected async confirmAndPublish(publishNow: boolean): Promise<void> {
    const pub = this.publication();
    if (!pub || this.isSubmitting()) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    this.notice.set(null);
    try {
      const updated = await this.api.approve(pub.id_publications, {
        publish_now: publishNow,
        comment: this.approvalComment().trim() || null,
      });
      this.publication.set(updated);
      this.syncEditFields(updated);
      this.approvalComment.set('');
      this.notice.set(this.approvalNotice(updated, publishNow));
      void this.badgeStore.refresh();
    } catch (error) {
      this.errorMessage.set(this.messageOf(error, 'Impossible de confirmer cette publication.'));
    } finally {
      this.isSubmitting.set(false);
    }
  }

  /** PUB-4 : le message dit ce qui s'est réellement passé, jamais « publiée » sans envoi. */
  private approvalNotice(updated: PublicationDetailDto, publishNow: boolean): string {
    const notified = `${updated.author_name} a été notifié.`;
    if (updated.status_code === 'published') {
      return `Publication envoyée sur les réseaux. ${notified}`;
    }
    if (!updated.sending_enabled) {
      return `Publication approuvée, mais l'envoi vers les réseaux n'est pas activé : rien n'a été publié. ${notified}`;
    }
    return publishNow
      ? `Publication approuvée : l'envoi vers les réseaux démarre dans la minute. ${notified}`
      : `Publication approuvée et programmée : elle partira à l'heure prévue. ${notified}`;
  }

  protected async retry(): Promise<void> {
    const pub = this.publication();
    if (!pub || this.isSubmitting()) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    this.notice.set(null);
    try {
      const updated = await this.api.retry(pub.id_publications);
      this.publication.set(updated);
      this.syncEditFields(updated);
      this.notice.set(
        updated.sending_enabled
          ? "Les réseaux en échec sont remis en file : nouvel envoi dans la minute."
          : "Les réseaux en échec sont remis en file, mais l'envoi vers les réseaux n'est pas activé.",
      );
    } catch (error) {
      this.errorMessage.set(this.messageOf(error, "Impossible de relancer l'envoi."));
    } finally {
      this.isSubmitting.set(false);
    }
  }

  protected async withdraw(): Promise<void> {
    const pub = this.publication();
    if (!pub || this.isSubmitting()) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    this.notice.set(null);
    try {
      const updated = await this.api.withdraw(
        pub.id_publications,
        this.withdrawReason().trim() || null,
      );
      this.publication.set(updated);
      this.syncEditFields(updated);
      this.isWithdrawing.set(false);
      this.withdrawReason.set('');
      this.isEditing.set(false);
      this.notice.set('Publication retirée. Rien ne sera envoyé sur les réseaux.');
      void this.badgeStore.refresh();
    } catch (error) {
      this.errorMessage.set(this.messageOf(error, 'Impossible de retirer cette publication.'));
    } finally {
      this.isSubmitting.set(false);
    }
  }

  protected async postComment(): Promise<void> {
    const pub = this.publication();
    const comment = this.discussionComment().trim();
    if (!pub || !comment || this.isSubmitting()) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    try {
      const updated = await this.api.addComment(pub.id_publications, comment);
      this.publication.set(updated);
      this.discussionComment.set('');
      this.notice.set('Commentaire ajouté au fil de validation.');
    } catch (error) {
      this.errorMessage.set(this.messageOf(error, "Impossible d'ajouter le commentaire."));
    } finally {
      this.isSubmitting.set(false);
    }
  }

  /* ---------- helpers affichage ---------- */

  /** Le message du serveur s'il en a un, sinon la phrase de repli. */
  private messageOf(error: unknown, fallback: string): string {
    if (error instanceof DepositError) return error.message;
    const apiError = toApiError(error);
    return apiError.code === 'unknown_error' || apiError.code === 'http_error'
      ? fallback
      : apiError.message;
  }

  protected isSocialNetwork(code: string): code is SocialNetworkCode {
    return KNOWN_NETWORKS.has(code);
  }

  /** Résultat d'envoi d'un réseau, s'il existe. */
  protected deliveryOf(code: string) {
    return this.publication()?.deliveries.find((d) => d.platform_code === code) ?? null;
  }

  protected stepState(
    step: 'draft' | 'review' | 'decision' | 'published',
  ): 'done' | 'current' | 'todo' {
    const status: PublicationStatus | undefined = this.publication()?.status_code;
    if (!status) return 'todo';
    const order: Record<string, number> = {
      draft: 0,
      changes_requested: 1,
      review: 1,
      approved: 2,
      scheduled: 2,
      failed: 2,
      published: 3,
      partiallyPublished: 3,
    };
    const current = order[status] ?? 0;
    const idx = step === 'draft' ? 0 : step === 'review' ? 1 : step === 'decision' ? 2 : 3;
    if (idx < current) return 'done';
    if (idx === current) return 'current';
    return 'todo';
  }

  protected formatDateTime(iso: string | null): string {
    if (!iso) return 'Non définie';
    return new Date(iso).toLocaleDateString('fr-FR', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  protected formatShortDateTime(iso: string): string {
    return new Date(iso).toLocaleString('fr-FR', {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  protected formatGmt(iso: string | null): string | null {
    if (!iso) return null;
    const date = new Date(iso);
    return `${date.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'long',
      timeZone: 'UTC',
    })} à ${date.toISOString().slice(11, 16)} GMT`;
  }
}
