import { DatePipe, DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  output,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import type { EChartsOption } from 'echarts';

import { toApiError } from '../../../core/api/api-error';
import { AnalyticsDto, HistoryPageDto, MessagesApi } from '../../../core/api/messages.api';
import { Chart } from '../../../shared/chart/chart';
import { cssToken, networkSeriesColors } from '../../../shared/chart/chart-theme';
import { Icon } from '../../../shared/icon/icon';
import { WebhookAccordion } from '../webhook-accordion/webhook-accordion';
import { CHANNEL_LABELS, CHANNEL_SHORT, PLATFORM_LABELS, elapsedLabel } from '../messages.util';

const deux = (n: number): string => String(n).padStart(2, '0');

/** `yyyy-mm-dd` du jour local. */
function jour(date: Date): string {
  return `${date.getFullYear()}-${deux(date.getMonth() + 1)}-${deux(date.getDate())}`;
}

/** Délai en minutes, lisible : « 14 min », « 2 h 05 ». */
export function durationLabel(minutes: number | null): string {
  if (minutes === null) return '—';
  if (minutes < 1) return '< 1 min';
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const heures = Math.floor(minutes / 60);
  return `${heures} h ${deux(Math.round(minutes % 60))}`;
}

/**
 * « Statistiques & Analyse » : volumes, délais, coût de l'IA, répartition, historique paginé,
 * et l'accordéon du webhook à donner à Meta. Tout vient de la base : rien n'est inventé.
 */
@Component({
  selector: 'app-messages-stats',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, DecimalPipe, FormsModule, Chart, Icon, WebhookAccordion],
  templateUrl: './messages-stats.html',
  styleUrl: './messages-stats.scss',
})
export class MessagesStats {
  private readonly api = inject(MessagesApi);

  /** Ouvre une conversation dans la boîte de réception. */
  readonly open = output<number>();

  protected readonly channelLabels = CHANNEL_LABELS;
  protected readonly channelShort = CHANNEL_SHORT;
  protected readonly platformLabels = PLATFORM_LABELS;
  protected readonly sizes = [5, 8, 15] as const;
  protected readonly platformCodes = ['instagram', 'facebook'] as const;

  protected readonly end = signal(jour(new Date()));
  protected readonly start = signal(jour(new Date(Date.now() - 29 * 86_400_000)));
  protected readonly stats = signal<AnalyticsDto | null>(null);
  protected readonly history = signal<HistoryPageDto | null>(null);
  protected readonly historyPage = signal(1);
  protected readonly historySize = signal<number>(5);
  protected readonly error = signal<string | null>(null);
  protected readonly historyError = signal<string | null>(null);
  protected readonly loading = signal(false);
  protected readonly now = signal(Date.now());
  protected readonly refreshedAt = signal(Date.now());
  protected readonly spinning = signal(false);
  /** Change à chaque actualisation : l'accordéon relit l'état de la réception. */
  protected readonly tick = signal(0);

  protected readonly syncLabel = computed(() => elapsedLabel(this.now() - this.refreshedAt()));
  protected readonly historyPages = computed(() => {
    const h = this.history();
    return h ? Math.max(1, Math.ceil(h.total / h.size)) : 1;
  });
  protected readonly pageNumbers = computed(() =>
    Array.from({ length: this.historyPages() }, (_, i) => i + 1),
  );
  protected readonly range = computed(() => {
    const h = this.history();
    if (!h || h.total === 0) return '0–0 sur 0';
    const debut = (h.page - 1) * h.size + 1;
    return `${debut}–${Math.min(debut + h.size - 1, h.total)} sur ${h.total}`;
  });

  protected readonly dailyOption = computed<EChartsOption>(() => {
    const daily = this.stats()?.daily;
    const principal = cssToken('--accent-deep', '#0a4d64');
    const ok = cssToken('--ok', '#157347');
    return {
      tooltip: { trigger: 'axis' },
      legend: { bottom: 0, itemWidth: 12, itemHeight: 8 },
      grid: { left: 40, right: 14, top: 14, bottom: 38 },
      xAxis: {
        type: 'category',
        data: (daily?.labels ?? []).map((l) => `${l.slice(8, 10)}/${l.slice(5, 7)}`),
        boundaryGap: false,
        axisLine: { show: false },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
      },
      series: [
        {
          name: 'Messages reçus',
          type: 'line',
          smooth: true,
          symbolSize: 5,
          data: [...(daily?.received ?? [])],
          itemStyle: { color: principal },
          lineStyle: { width: 2.5, color: principal },
          areaStyle: { color: principal, opacity: 0.1 },
        },
        {
          name: 'Réponses envoyées',
          type: 'line',
          smooth: true,
          symbolSize: 5,
          data: [...(daily?.sent ?? [])],
          itemStyle: { color: ok },
          lineStyle: { width: 2.5, color: ok },
        },
      ],
    };
  });

  protected readonly platformOption = computed<EChartsOption>(() => {
    const couleurs = networkSeriesColors();
    const par = this.stats()?.by_platform ?? {};
    return {
      tooltip: { trigger: 'item' },
      legend: { bottom: 0, itemWidth: 12, itemHeight: 8 },
      series: [
        {
          name: 'Conversations',
          type: 'pie',
          radius: ['58%', '80%'],
          center: ['50%', '44%'],
          label: { show: false },
          itemStyle: { borderColor: '#ffffff', borderWidth: 2 },
          data: (['instagram', 'facebook'] as const).map((code) => ({
            name: PLATFORM_LABELS[code],
            value: par[code] ?? 0,
            itemStyle: { color: couleurs[code] },
          })),
        },
      ],
    };
  });

  protected readonly channelOption = computed<EChartsOption>(() => {
    const par = this.stats()?.by_channel ?? {};
    const principal = cssToken('--accent-deep', '#0a4d64');
    const accent = cssToken('--accent', '#167fa4');
    const violet = cssToken('--series-facebook', '#a855f7');
    const canaux = ['dm', 'comment', 'mention'] as const;
    return {
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 96, right: 18, top: 10, bottom: 10 },
      xAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
      },
      yAxis: {
        type: 'category',
        data: canaux.map((code) => CHANNEL_LABELS[code]),
        inverse: true,
        axisLine: { show: false },
        axisTick: { show: false },
      },
      series: [
        {
          name: 'Conversations',
          type: 'bar',
          barMaxWidth: 26,
          data: canaux.map((code, i) => ({
            value: par[code] ?? 0,
            itemStyle: { color: [principal, accent, violet][i], borderRadius: [0, 6, 6, 0] },
          })),
        },
      ],
    };
  });

  constructor() {
    void this.loadStats();
    void this.loadHistory();
    const horloge = setInterval(() => this.now.set(Date.now()), 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(horloge));
  }

  private demandeStats = 0;
  private demandeHistorique = 0;

  protected async loadStats(): Promise<void> {
    const demande = ++this.demandeStats;
    this.loading.set(true);
    try {
      const stats = await this.api.analytics(this.start(), this.end());
      if (demande !== this.demandeStats) return;
      this.stats.set(stats);
      this.error.set(null);
      this.refreshedAt.set(Date.now());
    } catch (erreur) {
      if (demande === this.demandeStats) this.error.set(toApiError(erreur).message);
    } finally {
      if (demande === this.demandeStats) this.loading.set(false);
    }
  }

  protected async loadHistory(): Promise<void> {
    const demande = ++this.demandeHistorique;
    try {
      const page = await this.api.history(this.historyPage(), this.historySize());
      if (demande !== this.demandeHistorique) return;
      this.history.set(page);
      this.historyError.set(null);
      // La dernière page a pu disparaître : revenir à la nouvelle dernière.
      const derniere = Math.max(1, Math.ceil(page.total / page.size));
      if (this.historyPage() > derniere) {
        this.historyPage.set(derniere);
        await this.loadHistory();
      }
    } catch (erreur) {
      if (demande === this.demandeHistorique) this.historyError.set(toApiError(erreur).message);
    }
  }

  protected refresh(): void {
    this.spinning.set(true);
    setTimeout(() => this.spinning.set(false), 600);
    this.tick.update((n) => n + 1);
    void this.loadStats();
    void this.loadHistory();
  }

  protected changeStart(value: string): void {
    if (!value) return;
    this.start.set(value);
    // Une fin avant le début n'a pas de sens : elle suit le début.
    if (value > this.end()) this.end.set(value);
    void this.loadStats();
  }

  protected changeEnd(value: string): void {
    if (!value) return;
    this.end.set(value);
    if (value < this.start()) this.start.set(value);
    void this.loadStats();
  }

  protected changeSize(value: string): void {
    this.historySize.set(Number(value) || 5);
    this.historyPage.set(1);
    void this.loadHistory();
  }

  protected goTo(page: number): void {
    this.historyPage.set(Math.min(Math.max(1, page), this.historyPages()));
    void this.loadHistory();
  }

  protected delay(minutes: number | null): string {
    return durationLabel(minutes);
  }

  protected compact(n: number): string {
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)} M`;
    if (n >= 1_000) return `${(n / 1_000).toFixed(1)} k`;
    return String(n);
  }

  protected share(code: string): string {
    const par = this.stats()?.by_platform ?? {};
    const total = Object.values(par).reduce((a, b) => a + b, 0);
    return total ? `${Math.round(((par[code] ?? 0) / total) * 100)} %` : '—';
  }
}
