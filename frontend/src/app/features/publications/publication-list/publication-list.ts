import { DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  OnDestroy,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import {
  AccountImportItemDto,
  PublicationApiSort,
  PublicationPeriod,
  PublicationSource,
  PublicationStatsDto,
  PublicationSummaryDto,
  PublicationsApi,
} from '../../../core/api/publications.api';
import { SocialAccountsApi } from '../../../core/api/social-accounts.api';
import { SOCIAL_NETWORKS } from '../../../core/data/social-networks.data';
import {
  PUBLICATION_FORMAT_LABELS,
  PUBLICATION_STATUS_LABELS,
  PublicationFormat,
  PublicationStatus,
} from '../../../core/models/publication';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import { Pager } from '../../../shared/pager/pager';
import { StatusBadge } from '../../../shared/status-badge/status-badge';

/** Affichage des résultats : vignettes ou tableau. */
type ViewMode = 'grid' | 'list';
type SourceFilter = 'all' | PublicationSource;

interface ActiveChip {
  readonly key: string;
  readonly label: string;
  readonly remove: () => void;
}

const KNOWN_NETWORKS: ReadonlySet<string> = new Set([
  'facebook',
  'instagram',
  'linkedin',
  'youtube',
  'tiktok',
]);

const PERIOD_OPTIONS: readonly { readonly value: PublicationPeriod; readonly label: string }[] = [
  { value: 'all', label: 'Toutes les périodes' },
  { value: '7d', label: '7 derniers jours' },
  { value: '30d', label: '30 derniers jours' },
  { value: '90d', label: '90 derniers jours' },
  { value: '365d', label: '12 derniers mois' },
];

const SORT_LABELS: Readonly<Record<PublicationApiSort, string>> = {
  recent: 'les plus récentes',
  views: 'vues',
  reactions: 'réactions',
  comments: 'commentaires',
};

/** Page Publications : filtres serveur, pagination, statistiques, import et skeletons. */
@Component({
  selector: 'app-publication-list',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DecimalPipe, RouterLink, Topbar, Icon, NetworkLogo, StatusBadge, Pager],
  templateUrl: './publication-list.html',
  styleUrl: './publication-list.scss',
})
export class PublicationList implements OnInit, OnDestroy {
  private readonly api = inject(PublicationsApi);
  private readonly socialAccountsApi = inject(SocialAccountsApi);
  private readonly session = inject(Session);
  private readonly router = inject(Router);

  protected readonly networks = SOCIAL_NETWORKS;
  /** Créer et importer demandent leur droit : sans lui, le bouton n'est pas proposé. */
  protected readonly canCreate = computed(() => this.session.has('create_publications'));
  protected readonly canImport = computed(() => this.session.has('publish_publications'));
  protected readonly formatLabels = PUBLICATION_FORMAT_LABELS;
  protected readonly statusLabels = PUBLICATION_STATUS_LABELS;
  protected readonly sortLabels = SORT_LABELS;
  protected readonly periodOptions = PERIOD_OPTIONS;
  /** Suivi éditorial : le nombre de publications dans chaque étape, d'après les statistiques. */
  protected readonly workflowKpis = computed(() => {
    const byStatus = this.stats()?.by_status ?? {};
    return {
      pendingValidation: byStatus['review'] ?? 0,
      scheduled: byStatus['scheduled'] ?? 0,
      pendingCorrection: byStatus['changes_requested'] ?? 0,
    };
  });
  protected readonly sortOrder: readonly PublicationApiSort[] = [
    'recent',
    'views',
    'reactions',
    'comments',
  ];
  protected readonly formats = Object.keys(PUBLICATION_FORMAT_LABELS) as PublicationFormat[];
  protected readonly statuses = (
    Object.keys(PUBLICATION_STATUS_LABELS) as PublicationStatus[]
  ).filter((status) => status !== 'withdrawn');

  protected readonly skeletonCards = [1, 2, 3, 4, 5, 6, 7, 8] as const;
  protected readonly skeletonRows = [1, 2, 3, 4, 5, 6] as const;
  protected readonly pageSizes = [12, 24, 48] as const;

  /* ---------- données ---------- */

  protected readonly items = signal<readonly PublicationSummaryDto[]>([]);
  protected readonly stats = signal<PublicationStatsDto | null>(null);
  protected readonly page = signal(1);
  protected readonly size = signal(12);
  protected readonly total = signal(0);
  protected readonly pages = signal(0);

  /* ---------- chargements & messages ---------- */

  protected readonly loadingList = signal(true);
  protected readonly loadingStats = signal(true);
  protected readonly isImporting = signal(false);
  protected readonly archivingId = signal<number | null>(null);
  protected readonly error = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly importDetails = signal<readonly AccountImportItemDto[]>([]);

  /* ---------- affichage & filtres ---------- */

  protected readonly viewMode = signal<ViewMode>('grid');
  protected readonly selectedNetworks = signal<ReadonlySet<SocialNetworkCode>>(new Set());
  protected readonly selectedFormats = signal<ReadonlySet<PublicationFormat>>(new Set());
  protected readonly selectedStatuses = signal<ReadonlySet<PublicationStatus>>(new Set());
  protected readonly selectedSource = signal<SourceFilter>('all');
  protected readonly selectedPeriod = signal<PublicationPeriod>('all');
  protected readonly selectedAuthor = signal('');
  protected readonly showWithdrawn = signal(false);
  protected readonly searchTerm = signal('');
  protected readonly sort = signal<PublicationApiSort>('recent');

  protected readonly openedPublication = signal<PublicationSummaryDto | null>(null);
  protected readonly brokenMediaIds = signal<ReadonlySet<number>>(new Set());

  private searchTimer: ReturnType<typeof setTimeout> | null = null;
  private listRequestSeq = 0;

  /* ---------- dérivés ---------- */

  protected readonly canManageSocial = computed(() =>
    this.session.has('manage_social_accounts'),
  );

  protected readonly totalInteractions = computed(() => {
    const s = this.stats();
    if (!s) return 0;
    return s.total_reactions + s.total_comments + s.total_shares;
  });

  protected readonly lastImportLabel = computed(() => {
    const iso = this.stats()?.last_import_at;
    if (!iso) return 'Aucune importation';
    return this.formatDateTime(iso);
  });

  protected readonly hasActiveFilters = computed(
    () =>
      this.selectedNetworks().size > 0 ||
      this.selectedFormats().size > 0 ||
      this.selectedStatuses().size > 0 ||
      this.selectedSource() !== 'all' ||
      this.selectedPeriod() !== 'all' ||
      this.selectedAuthor().length > 0 ||
      this.showWithdrawn() ||
      this.searchTerm().trim().length > 0,
  );

  protected readonly activeChips = computed<readonly ActiveChip[]>(() => {
    const chips: ActiveChip[] = [];

    for (const code of this.selectedNetworks()) {
      const label = this.networks.find((n) => n.code === code)?.label ?? code;
      chips.push({
        key: `net-${code}`,
        label,
        remove: () => this.toggleNetwork(code),
      });
    }
    for (const fmt of this.selectedFormats()) {
      chips.push({
        key: `fmt-${fmt}`,
        label: this.formatLabels[fmt],
        remove: () => this.toggleFormat(fmt),
      });
    }
    for (const st of this.selectedStatuses()) {
      chips.push({
        key: `st-${st}`,
        label: this.statusLabels[st],
        remove: () => this.toggleStatus(st),
      });
    }
    if (this.showWithdrawn()) {
      chips.push({
        key: 'withdrawn',
        label: 'Avec retirées',
        remove: () => this.toggleShowWithdrawn(),
      });
    }
    if (this.selectedSource() !== 'all') {
      chips.push({
        key: `src-${this.selectedSource()}`,
        label:
          this.selectedSource() === 'platform'
            ? 'Importées des plateformes'
            : 'Créées dans IAGORA',
        remove: () => this.onSourceChange('all'),
      });
    }
    if (this.selectedPeriod() !== 'all') {
      const periodLabel =
        this.periodOptions.find((p) => p.value === this.selectedPeriod())?.label ??
        this.selectedPeriod();
      chips.push({
        key: `per-${this.selectedPeriod()}`,
        label: periodLabel,
        remove: () => this.onPeriodChange('all'),
      });
    }
    if (this.selectedAuthor()) {
      chips.push({
        key: `auth-${this.selectedAuthor()}`,
        label: this.selectedAuthor(),
        remove: () => this.onAuthorChange(''),
      });
    }
    return chips;
  });

  ngOnInit(): void {
    void Promise.all([this.loadStats(), this.loadList()]);
  }

  ngOnDestroy(): void {
    if (this.searchTimer !== null) {
      clearTimeout(this.searchTimer);
    }
  }

  /* ---------- chargement API ---------- */

  protected async loadStats(): Promise<void> {
    this.loadingStats.set(true);
    try {
      const data = await this.api.stats();
      this.stats.set(data);
    } catch (err) {
      this.error.set(toApiError(err).message);
    } finally {
      this.loadingStats.set(false);
    }
  }

  protected async loadList(): Promise<void> {
    const seq = ++this.listRequestSeq;
    this.loadingList.set(true);
    this.error.set(null);

    try {
      const result = await this.api.list({
        page: this.page(),
        size: this.size(),
        network: [...this.selectedNetworks()],
        format: [...this.selectedFormats()],
        status: [...this.selectedStatuses()],
        source: this.selectedSource() === 'all' ? null : (this.selectedSource() as PublicationSource),
        author: this.selectedAuthor() || null,
        period: this.selectedPeriod(),
        include_withdrawn: this.showWithdrawn(),
        q: this.searchTerm().trim() || null,
        sort: this.sort(),
      });
      if (seq !== this.listRequestSeq) return;
      this.items.set(result.items);
      this.total.set(result.total);
      this.pages.set(result.pages);
      this.page.set(result.page);
    } catch (err) {
      if (seq !== this.listRequestSeq) return;
      this.error.set(toApiError(err).message);
    } finally {
      if (seq === this.listRequestSeq) {
        this.loadingList.set(false);
      }
    }
  }

  /* ---------- importation depuis les plateformes ---------- */

  protected async importFromPlatforms(): Promise<void> {
    if (this.isImporting()) return;
    this.isImporting.set(true);
    this.error.set(null);
    this.notice.set(null);
    this.importDetails.set([]);

    try {
      const res = await this.api.importFromPlatforms();
      this.importDetails.set(res.results);
      if (res.ok) {
        this.notice.set(res.message);
      } else {
        this.error.set(res.message);
      }
      this.page.set(1);
      await Promise.all([this.loadStats(), this.loadList()]);
    } catch (err) {
      this.error.set(toApiError(err).message);
    } finally {
      this.isImporting.set(false);
    }
  }

  protected dismissFeedback(): void {
    this.notice.set(null);
    this.error.set(null);
    this.importDetails.set([]);
  }

  /* ---------- filtres & tri ---------- */

  protected toggleNetwork(code: SocialNetworkCode): void {
    this.selectedNetworks.update((cur) => toggleSet(cur, code));
    this.reloadFromFirstPage();
  }

  protected toggleFormat(format: PublicationFormat): void {
    this.selectedFormats.update((cur) => toggleSet(cur, format));
    this.reloadFromFirstPage();
  }

  protected toggleStatus(status: PublicationStatus): void {
    this.selectedStatuses.update((cur) => toggleSet(cur, status));
    this.reloadFromFirstPage();
  }

  protected toggleShowWithdrawn(): void {
    this.showWithdrawn.update((v) => !v);
    this.reloadFromFirstPage();
  }

  protected onSourceChange(source: SourceFilter): void {
    if (this.selectedSource() === source) return;
    this.selectedSource.set(source);
    this.reloadFromFirstPage();
  }

  protected onPeriodChange(period: string): void {
    this.selectedPeriod.set(period as PublicationPeriod);
    this.reloadFromFirstPage();
  }

  protected onAuthorChange(author: string): void {
    this.selectedAuthor.set(author);
    this.reloadFromFirstPage();
  }

  protected onSearch(value: string): void {
    this.searchTerm.set(value);
    if (this.searchTimer !== null) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => {
      this.reloadFromFirstPage();
    }, 250);
  }

  protected cycleSort(): void {
    const idx = this.sortOrder.indexOf(this.sort());
    this.sort.set(this.sortOrder[(idx + 1) % this.sortOrder.length]);
    this.reloadFromFirstPage();
  }

  protected resetFilters(): void {
    this.selectedNetworks.set(new Set());
    this.selectedFormats.set(new Set());
    this.selectedStatuses.set(new Set());
    this.selectedSource.set('all');
    this.selectedPeriod.set('all');
    this.selectedAuthor.set('');
    this.showWithdrawn.set(false);
    this.searchTerm.set('');
    this.reloadFromFirstPage();
  }

  protected onPageChange(nextPage: number): void {
    if (nextPage === this.page()) return;
    this.page.set(nextPage);
    void this.loadList();
  }

  protected onSizeChange(nextSize: number): void {
    if (nextSize === this.size()) return;
    this.size.set(nextSize);
    this.page.set(1);
    void this.loadList();
  }

  private reloadFromFirstPage(): void {
    this.page.set(1);
    void this.loadList();
  }

  /* ---------- compteurs ---------- */

  protected countForNetwork(code: SocialNetworkCode): number {
    return this.stats()?.by_network[code] ?? 0;
  }

  protected countForFormat(format: PublicationFormat): number {
    return this.stats()?.by_format[format] ?? 0;
  }

  protected countForStatus(status: PublicationStatus): number {
    return this.stats()?.by_status[status] ?? 0;
  }

  protected countForSource(source: PublicationSource): number {
    return this.stats()?.by_source[source] ?? 0;
  }

  /** Créées dans IAGORA : l'ancien circuit et le nouveau cycle. */
  protected countInternal(): number {
    return this.countForSource('workflow') + this.countForSource('cycle');
  }

  /* ---------- médias & helpers ---------- */

  protected primaryNetwork(pub: PublicationSummaryDto): SocialNetworkCode {
    const first = pub.platform_codes[0] ?? 'facebook';
    return (KNOWN_NETWORKS.has(first) ? first : 'facebook') as SocialNetworkCode;
  }

  protected networkCode(code: string): SocialNetworkCode {
    return (KNOWN_NETWORKS.has(code) ? code : 'facebook') as SocialNetworkCode;
  }

  protected previewImage(pub: PublicationSummaryDto): string | null {
    if (this.brokenMediaIds().has(pub.id_publications)) return null;
    return pub.thumbnail_url || pub.media_url || null;
  }

  protected isVideoUrl(url: string): boolean {
    return /\.(mp4|mov|webm|m4v)(\?.*)?$/i.test(url);
  }

  protected onImageError(pub: PublicationSummaryDto): void {
    this.brokenMediaIds.update((cur) => {
      const next = new Set(cur);
      next.add(pub.id_publications);
      return next;
    });
  }

  /* ---------- dates ---------- */

  protected displayDate(pub: PublicationSummaryDto): string {
    const iso = pub.published_at ?? pub.scheduled_at ?? pub.created_at;
    if (!iso) return 'Sans date';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return 'Sans date';
    return d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  protected fullDate(pub: PublicationSummaryDto): string {
    const iso = pub.published_at ?? pub.scheduled_at ?? pub.created_at;
    if (!iso) return 'Aucune date';
    return this.formatDateTime(iso);
  }

  protected gmtDate(pub: PublicationSummaryDto): string | null {
    const iso = pub.published_at ?? pub.scheduled_at;
    if (!iso) return null;
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return null;
    return `${d.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      timeZone: 'UTC',
    })} à ${d.toISOString().slice(11, 16)} GMT`;
  }

  protected formatDateTime(iso: string | null): string {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('fr-FR', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  /* ---------- détail & actions ---------- */

  protected open(pub: PublicationSummaryDto): void {
    if (pub.source === 'workflow' || pub.source === 'cycle') {
      void this.router.navigate(
        pub.source === 'cycle'
          ? ['/publications/cycle', pub.id_publications]
          : ['/publications', pub.id_publications],
      );
      return;
    }
    this.openedPublication.set(pub);
  }

  protected close(): void {
    this.openedPublication.set(null);
  }

  protected async archivePlatformPost(pub: PublicationSummaryDto): Promise<void> {
    if (!pub.social_account_id || !pub.social_post_id || this.archivingId() !== null) return;
    this.archivingId.set(pub.social_post_id);
    this.error.set(null);
    try {
      await this.socialAccountsApi.archivePost(pub.social_account_id, pub.social_post_id);
      this.close();
      this.notice.set(`Publication « ${pub.title} » marquée comme retirée.`);
      await Promise.all([this.loadStats(), this.loadList()]);
    } catch (err) {
      this.error.set(toApiError(err).message);
    } finally {
      this.archivingId.set(null);
    }
  }

  /* ---------- export CSV ---------- */

  protected exportCsv(): void {
    const rows = this.items();
    if (!rows.length) return;

    const header = [
      'Titre',
      'Source',
      'Réseaux',
      'Format',
      'Statut',
      'Auteur / Compte',
      'Date',
      'Vues',
      'Réactions',
      'Commentaires',
      'Partages',
      'Lien',
    ];
    const escape = (val: string | number | null | undefined): string => {
      const s = String(val ?? '');
      return `"${s.replace(/"/g, '""')}"`;
    };
    const lines = [
      header.map(escape).join(';'),
      ...rows.map((p) =>
        [
          p.title,
          p.source === 'platform' ? 'Importée' : 'IAGORA',
          p.platform_codes.join(', '),
          this.formatLabels[p.format_code] ?? p.format_code,
          this.statusLabels[p.status_code] ?? p.status_code,
          p.author_name,
          this.fullDate(p),
          p.view_count,
          p.reaction_count,
          p.comment_count,
          p.share_count,
          p.permalink ?? '',
        ]
          .map(escape)
          .join(';'),
      ),
    ];

    const blob = new Blob(['\uFEFF' + lines.join('\n')], {
      type: 'text/csv;charset=utf-8;',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `publications-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }
}

function toggleSet<T>(current: ReadonlySet<T>, value: T): ReadonlySet<T> {
  const next = new Set(current);
  if (!next.delete(value)) next.add(value);
  return next;
}
