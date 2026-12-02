import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import type { EChartsOption } from 'echarts';

import { toApiError } from '../../../core/api/api-error';
import {
  AiModelDto,
  AiReasoningEffort,
  AiTaskAssignmentDto,
  AiTaskCode,
  AiWorkspaceDto,
  OpenRouterActivityItemDto,
  OpenRouterApi,
  OpenRouterDashboardDto,
  OpenRouterKeyDto,
  OpenRouterOverviewDto,
  OpenRouterProviderSort,
} from '../../../core/api/openrouter.api';
import { Topbar } from '../../../layout/topbar/topbar';
import { Chart } from '../../../shared/chart/chart';
import { Icon } from '../../../shared/icon/icon';
import { Pager } from '../../../shared/pager/pager';

export type V2MainTab = 'dashboard' | 'workspaces' | 'models' | 'keys';
export type ModelsSortColumn = 'name' | 'provider' | 'context' | 'price' | 'status';
export type ActivitySortColumn =
  | 'date'
  | 'workspace'
  | 'model'
  | 'provider'
  | 'requests'
  | 'prompt'
  | 'completion'
  | 'reasoning'
  | 'cost';

const ACTIVITY_PAGE_SIZES = [10, 25, 50, 100] as const;

const CHART_PALETTE = ['#4f46e5', '#10b981', '#f59e0b', '#06b6d4', '#8b5cf6', '#ec4899', '#14b8a6'];

const REASONING_EFFORT_OPTIONS: readonly { readonly value: AiReasoningEffort | ''; readonly label: string }[] = [
  { value: '', label: 'Par défaut du modèle' },
  { value: 'none', label: 'Aucun (none)' },
  { value: 'minimal', label: 'Minimal' },
  { value: 'low', label: 'Faible (low)' },
  { value: 'medium', label: 'Moyen (medium)' },
  { value: 'high', label: 'Élevé (high)' },
  { value: 'xhigh', label: 'Maximum (xhigh)' },
];

@Component({
  selector: 'app-ai-models-v2',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, Topbar, Icon, Chart, Pager],
  templateUrl: './ai-models-v2.html',
  styleUrl: './ai-models-v2.scss',
})
export class AiModelsV2 implements OnInit {
  private readonly api = inject(OpenRouterApi);

  /* ---------- Navigation & états globaux ---------- */
  protected readonly reasoningEffortOptions = REASONING_EFFORT_OPTIONS;
  protected readonly activeTab = signal<V2MainTab>('dashboard');
  protected readonly loading = signal<boolean>(true);
  protected readonly busyAction = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly errorMessage = signal<string | null>(null);

  /* ---------- Données API ---------- */
  protected readonly overview = signal<OpenRouterOverviewDto | null>(null);
  protected readonly dashboard = signal<OpenRouterDashboardDto | null>(null);
  protected readonly keys = signal<readonly OpenRouterKeyDto[]>([]);
  protected readonly workspaces = signal<readonly AiWorkspaceDto[]>([]);
  protected readonly models = signal<readonly AiModelDto[]>([]);
  protected readonly assignments = signal<readonly AiTaskAssignmentDto[]>([]);

  /* ---------- Contrôles Tableau de bord FinOps ---------- */
  protected readonly selectedDashboardWorkspaceId = signal<string>(''); // '' = tous (cumulé)
  protected readonly dashboardLoading = signal<boolean>(false);
  protected readonly trendMode = signal<'cost' | 'tokens'>('cost');
  protected readonly activitySearch = signal<string>('');
  protected readonly activitySortCol = signal<ActivitySortColumn>('date');
  protected readonly activitySortDir = signal<'asc' | 'desc'>('desc');
  protected readonly activityPage = signal<number>(1);
  protected readonly activityPageSize = signal<number>(10);
  protected readonly activityPageSizes = ACTIVITY_PAGE_SIZES;
  protected readonly selectedActivityLog = signal<OpenRouterActivityItemDto | null>(null);

  /* ---------- Formulaires Clés chiffrées ---------- */
  protected readonly mgmtKeyInput = signal<string>('');
  protected readonly mgmtLabelInput = signal<string>('Management API Key DATUM');
  protected readonly showMgmtKey = signal<boolean>(false);

  protected readonly stdKeyInput = signal<string>('');
  protected readonly stdLabelInput = signal<string>('Clé API Standard IAGORA');
  protected readonly showStdKey = signal<boolean>(false);

  /* ---------- Formulaire Workspace (création / édition) ---------- */
  protected readonly showWorkspaceForm = signal<boolean>(false);
  protected readonly editingWorkspaceId = signal<number | null>(null);
  protected readonly wsName = signal<string>('');
  protected readonly wsDescription = signal<string>('');
  protected readonly wsDefaultTextModel = signal<string>('');
  protected readonly wsDefaultImageModel = signal<string>('');
  protected readonly wsProviderSort = signal<OpenRouterProviderSort | ''>('');
  protected readonly wsMonthlyBudget = signal<string>('');

  /* ---------- Filtres, Tri & Pagination Modèles ---------- */
  protected readonly modelSearch = signal<string>('');
  protected readonly modelProviderFilter = signal<string>('all');
  protected readonly modelEnabledOnly = signal<boolean>(false);
  protected readonly modelModalityFilter = signal<'all' | 'vision' | 'image-out'>('all');
  protected readonly modelsSortCol = signal<ModelsSortColumn>('status');
  protected readonly modelsSortDir = signal<'asc' | 'desc'>('desc');
  protected readonly modelsPage = signal<number>(1);
  protected readonly modelsPageSize = signal<number>(25);

  /* ---------- Sélecteurs dérivés ---------- */
  protected readonly activeManagementKey = computed(
    () => this.keys().find((k) => k.key_kind === 'management' && k.is_active) ?? null,
  );

  protected readonly activeStandardKey = computed(
    () => this.keys().find((k) => k.key_kind === 'standard' && k.is_active) ?? null,
  );

  protected readonly enabledModels = computed(() =>
    this.models().filter((m) => m.is_enabled),
  );

  protected readonly providers = computed(() => {
    const set = new Set<string>();
    for (const m of this.models()) {
      set.add(m.provider_slug);
    }
    return Array.from(set).sort();
  });

  protected readonly filteredModels = computed(() => {
    const term = this.modelSearch().trim().toLowerCase();
    const provider = this.modelProviderFilter();
    const enabledOnly = this.modelEnabledOnly();
    const modality = this.modelModalityFilter();
    const sortCol = this.modelsSortCol();
    const sortDir = this.modelsSortDir();

    let list = [...this.models()];
    if (enabledOnly) {
      list = list.filter((m) => m.is_enabled);
    }
    if (provider !== 'all') {
      list = list.filter((m) => m.provider_slug === provider);
    }
    if (modality === 'vision') {
      list = list.filter((m) => m.input_modalities.includes('image'));
    } else if (modality === 'image-out') {
      list = list.filter((m) => m.output_modalities.includes('image'));
    }
    if (term) {
      list = list.filter(
        (m) =>
          m.name.toLowerCase().includes(term) ||
          m.openrouter_model_id.toLowerCase().includes(term) ||
          m.provider_slug.toLowerCase().includes(term) ||
          (m.description?.toLowerCase().includes(term) ?? false),
      );
    }

    const mult = sortDir === 'asc' ? 1 : -1;
    list.sort((a, b) => {
      switch (sortCol) {
        case 'provider':
          return (
            a.provider_slug.localeCompare(b.provider_slug) * mult ||
            a.name.localeCompare(b.name)
          );
        case 'context':
          return ((a.context_length ?? 0) - (b.context_length ?? 0)) * mult;
        case 'price': {
          const pa = Number(a.pricing_prompt ?? 0);
          const pb = Number(b.pricing_prompt ?? 0);
          return ((Number.isNaN(pa) ? 0 : pa) - (Number.isNaN(pb) ? 0 : pb)) * mult;
        }
        case 'status':
          return (Number(a.is_enabled) - Number(b.is_enabled)) * mult || a.name.localeCompare(b.name);
        case 'name':
        default:
          return a.name.localeCompare(b.name) * mult;
      }
    });
    return list;
  });

  protected readonly modelsTotalPages = computed(() =>
    Math.max(1, Math.ceil(this.filteredModels().length / this.modelsPageSize())),
  );

  protected readonly displayedModels = computed(() => {
    const page = Math.min(this.modelsPage(), this.modelsTotalPages());
    const size = this.modelsPageSize();
    const start = (page - 1) * size;
    return this.filteredModels().slice(start, start + size);
  });

  protected toggleModelsSort(col: ModelsSortColumn): void {
    if (this.modelsSortCol() === col) {
      this.modelsSortDir.update((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      this.modelsSortCol.set(col);
      this.modelsSortDir.set(col === 'status' || col === 'context' ? 'desc' : 'asc');
    }
    this.modelsPage.set(1);
  }

  protected modelsSortIcon(col: ModelsSortColumn): string {
    if (this.modelsSortCol() !== col) return '↕';
    return this.modelsSortDir() === 'asc' ? '↑' : '↓';
  }

  /* ---------- Métriques FinOps calculées ---------- */
  protected readonly creditsRemainingPct = computed(() => {
    const c = this.dashboard()?.credits;
    if (!c?.available || !c.total_credits || c.total_credits <= 0 || c.remaining_credits === null) {
      return null;
    }
    return Math.max(0, Math.min(100, (c.remaining_credits / c.total_credits) * 100));
  });

  protected readonly totalTokens = computed(() => {
    const d = this.dashboard();
    if (!d) return 0;
    return d.total_prompt_tokens + d.total_completion_tokens;
  });

  protected readonly reasoningSharePct = computed(() => {
    const d = this.dashboard();
    if (!d || d.total_completion_tokens <= 0) return 0;
    return (d.total_reasoning_tokens / d.total_completion_tokens) * 100;
  });

  protected readonly totalMonthlyWorkspacesBudget = computed(() => {
    const scopeId = this.selectedDashboardWorkspaceId();
    const list = scopeId
      ? this.workspaces().filter((ws) => ws.openrouter_workspace_id === scopeId)
      : this.workspaces();
    return list.reduce((sum, ws) => sum + (ws.monthly_budget_usd ?? 0), 0);
  });

  protected readonly showWorkspaceDoughnut = computed(() => {
    const d = this.dashboard();
    return !this.selectedDashboardWorkspaceId() && (d?.by_workspace.length ?? 0) > 0;
  });

  protected readonly filteredActivity = computed(() => {
    const term = this.activitySearch().trim().toLowerCase();
    const sortCol = this.activitySortCol();
    const sortDir = this.activitySortDir();
    let list = [...(this.dashboard()?.activity ?? [])];
    if (term) {
      list = list.filter(
        (a) =>
          a.model.toLowerCase().includes(term) ||
          a.date.toLowerCase().includes(term) ||
          (a.provider_name?.toLowerCase().includes(term) ?? false) ||
          (a.workspace_name?.toLowerCase().includes(term) ?? false),
      );
    }

    const mult = sortDir === 'asc' ? 1 : -1;
    list.sort((a, b) => {
      switch (sortCol) {
        case 'workspace':
          return (
            (a.workspace_name || 'Global').localeCompare(b.workspace_name || 'Global', 'fr', {
              sensitivity: 'base',
            }) * mult || b.date.localeCompare(a.date)
          );
        case 'model':
          return a.model.localeCompare(b.model, 'fr', { sensitivity: 'base' }) * mult;
        case 'provider':
          return (
            (a.provider_name || '').localeCompare(b.provider_name || '', 'fr', {
              sensitivity: 'base',
            }) * mult || a.model.localeCompare(b.model)
          );
        case 'requests':
          return (a.requests - b.requests) * mult;
        case 'prompt':
          return (a.prompt_tokens - b.prompt_tokens) * mult;
        case 'completion':
          return (a.completion_tokens - b.completion_tokens) * mult;
        case 'reasoning':
          return (a.reasoning_tokens - b.reasoning_tokens) * mult;
        case 'cost':
          return (a.usage_usd - b.usage_usd) * mult;
        case 'date':
        default:
          return a.date.localeCompare(b.date) * mult || b.usage_usd - a.usage_usd;
      }
    });
    return list;
  });

  protected readonly activityTotalPages = computed(() =>
    Math.max(1, Math.ceil(this.filteredActivity().length / this.activityPageSize())),
  );

  protected readonly activityCurrentPage = computed(() =>
    Math.min(this.activityPage(), this.activityTotalPages()),
  );

  protected readonly displayedActivity = computed(() => {
    const page = this.activityCurrentPage();
    const size = this.activityPageSize();
    const start = (page - 1) * size;
    return this.filteredActivity().slice(start, start + size);
  });

  protected onActivitySearch(value: string): void {
    this.activitySearch.set(value);
    this.activityPage.set(1);
  }

  protected toggleActivitySort(col: ActivitySortColumn): void {
    if (this.activitySortCol() === col) {
      this.activitySortDir.update((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      this.activitySortCol.set(col);
      const isText = col === 'workspace' || col === 'model' || col === 'provider';
      this.activitySortDir.set(isText ? 'asc' : 'desc');
    }
    this.activityPage.set(1);
  }

  protected activitySortIcon(col: ActivitySortColumn): string {
    if (this.activitySortCol() !== col) return '↕';
    return this.activitySortDir() === 'asc' ? '↑' : '↓';
  }

  protected setActivityPage(page: number): void {
    this.activityPage.set(Math.max(1, Math.min(page, this.activityTotalPages())));
  }

  protected setActivityPageSize(size: number): void {
    this.activityPageSize.set(size);
    this.activityPage.set(1);
  }

  protected readonly selectedActivityJson = computed(() => {
    const log = this.selectedActivityLog();
    if (!log) return '';
    return JSON.stringify(
      {
        date: log.date,
        workspace_id: log.workspace_id,
        workspace_name: log.workspace_name,
        model: log.model,
        provider_name: log.provider_name,
        requests: log.requests,
        usage: {
          prompt_tokens: log.prompt_tokens,
          completion_tokens: log.completion_tokens,
          total_tokens: log.prompt_tokens + log.completion_tokens,
          completion_tokens_details: {
            reasoning_tokens: log.reasoning_tokens,
          },
          cost_usd: log.usage_usd,
        },
      },
      null,
      2,
    );
  });

  /* ---------- Options ECharts (4 graphiques FinOps) ---------- */

  protected readonly dailyTrendOption = computed<EChartsOption>(() => {
    const series = this.dashboard()?.daily_series ?? [];
    const isCost = this.trendMode() === 'cost';
    const labels = series.map((p) => p.date);
    const values = series.map((p) => (isCost ? Number(p.cost_usd.toFixed(5)) : p.tokens));
    const color = isCost ? '#4f46e5' : '#10b981';

    return {
      tooltip: {
        trigger: 'axis',
        valueFormatter: (val) =>
          isCost
            ? `$${Number(val ?? 0).toFixed(5)}`
            : `${Math.round(Number(val ?? 0)).toLocaleString('fr-FR')} tok.`,
      },
      grid: { left: 54, right: 18, top: 18, bottom: 28 },
      xAxis: {
        type: 'category',
        data: labels,
        boundaryGap: false,
        axisLine: { show: false },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
        axisLabel: {
          formatter: (v: number) => (isCost ? `$${v.toFixed(2)}` : this.formatCompact(v)),
        },
      },
      series: [
        {
          name: isCost ? 'Coût ($)' : 'Tokens',
          type: 'line',
          smooth: true,
          symbolSize: 6,
          data: values,
          itemStyle: { color },
          lineStyle: { width: 2.5, color },
          areaStyle: {
            color: isCost ? 'rgba(79, 70, 229, 0.12)' : 'rgba(16, 185, 129, 0.14)',
          },
        },
      ],
    };
  });

  protected readonly modelShareDoughnutOption = computed<EChartsOption>(() => {
    const d = this.dashboard();
    const useWorkspaces = this.showWorkspaceDoughnut();
    const data = useWorkspaces
      ? (d?.by_workspace ?? []).slice(0, 6).map((w, i) => ({
          name: w.workspace_name,
          value: Number(w.cost_usd.toFixed(6)),
          itemStyle: { color: CHART_PALETTE[i % CHART_PALETTE.length] },
        }))
      : (d?.by_model ?? []).slice(0, 6).map((m, i) => ({
          name: m.model,
          value: Number(m.cost_usd.toFixed(6)),
          itemStyle: { color: CHART_PALETTE[i % CHART_PALETTE.length] },
        }));

    return {
      tooltip: {
        trigger: 'item',
        formatter: (params: unknown) => {
          const p = params as { name?: string; value?: number; percent?: number };
          return `${p.name ?? ''}<br/><b>$${Number(p.value ?? 0).toFixed(5)}</b> (${p.percent ?? 0}%)`;
        },
      },
      series: [
        {
          name: useWorkspaces ? 'Coût par workspace' : 'Coût par modèle',
          type: 'pie',
          radius: ['55%', '82%'],
          avoidLabelOverlap: true,
          label: { show: false },
          itemStyle: { borderColor: '#ffffff', borderWidth: 2 },
          data,
        },
      ],
    };
  });

  protected readonly topModelsBarOption = computed<EChartsOption>(() => {
    const models = (this.dashboard()?.by_model ?? []).slice(0, 6);
    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        valueFormatter: (val) => `$${Number(val ?? 0).toFixed(5)}`,
      },
      grid: { left: 54, right: 16, top: 16, bottom: 48 },
      xAxis: {
        type: 'category',
        data: models.map((m) => m.model.split('/').pop() ?? m.model),
        axisLabel: { rotate: 16, fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
        axisLabel: { formatter: (v: number) => `$${v.toFixed(3)}` },
      },
      series: [
        {
          name: 'Dépense ($)',
          type: 'bar',
          barMaxWidth: 38,
          data: models.map((m, i) => ({
            value: Number(m.cost_usd.toFixed(6)),
            itemStyle: { color: CHART_PALETTE[i % CHART_PALETTE.length], borderRadius: [6, 6, 0, 0] },
          })),
        },
      ],
    };
  });

  protected readonly tokenBreakdownOption = computed<EChartsOption>(() => {
    const d = this.dashboard();
    const prompt = d?.total_prompt_tokens ?? 0;
    const reasoning = d?.total_reasoning_tokens ?? 0;
    const visibleComp = Math.max(0, (d?.total_completion_tokens ?? 0) - reasoning);

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        valueFormatter: (val) => `${Math.round(Number(val ?? 0)).toLocaleString('fr-FR')} tok.`,
      },
      grid: { left: 125, right: 20, top: 16, bottom: 26 },
      xAxis: {
        type: 'value',
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
        axisLabel: { formatter: (v: number) => this.formatCompact(v) },
      },
      yAxis: {
        type: 'category',
        data: ['Prompt (Entrée)', 'Completion visible', 'Reasoning tokens'],
      },
      series: [
        {
          name: 'Tokens',
          type: 'bar',
          barMaxWidth: 26,
          data: [
            { value: prompt, itemStyle: { color: '#6366f1', borderRadius: [0, 6, 6, 0] } },
            { value: visibleComp, itemStyle: { color: '#10b981', borderRadius: [0, 6, 6, 0] } },
            { value: reasoning, itemStyle: { color: '#f59e0b', borderRadius: [0, 6, 6, 0] } },
          ],
        },
      ],
    };
  });

  protected readonly topModelsLegend = computed(() => {
    const d = this.dashboard();
    if (this.showWorkspaceDoughnut()) {
      const wsList = (d?.by_workspace ?? []).slice(0, 6);
      const total = wsList.reduce((s, w) => s + w.cost_usd, 0) || 1;
      return wsList.map((w, i) => ({
        label: w.workspace_name,
        costUsd: w.cost_usd,
        pct: ((w.cost_usd / total) * 100).toFixed(1),
        color: CHART_PALETTE[i % CHART_PALETTE.length],
      }));
    }
    const models = (d?.by_model ?? []).slice(0, 6);
    const total = models.reduce((s, m) => s + m.cost_usd, 0) || 1;
    return models.map((m, i) => ({
      label: m.model,
      costUsd: m.cost_usd,
      pct: ((m.cost_usd / total) * 100).toFixed(1),
      color: CHART_PALETTE[i % CHART_PALETTE.length],
    }));
  });

  ngOnInit(): void {
    void this.loadAll();
  }

  protected setTab(tab: V2MainTab): void {
    this.activeTab.set(tab);
    this.errorMessage.set(null);
  }

  protected async onDashboardWorkspaceChange(workspaceId: string): Promise<void> {
    this.selectedDashboardWorkspaceId.set(workspaceId);
    this.activityPage.set(1);
    this.dashboardLoading.set(true);
    this.errorMessage.set(null);
    try {
      const dashboard = await this.api.dashboard(workspaceId || null);
      this.dashboard.set(dashboard);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.dashboardLoading.set(false);
    }
  }

  protected async loadAll(): Promise<void> {
    this.loading.set(true);
    this.errorMessage.set(null);
    const scopeWs = this.selectedDashboardWorkspaceId() || null;
    try {
      const [overview, dashboard, keys, workspaces, models, assignments] = await Promise.all([
        this.api.overview(),
        this.api.dashboard(scopeWs),
        this.api.listKeys(),
        this.api.listWorkspaces(),
        this.api.listModels(),
        this.api.listAssignments(),
      ]);
      this.overview.set(overview);
      this.dashboard.set(dashboard);
      this.keys.set(keys);
      this.workspaces.set(workspaces);
      this.models.set(models);
      this.assignments.set(assignments);

      // Si aucune clé Management n'est encore configurée, guider vers l'onglet Clés
      if (!overview.management_key && !overview.standard_key) {
        this.activeTab.set('keys');
      }
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.loading.set(false);
    }
  }

  /* =========================================================================
     1. Clés API OpenRouter chiffrées
     ========================================================================= */

  protected async saveKey(kind: 'management' | 'standard'): Promise<void> {
    const rawKey = (kind === 'management' ? this.mgmtKeyInput() : this.stdKeyInput()).trim();
    const label = (kind === 'management' ? this.mgmtLabelInput() : this.stdLabelInput()).trim();

    if (rawKey.length < 8) {
      this.errorMessage.set('Veuillez coller une clé OpenRouter valide (au moins 8 caractères).');
      return;
    }

    this.busyAction.set(`save-${kind}`);
    this.errorMessage.set(null);
    try {
      const res = await this.api.saveKey({
        key_kind: kind,
        api_key: rawKey,
        label: label || null,
        verify_immediately: true,
      });

      if (kind === 'management') {
        this.mgmtKeyInput.set('');
        this.showMgmtKey.set(false);
      } else {
        this.stdKeyInput.set('');
        this.showStdKey.set(false);
      }

      await this.refreshKeysAndDashboard();
      if (res.verified) {
        this.flashNotice(`Clé chiffrée enregistrée et vérifiée : ${res.message}`);
      } else {
        this.flashNotice(`Clé chiffrée enregistrée en base. Vérification OpenRouter : ${res.message}`);
      }
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async verifyKey(key: OpenRouterKeyDto): Promise<void> {
    this.busyAction.set(`verify-${key.id_openrouter_api_keys}`);
    this.errorMessage.set(null);
    try {
      const res = await this.api.verifyKey(key.id_openrouter_api_keys);
      await this.refreshKeysAndDashboard();
      if (res.verified) {
        this.flashNotice(res.message);
      } else {
        this.errorMessage.set(res.message);
      }
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async revokeKey(key: OpenRouterKeyDto): Promise<void> {
    this.busyAction.set(`revoke-${key.id_openrouter_api_keys}`);
    this.errorMessage.set(null);
    try {
      await this.api.revokeKey(key.id_openrouter_api_keys);
      await this.refreshKeysAndDashboard();
      this.flashNotice(`Clé ${key.key_masked} révoquée.`);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  private async refreshKeysAndDashboard(): Promise<void> {
    const scopeWs = this.selectedDashboardWorkspaceId() || null;
    const [overview, dashboard, keys] = await Promise.all([
      this.api.overview(),
      this.api.dashboard(scopeWs),
      this.api.listKeys(),
    ]);
    this.overview.set(overview);
    this.dashboard.set(dashboard);
    this.keys.set(keys);
  }

  /* =========================================================================
     2. Workspaces OpenRouter
     ========================================================================= */

  protected async syncWorkspaces(): Promise<void> {
    this.busyAction.set('sync-workspaces');
    this.errorMessage.set(null);
    try {
      const res = await this.api.syncWorkspaces();
      this.workspaces.set(res.workspaces);
      this.overview.set(await this.api.overview());
      this.flashNotice(res.message);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected openCreateWorkspace(): void {
    this.editingWorkspaceId.set(null);
    this.wsName.set('');
    this.wsDescription.set('');
    this.wsDefaultTextModel.set('');
    this.wsDefaultImageModel.set('');
    this.wsProviderSort.set('');
    this.wsMonthlyBudget.set('');
    this.showWorkspaceForm.set(true);
    this.errorMessage.set(null);
  }

  protected openEditWorkspace(ws: AiWorkspaceDto): void {
    this.editingWorkspaceId.set(ws.id_ai_workspaces);
    this.wsName.set(ws.name);
    this.wsDescription.set(ws.description ?? '');
    this.wsDefaultTextModel.set(ws.default_text_model ?? '');
    this.wsDefaultImageModel.set(ws.default_image_model ?? '');
    this.wsProviderSort.set((ws.default_provider_sort as OpenRouterProviderSort | null) ?? '');
    this.wsMonthlyBudget.set(ws.monthly_budget_usd !== null ? String(ws.monthly_budget_usd) : '');
    this.showWorkspaceForm.set(true);
    this.errorMessage.set(null);
  }

  protected cancelWorkspaceForm(): void {
    this.showWorkspaceForm.set(false);
    this.editingWorkspaceId.set(null);
  }

  protected async submitWorkspaceForm(): Promise<void> {
    const name = this.wsName().trim();
    if (!name) {
      this.errorMessage.set('Le nom du workspace est obligatoire.');
      return;
    }

    const budgetRaw = this.wsMonthlyBudget().trim();
    const budget = budgetRaw !== '' && !Number.isNaN(Number(budgetRaw)) ? Number(budgetRaw) : null;
    const sortVal = this.wsProviderSort();

    this.busyAction.set('save-workspace');
    this.errorMessage.set(null);
    try {
      const editId = this.editingWorkspaceId();
      if (editId === null) {
        await this.api.createWorkspace({
          name,
          description: this.wsDescription().trim() || null,
          default_text_model: this.wsDefaultTextModel().trim() || null,
          default_image_model: this.wsDefaultImageModel().trim() || null,
          default_provider_sort: sortVal || null,
          monthly_budget_usd: budget,
        });
        this.flashNotice(`Workspace « ${name} » créé sur OpenRouter et enregistré.`);
      } else {
        await this.api.updateWorkspace(editId, {
          name,
          description: this.wsDescription().trim() || null,
          default_text_model: this.wsDefaultTextModel().trim() || null,
          default_image_model: this.wsDefaultImageModel().trim() || null,
          default_provider_sort: sortVal || null,
          monthly_budget_usd: budget,
        });
        this.flashNotice(`Workspace « ${name} » mis à jour.`);
      }

      this.showWorkspaceForm.set(false);
      this.editingWorkspaceId.set(null);
      const [workspaces, overview] = await Promise.all([
        this.api.listWorkspaces(),
        this.api.overview(),
      ]);
      this.workspaces.set(workspaces);
      this.overview.set(overview);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async selectWorkspace(ws: AiWorkspaceDto): Promise<void> {
    this.busyAction.set(`select-ws-${ws.id_ai_workspaces}`);
    this.errorMessage.set(null);
    try {
      await this.api.updateWorkspace(ws.id_ai_workspaces, { is_selected: true });
      const [workspaces, overview] = await Promise.all([
        this.api.listWorkspaces(),
        this.api.overview(),
      ]);
      this.workspaces.set(workspaces);
      this.overview.set(overview);
      this.flashNotice(`Workspace actif IAGORA défini sur « ${ws.name} ».`);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async deleteWorkspace(ws: AiWorkspaceDto): Promise<void> {
    this.busyAction.set(`delete-ws-${ws.id_ai_workspaces}`);
    this.errorMessage.set(null);
    try {
      await this.api.deleteWorkspace(ws.id_ai_workspaces);
      const [workspaces, overview] = await Promise.all([
        this.api.listWorkspaces(),
        this.api.overview(),
      ]);
      this.workspaces.set(workspaces);
      this.overview.set(overview);
      this.flashNotice(`Workspace « ${ws.name} » supprimé.`);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  /* =========================================================================
     3. Modèles IA & Affectations
     ========================================================================= */

  protected async syncModels(): Promise<void> {
    this.busyAction.set('sync-models');
    this.errorMessage.set(null);
    try {
      const res = await this.api.syncModels();
      const [models, overview] = await Promise.all([
        this.api.listModels(),
        this.api.overview(),
      ]);
      this.models.set(models);
      this.overview.set(overview);
      this.flashNotice(res.message);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async toggleModel(model: AiModelDto): Promise<void> {
    this.busyAction.set(`toggle-model-${model.id_ai_models}`);
    this.errorMessage.set(null);
    try {
      const updated = await this.api.toggleModel(model.id_ai_models, !model.is_enabled);
      this.models.update((list) =>
        list.map((m) => (m.id_ai_models === updated.id_ai_models ? updated : m)),
      );
      this.overview.set(await this.api.overview());
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async onAssignmentChange(
    assignment: AiTaskAssignmentDto,
    modelIdRaw: string,
  ): Promise<void> {
    const idModel = modelIdRaw ? Number(modelIdRaw) : null;
    this.busyAction.set(`assign-${assignment.task_code}`);
    this.errorMessage.set(null);
    try {
      const updated = await this.api.updateAssignment(assignment.task_code as AiTaskCode, {
        id_ai_models: idModel,
        id_ai_workspaces: assignment.id_ai_workspaces,
        reasoning_effort: assignment.reasoning_effort,
      });
      this.assignments.update((list) =>
        list.map((a) => (a.task_code === updated.task_code ? updated : a)),
      );
      this.flashNotice(
        updated.model_name
          ? `Modèle « ${updated.model_name} » affecté à ${updated.task_label}.`
          : `Affectation retirée pour ${updated.task_label}.`,
      );
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async onReasoningEffortChange(
    assignment: AiTaskAssignmentDto,
    effortRaw: string,
  ): Promise<void> {
    const effort = (effortRaw || null) as AiReasoningEffort | null;
    this.busyAction.set(`assign-${assignment.task_code}`);
    this.errorMessage.set(null);
    try {
      const updated = await this.api.updateAssignment(assignment.task_code as AiTaskCode, {
        id_ai_models: assignment.id_ai_models,
        id_ai_workspaces: assignment.id_ai_workspaces,
        reasoning_effort: effort,
      });
      this.assignments.update((list) =>
        list.map((a) => (a.task_code === updated.task_code ? updated : a)),
      );
      const label =
        REASONING_EFFORT_OPTIONS.find((o) => o.value === (updated.reasoning_effort ?? ''))?.label ??
        'Par défaut';
      this.flashNotice(`Effort de raisonnement pour ${updated.task_label} : ${label}.`);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected formatReasoningEffort(effort: AiReasoningEffort | null): string {
    if (!effort) return 'Défaut';
    return REASONING_EFFORT_OPTIONS.find((o) => o.value === effort)?.label ?? effort;
  }

  /* ---------- Formatters ---------- */

  protected formatUsd(value: number | null | undefined): string {
    if (value === null || value === undefined) return '—';
    return value.toFixed(2).replace('.', ',') + ' $';
  }

  protected formatUsdPrecise(value: number | null | undefined): string {
    if (value === null || value === undefined) return '—';
    const digits = value > 0 && value < 1 ? 5 : 2;
    return value.toFixed(digits).replace('.', ',') + ' $';
  }

  protected formatCompact(n: number): string {
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2).replace('.', ',')} M`;
    if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace('.', ',')} k`;
    return Math.round(n).toLocaleString('fr-FR');
  }

  protected formatPricePerMillion(rawPerToken: string | null): string {
    if (!rawPerToken) return '—';
    const num = Number(rawPerToken);
    if (Number.isNaN(num)) return rawPerToken;
    if (num === 0) return 'Gratuit';
    const perM = num * 1_000_000;
    return `${perM.toFixed(2).replace('.', ',')} $/M`;
  }

  protected formatContext(tokens: number | null): string {
    if (!tokens) return '—';
    if (tokens >= 1_000_000) return `${(tokens / 1_000_000).toFixed(1).replace('.', ',')} M`;
    if (tokens >= 1_000) return `${Math.round(tokens / 1_000)} k`;
    return String(tokens);
  }

  protected formatDate(iso: string | null): string {
    if (!iso) return 'Jamais';
    const d = new Date(iso);
    return Number.isNaN(d.getTime())
      ? iso
      : d.toLocaleString('fr-FR', {
          day: '2-digit',
          month: '2-digit',
          year: 'numeric',
          hour: '2-digit',
          minute: '2-digit',
        });
  }

  private flashNotice(msg: string): void {
    this.notice.set(msg);
    setTimeout(() => {
      if (this.notice() === msg) this.notice.set(null);
    }, 5000);
  }
}
