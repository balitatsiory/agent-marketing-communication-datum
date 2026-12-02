import type { EChartsOption, LineSeriesOption } from 'echarts';
import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { NewsletterApi, NewsletterStatsDto } from '../../../core/api/newsletter.api';
import { PublicationStatsDto, PublicationsApi } from '../../../core/api/publications.api';
import { SocialAccountDto, SocialAccountsApi } from '../../../core/api/social-accounts.api';
import { WebinarDto, WebinarStatsDto, WebinarsApi } from '../../../core/api/webinars.api';
import { Publication, publicationLink } from '../../../core/models/publication';
import { NETWORK_SERIES_COLORS, SocialNetworkCode } from '../../../core/models/social-network';
import { PublicationStore } from '../../../core/services/publication-store';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import { StatusBadge } from '../../../shared/status-badge/status-badge';
import { Chart } from '../../../shared/chart/chart';
import { networkSeriesColors } from '../../../shared/chart/chart-theme';

/** Fenêtre d'observation du graphique d'abonnés. */
type Window = 7 | 30;

/** Critère de classement des publications. */
type TopMetric = 'views' | 'reactions';

/** Les blocs qui se chargent séparément : l'un en échec ne masque pas les autres. */
type Block = 'publications' | 'accounts' | 'followers' | 'webinars' | 'newsletter';

const BLOCK_LABELS: Readonly<Record<Block, string>> = {
  publications: 'les publications',
  accounts: 'les réseaux',
  followers: "les relevés d'abonnés",
  webinars: 'les webinaires',
  newsletter: 'les envois de newsletter',
};

/** Une entrée de la file « à traiter ». */
interface ActionItem {
  /** Libellé au singulier et au pluriel : « 1 compte » et non « 1 comptes ». */
  readonly one: string;
  readonly many: string;
  readonly count: number;
  readonly route: string;
  readonly isUrgent: boolean;
}

/** Relevé d'abonnés d'un réseau : une valeur par jour, tous comptes du réseau cumulés. */
interface FollowerSeries {
  readonly code: SocialNetworkCode;
  readonly label: string;
  /** Jours `AAAA-MM-JJ` croissants. */
  readonly points: readonly { readonly date: string; readonly value: number }[];
}

/** Comptes dont l'accès est à rétablir. */
const ACCOUNT_STATUS_TO_FIX: readonly string[] = ['to_reconnect', 'authorization_incomplete'];

/**
 * Tableau de bord — OB-07 « un tableau de bord unique », F-19 à F-21.
 *
 * Chaque bloc lit l'API ; rien n'est inventé. Un bloc dont la donnée n'existe pas encore
 * (les messages, les présences aux webinaires) n'est pas affiché, et un bloc dont le
 * chargement échoue le dit au lieu de montrer des zéros.
 */
@Component({
  selector: 'app-overview',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Topbar, Icon, NetworkLogo, StatusBadge, Chart],
  templateUrl: './overview.html',
  styleUrl: './overview.scss',
})
export class Overview implements OnInit {
  protected readonly publications = inject(PublicationStore);
  protected readonly link = publicationLink;
  private readonly publicationsApi = inject(PublicationsApi);
  private readonly accountsApi = inject(SocialAccountsApi);
  private readonly webinarsApi = inject(WebinarsApi);
  private readonly newsletterApi = inject(NewsletterApi);
  private readonly session = inject(Session);

  /** Créer une publication demande son droit : sans lui, le bouton n'est pas proposé. */
  protected readonly canCreate = computed(() => this.session.has('create_publications'));

  protected readonly window = signal<Window>(30);
  protected readonly topMetric = signal<TopMetric>('views');

  private readonly publicationStats = signal<PublicationStatsDto | null>(null);
  private readonly accounts = signal<readonly SocialAccountDto[] | null>(null);
  private readonly followerSeries = signal<readonly FollowerSeries[] | null>(null);
  private readonly webinarStats = signal<WebinarStatsDto | null>(null);
  protected readonly nextWebinars = signal<readonly WebinarDto[]>([]);
  private readonly newsletterStats = signal<NewsletterStatsDto | null>(null);

  /** Blocs dont le chargement a échoué, avec la raison. */
  protected readonly errors = signal<Readonly<Partial<Record<Block, string>>>>({});
  protected readonly isLoading = signal(true);

  protected readonly failedBlocks = computed(() =>
    (Object.keys(this.errors()) as Block[]).map((block) => BLOCK_LABELS[block]),
  );

  ngOnInit(): void {
    void this.load();
  }

  protected reload(): void {
    void this.load();
  }

  private fail(block: Block, error: unknown): void {
    this.errors.update((current) => ({ ...current, [block]: toApiError(error).message }));
  }

  private async load(): Promise<void> {
    this.isLoading.set(true);
    this.errors.set({});
    await Promise.all([
      this.loadPublications(),
      this.loadAccounts(),
      this.loadWebinars(),
      this.loadNewsletter(),
    ]);
    this.isLoading.set(false);
  }

  private async loadPublications(): Promise<void> {
    try {
      this.publicationStats.set(await this.publicationsApi.stats());
    } catch (error) {
      this.fail('publications', error);
    }
    // La liste détaillée sert au classement ; sa propre erreur est portée par le magasin.
    await this.publications.loadFromApi();
    const message = this.publications.loadError();
    if (message) this.errors.update((current) => ({ ...current, publications: message }));
  }

  private async loadAccounts(): Promise<void> {
    try {
      const accounts = await this.accountsApi.list();
      this.accounts.set(accounts);
      await this.loadFollowers(accounts);
    } catch (error) {
      this.fail('accounts', error);
    }
  }

  /** Un relevé par compte, regroupés par réseau. Sans relevé, le graphique n'est pas montré. */
  private async loadFollowers(accounts: readonly SocialAccountDto[]): Promise<void> {
    try {
      const connected = accounts.filter((account) => account.status_code === 'active');
      const statistics = await Promise.all(
        connected.map((account) => this.accountsApi.statistics(account.id_social_accounts, 30)),
      );
      const byNetwork = new Map<string, { label: string; days: Map<string, number> }>();
      connected.forEach((account, index) => {
        const entry = byNetwork.get(account.platform_code) ?? {
          label: account.platform_label,
          days: new Map<string, number>(),
        };
        for (const point of statistics[index].series['followers'] ?? []) {
          entry.days.set(point.metric_date, (entry.days.get(point.metric_date) ?? 0) + point.value);
        }
        byNetwork.set(account.platform_code, entry);
      });
      this.followerSeries.set(
        [...byNetwork.entries()]
          .map(([code, entry]) => ({
            code: code as SocialNetworkCode,
            label: entry.label,
            points: [...entry.days.entries()]
              .sort(([left], [right]) => left.localeCompare(right))
              .map(([date, value]) => ({ date, value })),
          }))
          .filter((series) => series.points.length > 0),
      );
    } catch (error) {
      this.fail('followers', error);
    }
  }

  private async loadWebinars(): Promise<void> {
    try {
      const [stats, next] = await Promise.all([
        this.webinarsApi.stats({}),
        this.webinarsApi.list({ status: 'scheduled', size: 2, sort: 'date', direction: 'asc' }),
      ]);
      this.webinarStats.set(stats);
      this.nextWebinars.set(next.items);
    } catch (error) {
      this.fail('webinars', error);
    }
  }

  private async loadNewsletter(): Promise<void> {
    try {
      this.newsletterStats.set(await this.newsletterApi.stats());
    } catch (error) {
      this.fail('newsletter', error);
    }
  }

  /* ---------- publications ---------- */

  /** Compteurs par statut ; `null` tant que l'API n'a pas répondu (ou a échoué). */
  protected readonly publicationCounts = computed(() => {
    const stats = this.publicationStats();
    if (stats === null) return null;
    const by = stats.by_status;
    return {
      published: (by['published'] ?? 0) + (by['partiallyPublished'] ?? 0),
      scheduled: (by['scheduled'] ?? 0) + (by['approved'] ?? 0),
      review: by['review'] ?? 0,
      draft: by['draft'] ?? 0,
    };
  });

  /** Les cinq publications les plus vues, ou les plus réagies. */
  protected readonly topPublications = computed<readonly Publication[]>(() => {
    const metric = this.topMetric();
    return [...this.publications.everything()]
      .filter((publication) => publication.publishedAt !== null)
      .sort((left, right) =>
        metric === 'views'
          ? right.viewCount - left.viewCount
          : right.reactionCount - left.reactionCount,
      )
      .slice(0, 5);
  });

  protected metricOf(publication: Publication): number {
    return this.topMetric() === 'views' ? publication.viewCount : publication.reactionCount;
  }

  /* ---------- abonnés ---------- */

  /** Les séries, rognées à la fenêtre choisie (les `window` derniers jours relevés). */
  private readonly windowedSeries = computed<readonly FollowerSeries[]>(() =>
    (this.followerSeries() ?? []).map((series) => ({
      ...series,
      points: series.points.slice(-this.window()),
    })),
  );

  protected readonly hasFollowers = computed(() => this.windowedSeries().length > 0);

  /** Somme des derniers relevés de chaque réseau. */
  protected readonly followerTotal = computed(() =>
    this.windowedSeries().reduce(
      (sum, series) => sum + (series.points[series.points.length - 1]?.value ?? 0),
      0,
    ),
  );

  private gainOf(series: FollowerSeries): number {
    if (series.points.length < 2) return 0;
    return series.points[series.points.length - 1].value - series.points[0].value;
  }

  /** Progression sur la fenêtre : dernier relevé moins le premier, réseau par réseau. */
  protected readonly followerGain = computed(() =>
    this.windowedSeries().reduce((sum, series) => sum + this.gainOf(series), 0),
  );

  protected readonly followerGainRate = computed(() => {
    const start = this.followerTotal() - this.followerGain();
    if (start === 0) return '0';
    const rate = Math.round((this.followerGain() / start) * 1000) / 10;
    return rate.toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  });

  protected readonly isGaining = computed(() => this.followerGain() > 0);

  /**
   * Bornes de l'axe vertical.
   *
   * L'axe ne part pas de zéro : entre 12 000 et 12 800 abonnés, un axe depuis zéro écraserait
   * la courbe en une ligne plate. Le choix est annoncé par la mention sous le graphique.
   */
  protected readonly followerScale = computed(() => {
    const valeurs = this.windowedSeries().flatMap((series) =>
      series.points.map((point) => point.value),
    );
    return { min: Math.min(...valeurs), max: Math.max(...valeurs) };
  });

  /** Jours relevés, du plus ancien au plus récent, tous réseaux confondus. */
  private readonly days = computed<readonly string[]>(() =>
    [...new Set(this.windowedSeries().flatMap((s) => s.points.map((p) => p.date)))].sort(),
  );

  /** Option ECharts de la courbe d'abonnés, une série par réseau. */
  protected readonly followerChartOption = computed<EChartsOption>(() => {
    const couleurs = networkSeriesColors();
    const jours = this.days();
    const { min, max } = this.followerScale();
    const marge = Math.max(1, Math.round((max - min) * 0.12));

    const series: LineSeriesOption[] = this.windowedSeries().map((entry) => {
      const parJour = new Map(entry.points.map((point) => [point.date, point.value]));
      return {
        type: 'line',
        name: entry.label,
        // Un jour sans relevé reste vide : la courbe ne comble pas un trou en l'inventant.
        data: jours.map((jour) => parJour.get(jour) ?? null),
        connectNulls: false,
        showSymbol: false,
        symbol: 'circle',
        symbolSize: 7,
        lineStyle: { width: 2, color: couleurs[entry.code] },
        itemStyle: { color: couleurs[entry.code], borderColor: '#fff', borderWidth: 2 },
        emphasis: { focus: 'series' },
      };
    });

    return {
      grid: { left: 56, right: 18, top: 14, bottom: 26 },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (valeur) => Number(valeur).toLocaleString('fr-FR'),
      },
      xAxis: {
        type: 'category',
        data: jours.map((jour) => shortDate(jour)),
        boundaryGap: false,
        axisLabel: { interval: Math.ceil(jours.length / 5) },
      },
      yAxis: {
        type: 'value',
        min: min - marge,
        max: max + marge,
        axisLabel: { formatter: (valeur: number) => valeur.toLocaleString('fr-FR') },
      },
      series,
    };
  });

  /** Gain par réseau sur la fenêtre, le plus gros d'abord. */
  protected readonly gainByNetwork = computed(() =>
    this.windowedSeries()
      .map((series) => ({ series, gain: this.gainOf(series) }))
      .sort((left, right) => right.gain - left.gain),
  );

  protected colorOf(code: SocialNetworkCode): string {
    return NETWORK_SERIES_COLORS[code];
  }

  /* ---------- webinaires ---------- */

  protected readonly webinarCounts = computed(() => {
    const stats = this.webinarStats();
    if (stats === null) return null;
    return {
      upcoming: stats.scheduled,
      past: stats.past,
      draft: stats.draft,
      registrations: stats.registrations,
      consented: stats.consented_registrations,
    };
  });

  protected webinarDay(webinar: WebinarDto): string {
    if (!webinar.starts_at) return 'date à fixer';
    return new Date(webinar.starts_at).toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'short',
    });
  }

  /* ---------- file « à traiter » ---------- */

  private readonly accountsToFix = computed(
    () =>
      (this.accounts() ?? []).filter((account) => ACCOUNT_STATUS_TO_FIX.includes(account.status_code))
        .length,
  );

  /**
   * Ce qui attend une action humaine.
   *
   * OB-04 : aucune publication ne part sans validation. Cette file est la traduction de cette
   * règle sur le tableau de bord. Seuls les blocs chargés y figurent.
   */
  protected readonly actionItems = computed<readonly ActionItem[]>(() =>
    [
      {
        one: 'publication à valider',
        many: 'publications à valider',
        count: this.publicationCounts()?.review ?? 0,
        route: '/publications',
        isUrgent: true,
      },
      {
        one: 'compte à reconnecter',
        many: 'comptes à reconnecter',
        count: this.accountsToFix(),
        route: '/reseaux',
        isUrgent: true,
      },
      {
        one: 'envoi de newsletter à reprendre',
        many: 'envois de newsletter à reprendre',
        count: this.newsletterStats()?.needing_attention ?? 0,
        route: '/newsletter/envois',
        isUrgent: false,
      },
    ].filter((item) => item.count > 0),
  );

  protected readonly totalToHandle = computed(() =>
    this.actionItems().reduce((sum, item) => sum + item.count, 0),
  );

  /* ---------- par canal ---------- */

  /**
   * Activité par canal — F-19, « performance par canal ».
   *
   * On compte les publications par réseau et l'audience des comptes, pas les vues :
   * `viewCount` est un cumul porté par la publication, pas ventilé par réseau.
   */
  protected readonly byChannel = computed(() => {
    const accounts = (this.accounts() ?? []).filter((account) => account.status_code === 'active');
    const parReseau = new Map<
      string,
      { code: SocialNetworkCode; label: string; followers: number | null }
    >();
    for (const account of accounts) {
      const entry = parReseau.get(account.platform_code) ?? {
        code: account.platform_code as SocialNetworkCode,
        label: account.platform_label,
        followers: null,
      };
      if (account.metrics.followers !== null) {
        entry.followers = (entry.followers ?? 0) + account.metrics.followers;
      }
      parReseau.set(account.platform_code, entry);
    }
    const published = this.publicationStats()?.by_network ?? {};
    const rows = [...parReseau.values()].map((entry) => ({
      ...entry,
      publications: published[entry.code] ?? 0,
    }));
    const maxPublications = Math.max(1, ...rows.map((row) => row.publications));
    return rows
      .map((row) => ({ ...row, share: Math.round((row.publications / maxPublications) * 100) }))
      .sort((left, right) => right.publications - left.publications);
  });

  protected displayDate(publication: Publication): string {
    const iso = publication.publishedAt ?? publication.scheduledAt;
    if (!iso) return '—';
    return new Date(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
  }
}

/** `2026-12-02` → `02/12`. */
function shortDate(day: string): string {
  const [, month, date] = day.split('-');
  return `${date}/${month}`;
}
