import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import type { EChartsOption } from 'echarts';
import { toApiError } from '../../../core/api/api-error';
import { WebinarDto, WebinarsApi } from '../../../core/api/webinars.api';
import {
  PUBLICATION_FORMAT_LABELS,
  PUBLICATION_STATUS_LABELS,
  Publication,
  PublicationStatus,
  publicationLink,
} from '../../../core/models/publication';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { PublicationStore } from '../../../core/services/publication-store';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Chart } from '../../../shared/chart/chart';
import { cssToken, networkSeriesColors } from '../../../shared/chart/chart-theme';
import { Dialog } from '../../../shared/dialog/dialog';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import { StatusBadge } from '../../../shared/status-badge/status-badge';
import { WebinarDetailDialog } from '../../webinars/webinar-detail/webinar-detail';

const NETWORK_LABELS: Readonly<Record<SocialNetworkCode, string>> = {
  linkedin: 'LinkedIn',
  facebook: 'Facebook',
  instagram: 'Instagram',
  tiktok: 'TikTok',
  youtube: 'YouTube',
};

/** Une case du calendrier mensuel. */
interface CalendarDay {
  readonly date: Date;
  /** Clé `AAAA-MM-JJ` en heure locale, utilisée pour la sélection et les liens. */
  readonly key: string;
  /** Numéro du jour, affiché dans la case. */
  readonly dayNumber: number;
  /** Faux pour les jours de débord du mois précédent ou suivant. */
  readonly isInMonth: boolean;
  readonly isToday: boolean;
  /** Vrai quand aucune publication ni aucun webinaire n'est prévu ce jour. */
  readonly isEmpty: boolean;
  readonly publications: readonly Publication[];
  /** Webinaires dont la séance tombe ce jour. */
  readonly webinars: readonly WebinarDto[];
}

/** Une colonne du tableau Kanban. */
interface KanbanColumn {
  readonly status: PublicationStatus;
  readonly label: string;
  readonly publications: readonly Publication[];
}

/** Colonnes retenues : le flux de production, sans les états terminaux. */
const KANBAN_STATUSES: readonly PublicationStatus[] = [
  'draft',
  'review',
  'approved',
  'scheduled',
  'published',
];

/** Calendrier éditorial — maquettes 7a (mois) et 8b (Kanban). */
@Component({
  selector: 'app-editorial-calendar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Topbar, Dialog, Icon, NetworkLogo, StatusBadge, WebinarDetailDialog, Chart],
  templateUrl: './editorial-calendar.html',
  styleUrl: './editorial-calendar.scss',
})
export class EditorialCalendar implements OnInit {
  protected readonly store = inject(PublicationStore);
  private readonly webinarsApi = inject(WebinarsApi);
  private readonly session = inject(Session);

  /** Webinaires datés, lus depuis l'API. */
  private readonly webinars = signal<readonly WebinarDto[]>([]);
  protected readonly webinarsError = signal<string | null>(null);

  ngOnInit(): void {
    void this.store.loadFromApi();
    void this.loadWebinars();
  }

  /** Recharge publications et webinaires, après une erreur par exemple. */
  protected reload(): void {
    void this.store.loadFromApi();
    void this.loadWebinars();
  }

  /** Webinaire dont la fiche est ouverte en fenêtre, comme sur l'écran Webinaires. */
  protected readonly openedWebinar = signal<number | null>(null);

  /** La fiche a changé (date, annulation, archivage) : le calendrier doit suivre. */
  protected refreshWebinars(): void {
    void this.loadWebinars();
  }

  private async loadWebinars(): Promise<void> {
    this.webinarsError.set(null);
    try {
      const page = await this.webinarsApi.list({ size: 100, sort: 'date', direction: 'desc' });
      this.webinars.set(page.items.filter((webinar) => webinar.starts_at !== null));
    } catch (error) {
      this.webinarsError.set(toApiError(error).message);
    }
  }
  /** Créer une publication demande son droit : sans lui, le bouton n'est pas proposé. */
  protected readonly canCreate = computed(() => this.session.has('create_publications'));
  /** Créer un événement (webinaire) demande son droit. */
  protected readonly canManageWebinars = computed(() => this.session.has('manage_webinars'));

  protected readonly formatLabels = PUBLICATION_FORMAT_LABELS;
  protected readonly link = publicationLink;
  protected readonly statusLabels = PUBLICATION_STATUS_LABELS;
  protected readonly weekdayNames = ['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.'];

  protected readonly view = signal<'month' | 'kanban'>('month');
  protected readonly selected = signal<Publication | null>(null);
  /** Date vide sélectionnée dans la grille, pour proposer une action rapide. */
  protected readonly selectedEmptyDay = signal<CalendarDay | null>(null);

  /** Premier jour du mois affiché. */
  private readonly cursor = signal(startOfMonth(new Date()));

  protected readonly monthLabel = computed(() =>
    this.cursor().toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' }),
  );

  /**
   * Grille du mois : six semaines de sept jours, lundi en tête.
   *
   * Six semaines toujours, pour que la hauteur ne saute pas d'un mois
   * à l'autre.
   */
  protected readonly weeks = computed<readonly (readonly CalendarDay[])[]>(() => {
    const first = this.cursor();
    const todayKey = dateKey(new Date());
    const byDay = this.publicationsByDay();
    const webinarsByDay = this.webinarsByDay();

    // Reculer jusqu'au lundi qui ouvre la grille.
    const start = new Date(first);
    const offset = (first.getDay() + 6) % 7;
    start.setDate(first.getDate() - offset);

    const weeks: CalendarDay[][] = [];
    const cursor = new Date(start);

    for (let week = 0; week < 6; week += 1) {
      const days: CalendarDay[] = [];
      for (let day = 0; day < 7; day += 1) {
        const date = new Date(cursor);
        const key = dateKey(date);
        const publications = byDay.get(key) ?? [];
        const webinars = webinarsByDay.get(key) ?? [];
        days.push({
          date,
          key,
          dayNumber: date.getDate(),
          isInMonth: date.getMonth() === first.getMonth(),
          isToday: key === todayKey,
          isEmpty: publications.length === 0 && webinars.length === 0,
          publications,
          webinars,
        });
        cursor.setDate(cursor.getDate() + 1);
      }
      weeks.push(days);
    }

    return weeks;
  });

  /** Webinaires du mois affiché. */
  protected readonly monthWebinars = computed(() => {
    const first = this.cursor();
    return this.webinars()
      .filter((webinar) => {
        const date = new Date(webinar.starts_at as string);
        return date.getFullYear() === first.getFullYear() && date.getMonth() === first.getMonth();
      })
      .sort((left, right) => (left.starts_at as string).localeCompare(right.starts_at as string));
  });

  /** Index des webinaires par jour. */
  private readonly webinarsByDay = computed(() => {
    const index = new Map<string, WebinarDto[]>();
    for (const webinar of this.webinars()) {
      const key = dateKey(new Date(webinar.starts_at as string));
      const bucket = index.get(key);
      if (bucket) bucket.push(webinar);
      else index.set(key, [webinar]);
    }
    return index;
  });

  protected webinarTime(webinar: WebinarDto): string {
    if (!webinar.is_time_known) return '—';
    return new Date(webinar.starts_at as string).toLocaleTimeString('fr-FR', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  /** Publications programmées du mois affiché, par ordre chronologique. */
  protected readonly monthPublications = computed(() => {
    const first = this.cursor();
    return this.store
      .everything()
      .filter((publication) => {
        const iso = publication.scheduledAt ?? publication.publishedAt;
        if (!iso) return false;
        const date = new Date(iso);
        return date.getFullYear() === first.getFullYear() && date.getMonth() === first.getMonth();
      })
      .sort((left, right) => sortKey(left).localeCompare(sortKey(right)));
  });

  /** Indicateurs éditoriaux calculés sur le mois affiché. */
  protected readonly monthStats = computed(() => {
    const first = this.cursor();
    const daysInMonth = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    const pubs = this.monthPublications();
    const webs = this.monthWebinars();

    const pubDays = new Set<string>();
    let publishedCount = 0;
    let scheduledCount = 0;
    for (const pub of pubs) {
      const iso = pub.scheduledAt ?? pub.publishedAt;
      if (iso) pubDays.add(dateKey(new Date(iso)));
      if (pub.status === 'published') publishedCount += 1;
      else if (pub.status === 'scheduled' || pub.status === 'approved') scheduledCount += 1;
    }

    const webinarDays = new Set<string>();
    for (const web of webs) {
      if (web.starts_at) webinarDays.add(dateKey(new Date(web.starts_at)));
    }

    const coveredByPublications = pubDays.size;
    let coveredByWebinarsOnly = 0;
    for (const key of webinarDays) {
      if (!pubDays.has(key)) coveredByWebinarsOnly += 1;
    }
    const coveredTotal = coveredByPublications + coveredByWebinarsOnly;
    const emptyDays = Math.max(0, daysInMonth - coveredTotal);
    const publicationCoveragePct = Math.round((coveredByPublications / daysInMonth) * 100);
    const totalCoveragePct = Math.round((coveredTotal / daysInMonth) * 100);
    const totalContent = pubs.length + webs.length;
    const avgPerWeek = Math.round((totalContent / (daysInMonth / 7)) * 10) / 10;

    return {
      daysInMonth,
      coveredByPublications,
      coveredByWebinarsOnly,
      coveredTotal,
      emptyDays,
      publicationCoveragePct,
      totalCoveragePct,
      publicationsCount: pubs.length,
      webinarsCount: webs.length,
      publishedCount,
      scheduledCount,
      avgPerWeek,
    };
  });

  /** Graphique 1 (Donut) : part du mois couverte par des publications et webinaires. */
  protected readonly coverageChartOption = computed<EChartsOption>(() => {
    const s = this.monthStats();
    const accent = cssToken('--accent', '#167fa4');
    const webinarColor = cssToken('--series-facebook', '#a855f7');
    const emptyColor = cssToken('--ground-2', '#eaf1f4');
    const ink = cssToken('--ink', '#212529');
    const muted = cssToken('--muted', '#5d6d76');

    const slices: { name: string; value: number; itemStyle: { color: string } }[] = [
      {
        name: 'Jours avec publication',
        value: s.coveredByPublications,
        itemStyle: { color: accent },
      },
    ];
    if (s.coveredByWebinarsOnly > 0) {
      slices.push({
        name: 'Webinaire seul',
        value: s.coveredByWebinarsOnly,
        itemStyle: { color: webinarColor },
      });
    }
    slices.push({
      name: 'Jours sans contenu',
      value: s.emptyDays,
      itemStyle: { color: emptyColor },
    });

    return {
      tooltip: {
        trigger: 'item',
        formatter: '{b} : <b>{c} j</b> ({d}%)',
      },
      legend: {
        bottom: 0,
        left: 'center',
        itemWidth: 10,
        itemHeight: 10,
        textStyle: { fontSize: 11 },
      },
      title: {
        text: `${s.publicationCoveragePct} %`,
        subtext: `${s.coveredByPublications} / ${s.daysInMonth} j`,
        left: 'center',
        top: '34%',
        itemGap: 2,
        textStyle: { fontSize: 20, fontWeight: 700, color: ink },
        subtextStyle: { fontSize: 11, color: muted },
      },
      series: [
        {
          name: 'Couverture',
          type: 'pie',
          radius: ['54%', '74%'],
          center: ['50%', '43%'],
          avoidLabelOverlap: true,
          label: { show: false },
          emphasis: { scale: true, scaleSize: 4 },
          data: slices,
        },
      ],
    };
  });

  /** Graphique 2 (Barres empilées) : cadence hebdomadaire sur le mois affiché. */
  protected readonly weeklyChartOption = computed<EChartsOption>(() => {
    const accent = cssToken('--accent', '#167fa4');
    const webinarColor = cssToken('--series-facebook', '#a855f7');

    const activeWeeks = this.weeks()
      .map((week) => week.filter((day) => day.isInMonth))
      .filter((days) => days.length > 0);

    const labels = activeWeeks.map((days, idx) => {
      const start = days[0].dayNumber;
      const end = days[days.length - 1].dayNumber;
      return `S${idx + 1} (${start}–${end})`;
    });
    const pubCounts = activeWeeks.map((days) =>
      days.reduce((sum, d) => sum + d.publications.length, 0),
    );
    const webCounts = activeWeeks.map((days) =>
      days.reduce((sum, d) => sum + d.webinars.length, 0),
    );

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
      },
      legend: {
        bottom: 0,
        left: 'center',
        itemWidth: 10,
        itemHeight: 10,
        textStyle: { fontSize: 11 },
      },
      grid: {
        left: 34,
        right: 12,
        top: 14,
        bottom: 46,
      },
      xAxis: {
        type: 'category',
        data: labels,
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
      },
      series: [
        {
          name: 'Publications',
          type: 'bar',
          stack: 'activite',
          barMaxWidth: 26,
          itemStyle: { color: accent, borderRadius: [4, 4, 0, 0] },
          data: pubCounts,
        },
        {
          name: 'Webinaires',
          type: 'bar',
          stack: 'activite',
          barMaxWidth: 26,
          itemStyle: { color: webinarColor, borderRadius: [4, 4, 0, 0] },
          data: webCounts,
        },
      ],
    };
  });

  /** Graphique 3 (Barres horizontales) : répartition des publications du mois par réseau. */
  protected readonly networkChartOption = computed<EChartsOption | null>(() => {
    const pubs = this.monthPublications();
    if (pubs.length === 0) return null;

    const counts = new Map<SocialNetworkCode, number>();
    for (const pub of pubs) {
      for (const net of pub.networks) {
        counts.set(net, (counts.get(net) ?? 0) + 1);
      }
    }
    if (counts.size === 0) return null;

    const palette = networkSeriesColors();
    const entries = [...counts.entries()].sort((a, b) => b[1] - a[1]);

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
      },
      grid: {
        left: 78,
        right: 20,
        top: 10,
        bottom: 24,
      },
      xAxis: {
        type: 'value',
        minInterval: 1,
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: entries.map(([code]) => NETWORK_LABELS[code]),
      },
      series: [
        {
          name: 'Publications',
          type: 'bar',
          barMaxWidth: 18,
          data: entries.map(([code, value]) => ({
            value,
            itemStyle: {
              color: palette[code],
              borderRadius: [0, 4, 4, 0],
            },
          })),
        },
      ],
    };
  });

  protected readonly kanbanColumns = computed<readonly KanbanColumn[]>(() =>
    KANBAN_STATUSES.map((status) => ({
      status,
      label: PUBLICATION_STATUS_LABELS[status],
      publications: this.store.everything().filter((publication) => publication.status === status),
    })),
  );

  /** Index des publications par jour, pour ne pas filtrer dans chaque case. */
  private readonly publicationsByDay = computed(() => {
    const index = new Map<string, Publication[]>();
    for (const publication of this.store.everything()) {
      const iso = publication.scheduledAt ?? publication.publishedAt;
      if (!iso) continue;
      const key = dateKey(new Date(iso));
      const bucket = index.get(key);
      if (bucket) bucket.push(publication);
      else index.set(key, [publication]);
    }
    return index;
  });

  protected shiftMonth(delta: number): void {
    const next = new Date(this.cursor());
    next.setMonth(next.getMonth() + delta);
    this.cursor.set(startOfMonth(next));
  }

  protected goToToday(): void {
    this.cursor.set(startOfMonth(new Date()));
  }

  protected timeOf(publication: Publication): string {
    const iso = publication.scheduledAt ?? publication.publishedAt;
    if (!iso) return '—';
    return new Date(iso).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  }

  protected dateOf(publication: Publication): string {
    const iso = publication.scheduledAt ?? publication.publishedAt;
    if (!iso) return 'Sans date';
    return new Date(iso).toLocaleDateString('fr-FR', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
    });
  }

  protected select(publication: Publication): void {
    this.selectedEmptyDay.set(null);
    this.selected.set(publication);
  }

  protected selectEmptyDay(day: CalendarDay): void {
    if (!day.isEmpty) return;
    this.selected.set(null);
    this.selectedEmptyDay.set(day);
  }

  protected onEmptyDaySpace(event: Event, day: CalendarDay): void {
    if (!day.isEmpty) return;
    event.preventDefault();
    this.selectEmptyDay(day);
  }

  protected closeEmptyDayModal(): void {
    this.selectedEmptyDay.set(null);
  }

  protected formatFullDate(date: Date): string {
    const label = date.toLocaleDateString('fr-FR', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
    });
    return label.charAt(0).toUpperCase() + label.slice(1);
  }
}

/** Premier jour du mois, à minuit. */
function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

/** Clé `AAAA-MM-JJ` en heure locale — `toISOString` décalerait d'un fuseau. */
function dateKey(date: Date): string {
  const month = `${date.getMonth() + 1}`.padStart(2, '0');
  const day = `${date.getDate()}`.padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function sortKey(publication: Publication): string {
  return publication.scheduledAt ?? publication.publishedAt ?? '';
}
