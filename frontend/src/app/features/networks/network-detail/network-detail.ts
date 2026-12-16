import { DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import type { EChartsOption, LineSeriesOption } from 'echarts';

import { toApiError } from '../../../core/api/api-error';
import {
  SocialAccountDto,
  SocialAccountStatisticsDto,
  SocialAccountSyncDto,
  SocialAccountTokenDto,
  SocialAccountsApi,
  SocialPostDto,
  SocialStatisticTypeDto,
} from '../../../core/api/social-accounts.api';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Chart } from '../../../shared/chart/chart';
import { cssToken } from '../../../shared/chart/chart-theme';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

type OngletFiche = 'stats' | 'tokens' | 'syncs' | 'posts';

const LINE_RACE_METRICS: readonly {
  readonly code: 'followers' | 'views' | 'interactions';
  readonly fallbackLabel: string;
  readonly token: string;
  readonly fallbackColor: string;
}[] = [
  { code: 'followers', fallbackLabel: 'Abonnés', token: '--accent', fallbackColor: '#167fa4' },
  { code: 'views', fallbackLabel: 'Vues', token: '--series-facebook', fallbackColor: '#a855f7' },
  {
    code: 'interactions',
    fallbackLabel: 'Interactions',
    token: '--series-youtube',
    fallbackColor: '#e5780b',
  },
];

const NUMBER_FORMAT = new Intl.NumberFormat('fr-FR');

const RESEAUX_CONNUS: ReadonlySet<string> = new Set([
  'facebook',
  'instagram',
  'linkedin',
  'youtube',
  'tiktok',
]);

/**
 * Fiche détaillée d'un compte réseau social (/reseaux/:id).
 *
 * Quatre onglets fidèles au modèle du module 05 :
 * - Statistiques (séries quotidiennes, nature stock / flux)
 * - Autorisations & jetons (historique des délivrances ou héritage parent)
 * - Journal des passages (`social_account_syncs`)
 * - Publications parues (`social_posts`, archivage déclaré)
 */
@Component({
  selector: 'app-network-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DecimalPipe, RouterLink, Topbar, Icon, NetworkLogo, Chart],
  templateUrl: './network-detail.html',
  styleUrl: './network-detail.scss',
})
export class NetworkDetail {
  private readonly api = inject(SocialAccountsApi);
  private readonly session = inject(Session);

  /** Paramètre de route `:id` injecté par `withComponentInputBinding()`. */
  readonly id = input.required<string>();

  protected readonly compte = signal<SocialAccountDto | null>(null);
  protected readonly stats = signal<SocialAccountStatisticsDto | null>(null);
  protected readonly jetons = signal<readonly SocialAccountTokenDto[]>([]);
  protected readonly passages = signal<readonly SocialAccountSyncDto[]>([]);
  protected readonly posts = signal<readonly SocialPostDto[]>([]);

  protected readonly onglet = signal<OngletFiche>('stats');
  protected readonly periode = signal<7 | 30 | 90>(30);
  protected readonly mesureActive = signal<string>('followers');
  protected readonly filtrePassage = signal<string>('all');

  protected readonly chargement = signal(true);
  protected readonly actionEnCours = signal<string | null>(null);
  protected readonly erreur = signal<string | null>(null);
  protected readonly avis = signal<string | null>(null);

  protected readonly peutGerer = computed(() => this.session.has('manage_social_accounts'));

  /** Le serveur sait-il vérifier et relever ce réseau ? */
  protected readonly lectureDisponible = computed(() => {
    const code = this.compte()?.platform_code;
    return code === 'facebook' || code === 'instagram' || code === 'linkedin';
  });

  protected readonly typesMesures = computed<readonly SocialStatisticTypeDto[]>(
    () => this.stats()?.metric_types ?? [],
  );

  protected readonly typeMesureActif = computed<SocialStatisticTypeDto | null>(() => {
    const liste = this.typesMesures();
    return liste.find((m) => m.code === this.mesureActive()) ?? liste[0] ?? null;
  });

  /** Option ECharts Line Race : Évolution Abonnés, Vues et Interactions. */
  protected readonly lineRaceOption = computed<EChartsOption | null>(() => {
    const s = this.stats();
    if (!s) return null;

    const dateSet = new Set<string>();
    for (const metric of LINE_RACE_METRICS) {
      for (const pt of s.series[metric.code] ?? []) {
        dateSet.add(pt.metric_date);
      }
    }
    const dates = [...dateSet].sort((a, b) => a.localeCompare(b));
    if (dates.length === 0) return null;

    const labelsByCode = new Map(s.metric_types.map((m) => [m.code, m.label]));
    const series: LineSeriesOption[] = [];

    for (const metric of LINE_RACE_METRICS) {
      const points = s.series[metric.code] ?? [];
      if (points.length === 0) continue;

      const byDate = new Map(points.map((pt) => [pt.metric_date, pt.value]));
      const color = cssToken(metric.token, metric.fallbackColor);
      const label = labelsByCode.get(metric.code) ?? metric.fallbackLabel;

      series.push({
        name: label,
        type: 'line',
        data: dates.map((d) => byDate.get(d) ?? null),
        showSymbol: dates.length <= 1,
        connectNulls: true,
        smooth: 0.15,
        color,
        lineStyle: { width: 2.5, color },
        itemStyle: { color },
        endLabel: {
          show: true,
          distance: 8,
          color,
          fontWeight: 600,
          fontSize: 12,
          formatter: (params) => {
            const raw = Array.isArray(params.value) ? params.value[1] : params.value;
            const num = typeof raw === 'number' ? raw : Number(raw);
            return Number.isFinite(num)
              ? `${params.seriesName} : ${NUMBER_FORMAT.format(num)}`
              : (params.seriesName ?? '');
          },
        },
        labelLayout: { moveOverlap: 'shiftY' },
        emphasis: { focus: 'series' },
      });
    }

    if (series.length === 0) return null;

    return {
      animationDuration: 2400,
      animationEasing: 'cubicOut',
      tooltip: {
        trigger: 'axis',
        order: 'valueDesc',
      },
      legend: {
        top: 0,
        left: 0,
      },
      grid: {
        left: 48,
        right: 150,
        top: 40,
        bottom: 28,
        containLabel: false,
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: dates.map((d) => this.formaterDateCourte(d)),
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
      },
      series,
    };
  });

  protected readonly jetonActif = computed<SocialAccountTokenDto | null>(
    () => this.jetons().find((t) => t.is_active) ?? null,
  );

  protected readonly passagesFiltres = computed(() => {
    const f = this.filtrePassage();
    if (f === 'all') return this.passages();
    return this.passages().filter((p) => p.sync_kind === f);
  });

  protected readonly filAriane = computed(() => {
    const c = this.compte();
    return ['Mesurer', 'Réseaux & plateformes', c ? c.account_display_name : 'Fiche compte'];
  });

  constructor() {
    effect(() => {
      const brut = this.id();
      const idNum = Number(brut);
      if (Number.isFinite(idNum) && idNum > 0) {
        void this.chargerTout(idNum);
      } else {
        this.chargement.set(false);
        this.erreur.set("Identifiant de compte invalide.");
      }
    });
  }

  protected async chargerTout(idCompte: number): Promise<void> {
    this.chargement.set(true);
    this.erreur.set(null);
    this.avis.set(null);
    try {
      const [compte, stats, jetons, passages, posts] = await Promise.all([
        this.api.get(idCompte),
        this.api.statistics(idCompte, this.periode()),
        this.api.tokens(idCompte),
        this.api.syncs(idCompte),
        this.api.posts(idCompte),
      ]);
      this.compte.set(compte);
      this.stats.set(stats);
      this.jetons.set(jetons);
      this.passages.set(passages);
      this.posts.set(posts);
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    } finally {
      this.chargement.set(false);
    }
  }

  protected async changerPeriode(jours: 7 | 30 | 90): Promise<void> {
    const c = this.compte();
    if (!c || this.periode() === jours) return;
    this.periode.set(jours);
    try {
      const stats = await this.api.statistics(c.id_social_accounts, jours);
      this.stats.set(stats);
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    }
  }

  protected async actualiserStatistiques(): Promise<void> {
    const c = this.compte();
    if (!c || this.actionEnCours() !== null) return;
    this.actionEnCours.set('stats');
    this.erreur.set(null);
    this.avis.set(null);
    try {
      const res = await this.api.syncStatistics(c.id_social_accounts);
      this.compte.set(res.account);
      const [stats, passages] = await Promise.all([
        this.api.statistics(c.id_social_accounts, this.periode()),
        this.api.syncs(c.id_social_accounts),
      ]);
      this.stats.set(stats);
      this.passages.set(passages);
      if (res.ok) {
        this.avis.set(res.message);
      } else {
        this.erreur.set(res.message);
      }
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    } finally {
      this.actionEnCours.set(null);
    }
  }

  protected async verifierCompte(): Promise<void> {
    const c = this.compte();
    if (!c || this.actionEnCours() !== null) return;
    this.actionEnCours.set('verify');
    this.erreur.set(null);
    this.avis.set(null);
    try {
      const res = await this.api.verify(c.id_social_accounts);
      this.compte.set(res.account);
      const [jetons, passages] = await Promise.all([
        this.api.tokens(c.id_social_accounts),
        this.api.syncs(c.id_social_accounts),
      ]);
      this.jetons.set(jetons);
      this.passages.set(passages);
      if (res.verified) {
        this.avis.set(res.message);
      } else {
        this.erreur.set(res.message);
      }
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    } finally {
      this.actionEnCours.set(null);
    }
  }

  protected async importerPosts(): Promise<void> {
    const c = this.compte();
    if (!c || this.actionEnCours() !== null) return;
    this.actionEnCours.set('posts');
    this.erreur.set(null);
    this.avis.set(null);
    try {
      const res = await this.api.syncPosts(c.id_social_accounts);
      this.posts.set(res.posts);
      if (res.ok) {
        this.avis.set(res.message);
      } else {
        this.erreur.set(res.message);
      }
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    } finally {
      this.actionEnCours.set(null);
    }
  }

  protected async declarerPostArchive(post: SocialPostDto): Promise<void> {
    const c = this.compte();
    if (!c || this.actionEnCours() !== null) return;
    this.actionEnCours.set(`archive-${post.id_social_posts}`);
    this.erreur.set(null);
    try {
      const maj = await this.api.archivePost(c.id_social_accounts, post.id_social_posts);
      this.posts.update((liste) =>
        liste.map((p) => (p.id_social_posts === maj.id_social_posts ? maj : p)),
      );
      this.avis.set('Publication déclarée archivée sur le réseau.');
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    } finally {
      this.actionEnCours.set(null);
    }
  }

  protected valeurCarteMesure(type: SocialStatisticTypeDto): number | null {
    const pts = this.stats()?.series[type.code] ?? [];
    if (pts.length === 0) return null;
    if (type.is_summable) {
      return pts.reduce((acc, p) => acc + p.value, 0);
    }
    return pts[pts.length - 1].value;
  }

  protected codeReseau(code: string): SocialNetworkCode {
    return (RESEAUX_CONNUS.has(code) ? code : 'facebook') as SocialNetworkCode;
  }

  protected classeStatut(code: string): string {
    switch (code) {
      case 'active':
        return 'status-published';
      case 'authorization_incomplete':
        return 'status-scheduled';
      case 'to_reconnect':
        return 'status-failed';
      default:
        return 'status-draft';
    }
  }

  protected libelleSortePassage(kind: string): string {
    switch (kind) {
      case 'statistics':
        return 'Statistiques';
      case 'events':
        return 'Événements';
      case 'token_check':
        return 'Vérification jeton';
      case 'posts':
        return 'Import publications';
      default:
        return kind;
    }
  }

  protected libelleIssue(outcome: string | null): string {
    if (!outcome) return 'En cours';
    switch (outcome) {
      case 'succeeded':
        return 'Réussi';
      case 'empty':
        return 'Rien de nouveau';
      case 'failed':
        return 'Échoué';
      default:
        return outcome;
    }
  }

  protected classeIssue(outcome: string | null): string {
    if (!outcome) return 'status-review';
    switch (outcome) {
      case 'succeeded':
        return 'status-published';
      case 'failed':
        return 'status-failed';
      default:
        return 'status-draft';
    }
  }

  protected formaterDateCourte(iso: string | null): string {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
  }

  protected formaterDateHeure(iso: string | null): string {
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
}
