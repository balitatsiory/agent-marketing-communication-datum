import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { MediaApi } from '../../../core/api/media.api';
import {
  CycleAction,
  CycleDetailDto,
  CycleEventDto,
  CycleTargetDto,
  PublicationsCycleApi,
} from '../../../core/api/publications-cycle.api';
import {
  cycleStatusClass,
  formatCycleDateTime,
  fromLocalInput,
  toLocalInput,
} from '../../../core/models/publication-cycle';
import { SOCIAL_NETWORKS } from '../../../core/data/social-networks.data';
import { PUBLICATION_FORMAT_LABELS, PublicationFormat } from '../../../core/models/publication';
import { NotificationBadgeStore } from '../../../core/services/notification-badge-store';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

/** Geste qui demande un texte avant de partir. */
type Pending = 'request_changes' | 'reject' | 'cancel' | 'comment' | null;

/**
 * Détail d'une publication du nouveau cycle (lot P3a).
 *
 * Aucune règle n'est refaite ici : le serveur renvoie `allowed_actions` et refuse le reste.
 * L'écran n'affiche que les gestes permis et dit le message du serveur quand il en refuse un.
 */
@Component({
  selector: 'app-publication-cycle-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, Topbar, Icon, NetworkLogo],
  templateUrl: './publication-cycle-detail.html',
  styleUrl: './publication-cycle-detail.scss',
  host: {
    '(document:keydown)': 'onLightboxKeydown($event)',
  },
})
export class PublicationCycleDetail implements OnInit {
  private readonly api = inject(PublicationsCycleApi);
  private readonly media = inject(MediaApi);
  private readonly badgeStore = inject(NotificationBadgeStore);

  /** Identifiant de la route (`withComponentInputBinding`). */
  readonly id = input.required<string>();

  protected readonly statusClass = cycleStatusClass;
  protected readonly formatDate = formatCycleDateTime;

  protected readonly publication = signal<CycleDetailDto | null>(null);
  protected readonly isLoading = signal(true);
  protected readonly isBusy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);

  /** Geste en attente de son texte (motif, commentaire). */
  protected readonly pending = signal<Pending>(null);
  protected readonly text = signal('');

  /** Compte visé en cours de modification. */
  protected readonly editingTarget = signal<number | null>(null);
  protected readonly editDescription = signal('');
  protected readonly editScheduleMode = signal<'now' | 'later'>('later');
  protected readonly editDate = signal('');

  /** Visionneuse agrandie / carrousel : index courant dans `viewableMedia()`, ou `null` si fermée. */
  protected readonly lightboxIndex = signal<number | null>(null);

  protected readonly viewableMedia = computed(() =>
    (this.publication()?.media ?? []).filter(
      (m) => !!m.url && (m.kind.startsWith('image') || m.kind.startsWith('video')),
    ),
  );

  protected readonly activeLightboxMedia = computed(() => {
    const idx = this.lightboxIndex();
    const list = this.viewableMedia();
    if (idx === null || list.length === 0) return null;
    return list[Math.min(Math.max(idx, 0), list.length - 1)] ?? null;
  });

  protected readonly trail = computed(() => [
    'Publier',
    'Cycle de validation',
    this.publication()?.title ?? 'Publication',
  ]);

  protected readonly actions = computed<readonly CycleAction[]>(
    () => this.publication()?.allowed_actions ?? [],
  );

  ngOnInit(): void {
    void this.load();
  }

  protected can(action: CycleAction): boolean {
    return this.actions().includes(action);
  }

  /** Une cible se modifie quand la légende ou la date l'est, selon l'étape. */
  protected canEditTargets(): boolean {
    return this.can('edit') || this.can('edit_targets') || this.can('reschedule');
  }

  /** Avant approbation, une cible peut être réglée sur « Publier dès l'approbation ». */
  protected canPublishOnApproval(): boolean {
    const status = this.publication()?.status_code;
    return status === 'draft' || status === 'needs_correction' || status === 'pending_review';
  }

  protected formatTargetDeparture(target: CycleTargetDto): string {
    if (target.scheduled_at) return this.formatDate(target.scheduled_at);
    return this.canPublishOnApproval() ? "Dès l'approbation" : '—';
  }

  protected formatLabel(code: string): string {
    return PUBLICATION_FORMAT_LABELS[code as PublicationFormat] ?? code;
  }

  protected networkOf(code: string): (typeof SOCIAL_NETWORKS)[number]['code'] | null {
    return SOCIAL_NETWORKS.find((network) => network.code === code)?.code ?? null;
  }

  /** Une cible qui n'est plus modifiable ni annulable ne montre pas ces boutons. */
  protected canCancelTarget(target: CycleTargetDto): boolean {
    return (
      this.can('cancel') &&
      (target.status_code === 'awaiting_scheduling' || target.status_code === 'scheduled')
    );
  }

  protected readonly failedTargets = computed<readonly CycleTargetDto[]>(() =>
    (this.publication()?.targets ?? []).filter((target) => target.status_code === 'failed'),
  );

  protected canRetryPublication(): boolean {
    return this.can('retry') && this.failedTargets().length > 0;
  }

  protected canRetryTarget(target: CycleTargetDto): boolean {
    return this.can('retry') && target.status_code === 'failed';
  }

  /** Résultat inconnu chez le réseau : il ne se relance qu'après vérification de la Page. */
  protected isUncertain(event: CycleEventDto): boolean {
    return event.error?.['uncertain'] === true;
  }

  protected errorLine(event: CycleEventDto): string | null {
    const message = event.error?.['message'];
    return typeof message === 'string' ? message : null;
  }

  private async load(): Promise<void> {
    this.isLoading.set(true);
    try {
      this.publication.set(await this.api.get(Number(this.id())));
      this.error.set(null);
    } catch (error) {
      this.error.set(toApiError(error).message);
    } finally {
      this.isLoading.set(false);
    }
  }

  /** Lance un geste, remplace la publication par la réponse, dit le résultat. */
  private async run(
    action: () => Promise<CycleDetailDto>,
    done: string,
    reloadOnError = false,
  ): Promise<void> {
    if (this.isBusy()) return;
    this.isBusy.set(true);
    this.error.set(null);
    this.notice.set(null);
    try {
      this.publication.set(await action());
      this.notice.set(done);
      this.pending.set(null);
      this.text.set('');
      this.editingTarget.set(null);
      void this.badgeStore.refresh();
    } catch (error) {
      const message = toApiError(error).message;
      this.error.set(message);
      // Une version périmée : on recharge pour que la prochaine action parte de l'état à jour,
      // puis on remet le message que le rechargement vient d'effacer.
      if (reloadOnError) {
        await this.load();
        this.error.set(message);
      }
    } finally {
      this.isBusy.set(false);
    }
  }

  /** Les médias se changent tant que le contenu de la publication se modifie. */
  protected canEditMedia(): boolean {
    return this.can('edit');
  }

  protected openLightbox(idMedia: number): void {
    const idx = this.viewableMedia().findIndex((m) => m.id_media === idMedia);
    if (idx >= 0) this.lightboxIndex.set(idx);
  }

  protected closeLightbox(): void {
    this.lightboxIndex.set(null);
  }

  protected selectLightbox(index: number): void {
    const total = this.viewableMedia().length;
    if (total === 0) return;
    this.lightboxIndex.set(((index % total) + total) % total);
  }

  protected stepLightbox(delta: number): void {
    const current = this.lightboxIndex();
    if (current === null) return;
    this.selectLightbox(current + delta);
  }

  protected onLightboxKeydown(event: KeyboardEvent): void {
    if (this.lightboxIndex() === null) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      this.closeLightbox();
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      this.stepLightbox(-1);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      this.stepLightbox(1);
    }
  }

  /** Retire un média : la liste complète est renvoyée, dans l'ordre. */
  protected removeMedia(idMedia: number): void {
    const pub = this.current();
    if (!pub) return;
    const rest = pub.media.filter((m) => m.id_media !== idMedia).map((m) => m.id_media);
    void this.run(() => this.api.update(pub.id_publications, { media_ids: rest }), 'Média retiré.');
  }

  /** Dépose des fichiers dans la Médiathèque, puis les ajoute à la suite des médias. */
  protected addMedia(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    input.value = '';
    const pub = this.current();
    if (!pub || files.length === 0) return;
    void this.run(async () => {
      const added: number[] = [];
      for (const file of files) added.push((await this.media.upload(file)).id_media);
      const ids = [...pub.media.map((m) => m.id_media), ...added];
      return this.api.update(pub.id_publications, { media_ids: ids });
    }, files.length > 1 ? 'Médias ajoutés.' : 'Média ajouté.');
  }

  private current(): CycleDetailDto | null {
    return this.publication();
  }

  protected submit(): void {
    const pub = this.current();
    if (!pub) return;
    void this.run(() => this.api.submit(pub.id_publications), 'Envoyée à la validation.');
  }

  protected approve(): void {
    const pub = this.current();
    if (!pub) return;
    void this.run(
      () => this.api.approve(pub.id_publications, pub.version),
      'Publication approuvée.',
      true,
    );
  }

  protected schedule(): void {
    const pub = this.current();
    if (!pub) return;
    void this.run(() => this.api.schedule(pub.id_publications), 'Publication programmée.');
  }

  protected retryFailed(): void {
    const pub = this.current();
    const failed = this.failedTargets();
    if (!pub || failed.length === 0) return;
    const count = failed.length;
    void this.run(
      async () => {
        let latest = pub;
        for (const target of failed) {
          latest = await this.api.retryTarget(pub.id_publications, target.id_publication_targets);
        }
        return latest;
      },
      count > 1
        ? `Publication relancée sur ${count} comptes en échec.`
        : `Publication relancée sur ${failed[0].account_name}.`,
      true,
    );
  }

  protected retry(target: CycleTargetDto): void {
    const pub = this.current();
    if (!pub) return;
    void this.run(
      () => this.api.retryTarget(pub.id_publications, target.id_publication_targets),
      `Envoi relancé sur ${target.account_name}.`,
    );
  }

  protected cancelTarget(target: CycleTargetDto): void {
    const pub = this.current();
    if (!pub) return;
    void this.run(
      () => this.api.cancelTarget(pub.id_publications, target.id_publication_targets),
      `${target.account_name} retiré de la publication.`,
    );
  }

  protected ask(kind: Exclude<Pending, null>): void {
    this.pending.set(kind);
    this.text.set('');
  }

  protected dismiss(): void {
    this.pending.set(null);
    this.text.set('');
  }

  /** Envoie le geste qui attendait son texte. */
  protected confirmPending(): void {
    const pub = this.current();
    const kind = this.pending();
    const value = this.text().trim();
    if (!pub || !kind) return;
    if (kind === 'request_changes') {
      if (!value) return;
      void this.run(
        () => this.api.requestChanges(pub.id_publications, value),
        'Correction demandée.',
      );
    } else if (kind === 'reject') {
      if (!value) return;
      void this.run(() => this.api.reject(pub.id_publications, value), 'Publication refusée.');
    } else if (kind === 'comment') {
      if (!value) return;
      void this.run(() => this.api.addComment(pub.id_publications, value), 'Commentaire ajouté.');
    } else {
      void this.run(
        () => this.api.cancel(pub.id_publications, value || null),
        'Publication annulée.',
      );
    }
  }

  protected startEdit(target: CycleTargetDto): void {
    this.editingTarget.set(target.id_publication_targets);
    this.editDescription.set(target.description ?? '');
    this.editDate.set(toLocalInput(target.scheduled_at));
    this.editScheduleMode.set(
      target.scheduled_at === null && this.canPublishOnApproval() ? 'now' : 'later',
    );
  }

  protected stopEdit(): void {
    this.editingTarget.set(null);
  }

  /** N'envoie que ce qui a changé : un champ inchangé ne fait pas de ligne de journal. */
  protected saveTarget(target: CycleTargetDto): void {
    const pub = this.current();
    if (!pub) return;
    const payload: { description?: string; scheduled_at?: string | null } = {};
    if (this.editDescription() !== (target.description ?? '')) {
      payload.description = this.editDescription();
    }
    if (this.canPublishOnApproval() && this.editScheduleMode() === 'now') {
      if (target.scheduled_at !== null) {
        payload.scheduled_at = null;
      }
    } else if (this.editDate() !== toLocalInput(target.scheduled_at)) {
      // La saisie n'a pas de secondes : comparée à la valeur de départ, pas à l'instant exact.
      const date = fromLocalInput(this.editDate());
      if (date !== null) payload.scheduled_at = date;
    }
    if (Object.keys(payload).length === 0) {
      this.editingTarget.set(null);
      return;
    }
    void this.run(
      () => this.api.updateTarget(pub.id_publications, target.id_publication_targets, payload),
      `${target.account_name} mis à jour.`,
    );
  }
}
