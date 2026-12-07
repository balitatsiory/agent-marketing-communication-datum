import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import {
  NotificationDto,
  NotificationsApi,
  NotificationSourceScope,
  NotificationStatsDto,
  NotificationTypeCode,
} from '../../../core/api/notifications.api';
import { SOCIAL_NETWORKS } from '../../../core/data/social-networks.data';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { NotificationBadgeStore } from '../../../core/services/notification-badge-store';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

interface DayGroup {
  readonly label: string;
  readonly items: readonly NotificationDto[];
}

const KNOWN_NETWORKS = new Set<string>(SOCIAL_NETWORKS.map((n) => n.code));

@Component({
  selector: 'app-notification-center',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, Topbar, Icon, NetworkLogo],
  templateUrl: './notification-center.html',
  styleUrl: './notification-center.scss',
})
export class NotificationCenter implements OnInit {
  private readonly api = inject(NotificationsApi);
  private readonly badgeStore = inject(NotificationBadgeStore);
  private readonly session = inject(Session);
  /** Créer une publication demande son droit : sans lui, le bouton n'est pas proposé. */
  protected readonly canCreate = computed(() => this.session.has('create_publications'));
  private readonly router = inject(Router);

  protected readonly networks = SOCIAL_NETWORKS;

  protected readonly items = signal<readonly NotificationDto[]>([]);
  protected readonly total = signal(0);
  protected readonly stats = signal<NotificationStatsDto | null>(null);
  protected readonly typeOptions = computed(() => this.stats()?.types ?? []);
  protected readonly isLoading = signal(false);
  protected readonly errorMessage = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);

  /* ---------- filtres ---------- */
  protected readonly searchTerm = signal('');
  protected readonly selectedSource = signal<NotificationSourceScope | 'all'>('all');
  protected readonly selectedTypes = signal<ReadonlySet<NotificationTypeCode>>(new Set());
  protected readonly selectedPlatforms = signal<ReadonlySet<string>>(new Set());
  protected readonly unreadOnly = signal(false);
  protected readonly actionOnly = signal(false);
  protected readonly seenOnly = signal(false);
  protected readonly archivedView = signal(false);

  protected readonly hasActiveFilters = computed(
    () =>
      this.searchTerm().trim().length > 0 ||
      this.selectedSource() !== 'all' ||
      this.selectedTypes().size > 0 ||
      this.selectedPlatforms().size > 0 ||
      this.unreadOnly() ||
      this.actionOnly() ||
      this.seenOnly() ||
      this.archivedView(),
  );

  protected readonly groupedByDay = computed<readonly DayGroup[]>(() => {
    const groups = new Map<string, NotificationDto[]>();
    for (const item of this.items()) {
      // Les critiques non lues restent en tête, quelle que soit leur date.
      const label =
        item.priority === 'critical' && !item.is_read
          ? 'Critiques non lues'
          : dayLabel(item.created_at);
      const list = groups.get(label) ?? [];
      list.push(item);
      groups.set(label, list);
    }
    return [...groups.entries()].map(([label, items]) => ({ label, items }));
  });

  /** Numéro de la dernière lecture demandée : une réponse plus ancienne est ignorée. */
  private listRequest = 0;

  ngOnInit(): void {
    void this.loadAll();
  }

  protected async loadAll(): Promise<void> {
    const request = ++this.listRequest;
    const badgeSeq = this.badgeStore.beginWrite();
    this.isLoading.set(true);
    this.errorMessage.set(null);
    try {
      const [statsData, page] = await Promise.all([
        this.api.stats(),
        this.api.list(this.buildQuery()),
      ]);
      if (request !== this.listRequest) return;
      this.stats.set(statsData);
      this.badgeStore.setFromStats(statsData, badgeSeq);
      this.items.set(page.items);
      this.total.set(page.total);
    } catch {
      if (request === this.listRequest) {
        this.errorMessage.set('Impossible de charger les notifications pour le moment.');
      }
    } finally {
      if (request === this.listRequest) this.isLoading.set(false);
    }
  }

  protected async reloadList(): Promise<void> {
    const request = ++this.listRequest;
    this.isLoading.set(true);
    this.errorMessage.set(null);
    try {
      const page = await this.api.list(this.buildQuery());
      if (request !== this.listRequest) return;
      this.items.set(page.items);
      this.total.set(page.total);
    } catch {
      if (request === this.listRequest) {
        this.errorMessage.set('Impossible de filtrer les notifications.');
      }
    } finally {
      if (request === this.listRequest) this.isLoading.set(false);
    }
  }

  private buildQuery() {
    const source = this.selectedSource();
    return {
      page: 1,
      size: 50,
      q: this.searchTerm().trim() || null,
      source: source === 'all' ? null : source,
      types: [...this.selectedTypes()],
      platforms: [...this.selectedPlatforms()],
      unread_only: this.unreadOnly(),
      requires_action: this.actionOnly(),
      seen_only: this.seenOnly(),
      archived: this.archivedView(),
    };
  }

  /* ---------- interactions filtres ---------- */

  protected setSource(source: NotificationSourceScope | 'all'): void {
    this.selectedSource.set(source);
    void this.reloadList();
  }

  protected toggleType(code: NotificationTypeCode): void {
    this.selectedTypes.update((current) => toggleSet(current, code));
    void this.reloadList();
  }

  protected togglePlatform(code: string): void {
    this.selectedPlatforms.update((current) => toggleSet(current, code));
    void this.reloadList();
  }

  protected toggleUnreadOnly(): void {
    this.unreadOnly.update((v) => !v);
    void this.reloadList();
  }

  protected toggleActionOnly(): void {
    this.actionOnly.update((v) => !v);
    void this.reloadList();
  }

  protected toggleSeenOnly(): void {
    this.seenOnly.update((v) => !v);
    void this.reloadList();
  }

  protected toggleArchivedView(): void {
    this.archivedView.update((v) => !v);
    void this.reloadList();
  }

  protected onSearchChange(value: string): void {
    this.searchTerm.set(value);
    void this.reloadList();
  }

  protected applyQuickChip(preset: 'all' | 'unread' | 'action' | 'internal' | 'platform'): void {
    this.selectedTypes.set(new Set());
    this.selectedPlatforms.set(new Set());
    this.unreadOnly.set(preset === 'unread');
    this.actionOnly.set(preset === 'action');
    this.seenOnly.set(false);
    this.archivedView.set(false);
    this.selectedSource.set(
      preset === 'internal' ? 'internal' : preset === 'platform' ? 'platform' : 'all',
    );
    void this.reloadList();
  }

  protected resetFilters(): void {
    this.searchTerm.set('');
    this.selectedSource.set('all');
    this.selectedTypes.set(new Set());
    this.selectedPlatforms.set(new Set());
    this.unreadOnly.set(false);
    this.actionOnly.set(false);
    this.seenOnly.set(false);
    this.archivedView.set(false);
    void this.reloadList();
  }

  protected typeCount(code: NotificationTypeCode): number {
    return this.stats()?.by_type[code] ?? 0;
  }

  protected platformCount(code: string): number {
    return this.stats()?.by_platform[code] ?? 0;
  }

  /* ---------- actions sur notifications ---------- */

  protected async openNotification(item: NotificationDto): Promise<void> {
    if (!item.is_read) {
      try {
        await this.api.markRead(item.id_notifications);
        await this.badgeStore.refresh();
      } catch {
        // On continue la navigation même si le marquage échoue.
      }
    }
    if (item.action_url) {
      await this.router.navigateByUrl(item.action_url);
    } else {
      await this.loadAll();
    }
  }

  protected async toggleRead(item: NotificationDto, event: Event): Promise<void> {
    event.stopPropagation();
    try {
      if (item.is_read) {
        await this.api.markUnread(item.id_notifications);
      } else {
        await this.api.markRead(item.id_notifications);
      }
      await this.loadAll();
    } catch {
      this.errorMessage.set('Impossible de mettre à jour le statut de lecture.');
    }
  }

  protected async toggleArchive(item: NotificationDto, event: Event): Promise<void> {
    event.stopPropagation();
    try {
      if (item.is_archived) {
        await this.api.unarchive(item.id_notifications);
        this.notice.set('Notification remise dans la liste.');
      } else {
        await this.api.archive(item.id_notifications);
        this.notice.set('Notification archivée : retrouvez-la sous « Archivées ».');
      }
      await this.loadAll();
    } catch {
      this.errorMessage.set("Impossible d'archiver cette notification.");
    }
  }

  protected async markAllAsRead(): Promise<void> {
    try {
      const res = await this.api.markAllRead();
      if (res.updated > 0) {
        this.notice.set(
          `${res.updated} notification${res.updated > 1 ? 's marquées' : ' marquée'} comme lue.`,
        );
      }
      await this.loadAll();
    } catch {
      this.errorMessage.set('Impossible de tout marquer comme lu.');
    }
  }

  /* ---------- présentation ---------- */

  protected isSocialNetwork(code: string | null): code is SocialNetworkCode {
    return code !== null && KNOWN_NETWORKS.has(code);
  }

  protected markTone(item: NotificationDto): 'err' | 'accent' | 'ok' | '' {
    if (
      item.priority === 'critical' ||
      item.notification_type === 'PUBLICATION_ECHOUEE' ||
      item.notification_type === 'PUBLICATION_REFUSEE'
    ) {
      return 'err';
    }
    if (item.priority === 'to_process') return 'accent';
    if (
      item.notification_type === 'PUBLICATION_APPROUVEE' ||
      item.notification_type === 'PUBLICATION_CONFIRMEE'
    ) {
      return 'ok';
    }
    return '';
  }

  protected formatTime(iso: string): string {
    return new Date(iso).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  }
}

function toggleSet<T>(current: ReadonlySet<T>, value: T): ReadonlySet<T> {
  const next = new Set(current);
  if (!next.delete(value)) next.add(value);
  return next;
}

function dayLabel(iso: string): string {
  const date = new Date(iso);
  const now = new Date();
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();

  if (sameDay(date, now)) return "Aujourd'hui";
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(date, yesterday)) return 'Hier';

  return date.toLocaleDateString('fr-FR', {
    day: 'numeric',
    month: 'long',
    year: date.getFullYear() === now.getFullYear() ? undefined : 'numeric',
  });
}
