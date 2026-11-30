import type { EChartsOption } from 'echarts';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';

import { toApiError } from '../../../core/api/api-error';
import {
  AnalyticsModelOptionDto,
  ConversationDto,
  ConversationHistoryItemDto,
  ConversationStatus,
  InboxCountsDto,
  MessageChannel,
  MessagePlatform,
  MessagesAnalyticsDto,
  MessagesApi,
} from '../../../core/api/messages.api';
import { Topbar } from '../../../layout/topbar/topbar';
import { Chart } from '../../../shared/chart/chart';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

type ActiveView = 'inbox' | 'analytics';
type ToastTone = 'info' | 'success' | 'error' | 'webhook';

interface ToastItem {
  readonly id: number;
  readonly message: string;
  readonly tone: ToastTone;
}

export interface WindowStatusView {
  readonly state: 'active' | 'warning' | 'expired';
  readonly remainingMs: number;
  readonly label: string;
  readonly shortLabel: string;
  readonly formatted: string;
  readonly percent: number;
}

const HOUR_MS = 3_600_000;

const DEFAULT_COUNTS: InboxCountsDto = {
  total: 0,
  pending: 0,
  replied: 0,
  dm: 0,
  comment: 0,
  mention: 0,
  instagram: 0,
  facebook: 0,
};

const DEFAULT_MODEL_OPTIONS: readonly AnalyticsModelOptionDto[] = [
  { model_id: 'gemini-2.5-flash', label: 'gemini-2.5-flash', rate_per_million: 0.15 },
  { model_id: 'gemini-4-hydrogen', label: 'gemini-4-hydrogen', rate_per_million: 0.4 },
  { model_id: 'claude-sonnet-4.6', label: 'claude-sonnet-4.6', rate_per_million: 3.0 },
  { model_id: 'gpt-5.2', label: 'gpt-5.2', rate_per_million: 2.5 },
];

/**
 * Messagerie unifiée & Réponse assistée (Module 12 — IAGORA).
 *
 * Deux vues reliées à l'API `/api/v1/messages` :
 * 1. Boîte de réception (4 colonnes) : Filtres combinés, file regroupée E-01,
 *    fil de discussion + compteur fenêtre Meta E-03, Assistant IA à la demande E-02.
 * 2. Statistiques & Analyse : KPIs omnicanaux, coûts IA par modèle, 3 graphiques
 *    ECharts, et historique paginé des conversations.
 */
@Component({
  selector: 'app-unified-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, Topbar, Icon, NetworkLogo, Chart],
  templateUrl: './unified-inbox.html',
  styleUrl: './unified-inbox.scss',
})
export class UnifiedInbox implements OnInit {
  private readonly api = inject(MessagesApi);
  private readonly destroyRef = inject(DestroyRef);

  private readonly replyTextareaRef = viewChild<ElementRef<HTMLTextAreaElement>>('replyTextarea');
  private readonly chatMessagesRef = viewChild<ElementRef<HTMLDivElement>>('chatMessages');

  /* ---------- Navigation & horloge temps réel ---------- */
  protected readonly activeView = signal<ActiveView>('inbox');
  protected readonly nowMs = signal<number>(Date.now());
  protected readonly lastRefreshedAt = signal<number>(Date.now());
  protected readonly isSyncing = signal<boolean>(false);
  protected readonly isSimulating = signal<boolean>(false);
  protected readonly isLoadingInbox = signal<boolean>(false);
  protected readonly inboxError = signal<string | null>(null);

  /* ---------- Filtres Boîte de réception ---------- */
  protected readonly statusFilter = signal<'all' | ConversationStatus>('all');
  protected readonly channelFilter = signal<'all' | MessageChannel>('all');
  protected readonly platformFilter = signal<'all' | MessagePlatform>('all');
  protected readonly searchQuery = signal<string>('');

  protected readonly hasActiveFilter = computed(
    () =>
      this.statusFilter() !== 'all' ||
      this.channelFilter() !== 'all' ||
      this.platformFilter() !== 'all' ||
      this.searchQuery().trim().length > 0,
  );

  /* ---------- Données Boîte de réception ---------- */
  protected readonly conversations = signal<readonly ConversationDto[]>([]);
  protected readonly counts = signal<InboxCountsDto>(DEFAULT_COUNTS);
  protected readonly selectedConvId = signal<number | null>(null);

  /** Brouillons de l'éditeur par conversation (conservés lors du changement de fil). */
  protected readonly composerDrafts = signal<Readonly<Record<number, string>>>({});
  /** Progression asynchrone (0-100) des générations IA en cours par conversation. */
  protected readonly generatingProgress = signal<Readonly<Record<number, number>>>({});
  protected readonly isSendingReply = signal<boolean>(false);

  /* ---------- Modèle IA & Analytics ---------- */
  protected readonly selectedModelId = signal<string>('gemini-2.5-flash');
  protected readonly dateStart = signal<string>(this.formatIsoDateOffset(-29));
  protected readonly dateEnd = signal<string>(this.formatIsoDateOffset(0));
  protected readonly analytics = signal<MessagesAnalyticsDto | null>(null);
  protected readonly isLoadingAnalytics = signal<boolean>(false);

  /* ---------- Historique paginé ---------- */
  protected readonly historyItems = signal<readonly ConversationHistoryItemDto[]>([]);
  protected readonly historyTotal = signal<number>(0);
  protected readonly historyPage = signal<number>(1);
  protected readonly historyPageSize = signal<number>(5);
  protected readonly historyPages = signal<number>(1);
  protected readonly isLoadingHistory = signal<boolean>(false);

  /* ---------- Toasts ---------- */
  protected readonly toasts = signal<readonly ToastItem[]>([]);
  private nextToastId = 1;

  /* ---------- Sélections & calculs dérivés ---------- */
  protected readonly filteredConversations = computed<readonly ConversationDto[]>(() => {
    const status = this.statusFilter();
    const channel = this.channelFilter();
    const platform = this.platformFilter();
    const q = this.searchQuery().trim().toLowerCase();

    return this.conversations().filter((conv) => {
      if (status !== 'all' && conv.status !== status) return false;
      if (channel !== 'all' && conv.channel !== channel) return false;
      if (platform !== 'all' && conv.platform !== platform) return false;
      if (q) {
        const inName = conv.contact_name.toLowerCase().includes(q);
        const inHandle = (conv.contact_handle ?? '').toLowerCase().includes(q);
        const inMsg = conv.messages.some((m) => m.body.toLowerCase().includes(q));
        if (!inName && !inHandle && !inMsg) return false;
      }
      return true;
    });
  });

  protected readonly selectedConversation = computed<ConversationDto | null>(() => {
    const id = this.selectedConvId();
    const list = this.conversations();
    if (list.length === 0) return null;
    if (id !== null) {
      const found = list.find((c) => c.id_message_conversations === id);
      if (found) return found;
    }
    const visible = this.filteredConversations();
    return visible[0] ?? list[0] ?? null;
  });

  protected readonly currentComposerDraft = computed<string>(() => {
    const conv = this.selectedConversation();
    if (!conv) return '';
    return this.composerDrafts()[conv.id_message_conversations] ?? '';
  });

  protected readonly syncElapsedLabel = computed<string>(() => {
    const diffMs = Math.max(0, this.nowMs() - this.lastRefreshedAt());
    const totalSec = Math.floor(diffMs / 1000);
    if (totalSec < 5) return "Actualisé à l'instant";
    if (totalSec < 60) return `Actualisé il y a ${totalSec}s`;
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    if (mins < 60) return `Actualisé il y a ${mins}m ${String(secs).padStart(2, '0')}s`;
    const hours = Math.floor(mins / 60);
    return `Actualisé il y a ${hours}h ${mins % 60}m`;
  });

  protected readonly availableModels = computed<readonly AnalyticsModelOptionDto[]>(() => {
    return this.analytics()?.available_models ?? DEFAULT_MODEL_OPTIONS;
  });

  protected readonly selectedModelRate = computed<number>(() => {
    const id = this.selectedModelId();
    const match = this.availableModels().find((m) => m.model_id === id);
    return match?.rate_per_million ?? 0.15;
  });

  protected readonly historyPageNumbers = computed<readonly number[]>(() => {
    const total = Math.max(1, this.historyPages());
    return Array.from({ length: total }, (_, idx) => idx + 1);
  });

  protected readonly historyRangeLabel = computed<string>(() => {
    const total = this.historyTotal();
    if (total === 0) return '0–0 sur 0';
    const start = (this.historyPage() - 1) * this.historyPageSize() + 1;
    const end = Math.min(start + this.historyItems().length - 1, total);
    return `${start}–${end} sur ${total}`;
  });

  /* ---------- Options ECharts (Onglet 2) ---------- */
  protected readonly dailyMessagesChartOption = computed<EChartsOption>(() => {
    const an = this.analytics();
    const labels = [...(an?.daily_series.labels ?? ['J-12', 'J-10', 'J-8', 'J-6', 'J-4', 'J-2', 'Aujourd’hui'])];
    const received = [...(an?.daily_series.received ?? [95, 112, 108, 134, 129, 148, 156])];
    const replied = [...(an?.daily_series.replied ?? [89, 105, 102, 126, 122, 141, 149])];

    return {
      tooltip: { trigger: 'axis' },
      legend: { bottom: 0, itemWidth: 12, itemHeight: 8 },
      grid: { top: 16, right: 16, bottom: 38, left: 40 },
      xAxis: {
        type: 'category',
        data: labels,
        boundaryGap: false,
        axisLine: { show: false },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: '#eef2f5' } },
      },
      series: [
        {
          name: 'Messages reçus',
          type: 'line',
          smooth: 0.35,
          data: received,
          lineStyle: { width: 2.5, color: '#0a4d64' },
          itemStyle: { color: '#0a4d64' },
          areaStyle: { color: 'rgba(10, 77, 100, 0.12)' },
        },
        {
          name: 'Messages répondus',
          type: 'line',
          smooth: 0.35,
          data: replied,
          lineStyle: { width: 2.5, color: '#157347' },
          itemStyle: { color: '#157347' },
        },
      ],
    };
  });

  protected readonly platformDoughnutChartOption = computed<EChartsOption>(() => {
    const an = this.analytics();
    const ig = an?.platform_breakdown.instagram_count ?? 821;
    const fb = an?.platform_breakdown.facebook_count ?? 595;

    return {
      tooltip: { trigger: 'item', formatter: '{b} : {c} ({d}%)' },
      legend: { bottom: 0, itemWidth: 12, itemHeight: 12 },
      series: [
        {
          name: 'Plateformes',
          type: 'pie',
          radius: ['56%', '78%'],
          center: ['50%', '44%'],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: '#ffffff', borderWidth: 2 },
          label: { show: false },
          data: [
            { value: ig, name: 'Instagram', itemStyle: { color: '#d6336c' } },
            { value: fb, name: 'Facebook', itemStyle: { color: '#2563eb' } },
          ],
        },
      ],
    };
  });

  protected readonly originsBarChartOption = computed<EChartsOption>(() => {
    const an = this.analytics();
    const org = an?.origin_breakdown.organic_24h ?? 780;
    const ads = an?.origin_breakdown.click_to_direct_7d ?? 412;
    const com = an?.origin_breakdown.comment_private_reply_7d ?? 224;

    return {
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { top: 8, right: 20, bottom: 16, left: 132 },
      xAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: '#eef2f5' } },
      },
      yAxis: {
        type: 'category',
        inverse: true,
        axisLine: { show: false },
        axisTick: { show: false },
        data: ['Organique (24h)', 'Pub Click-to-Direct (7j)', 'Rép. Commentaire (7j)'],
      },
      series: [
        {
          name: 'Conversations',
          type: 'bar',
          barWidth: 22,
          data: [
            { value: org, itemStyle: { color: '#0a4d64', borderRadius: [0, 6, 6, 0] } },
            { value: ads, itemStyle: { color: '#167fa4', borderRadius: [0, 6, 6, 0] } },
            { value: com, itemStyle: { color: '#7c3aed', borderRadius: [0, 6, 6, 0] } },
          ],
        },
      ],
    };
  });

  ngOnInit(): void {
    const timer = setInterval(() => {
      this.nowMs.set(Date.now());
    }, 1000);
    this.destroyRef.onDestroy(() => clearInterval(timer));

    void this.loadInbox();
  }

  /* ---------- Chargement & synchronisation ---------- */
  protected async loadInbox(preserveSelection = true): Promise<void> {
    this.isLoadingInbox.set(true);
    this.inboxError.set(null);
    try {
      const res = await this.api.listConversations();
      this.conversations.set(res.items);
      this.counts.set(res.counts);
      this.lastRefreshedAt.set(Date.now());

      if (!preserveSelection || this.selectedConvId() === null) {
        const miora = res.items.find((c) => c.contact_name.toLowerCase().includes('miora'));
        const initial = miora ?? res.items[0] ?? null;
        if (initial) {
          this.selectedConvId.set(initial.id_message_conversations);
        }
      }
    } catch (err) {
      const apiErr = toApiError(err);
      this.inboxError.set(apiErr.message);
      this.showToast(apiErr.message, 'error');
    } finally {
      this.isLoadingInbox.set(false);
    }
  }

  protected async loadAnalytics(): Promise<void> {
    this.isLoadingAnalytics.set(true);
    try {
      const data = await this.api.getAnalytics({
        date_start: this.dateStart(),
        date_end: this.dateEnd(),
        model_id: this.selectedModelId(),
      });
      this.analytics.set(data);
    } catch (err) {
      this.showToast(toApiError(err).message, 'error');
    } finally {
      this.isLoadingAnalytics.set(false);
    }
  }

  protected async loadHistory(): Promise<void> {
    this.isLoadingHistory.set(true);
    try {
      const page = await this.api.getHistory(this.historyPage(), this.historyPageSize());
      this.historyItems.set(page.items);
      this.historyTotal.set(page.total);
      this.historyPages.set(page.pages);
    } catch (err) {
      this.showToast(toApiError(err).message, 'error');
    } finally {
      this.isLoadingHistory.set(false);
    }
  }

  protected async refreshData(source: ActiveView): Promise<void> {
    if (this.isSyncing()) return;
    this.isSyncing.set(true);
    try {
      const syncRes = await this.api.syncMeta();
      await this.loadInbox(true);
      if (source === 'analytics' || this.analytics() !== null) {
        await Promise.all([this.loadAnalytics(), this.loadHistory()]);
      }
      this.lastRefreshedAt.set(Date.now());
      this.showToast(
        source === 'inbox'
          ? syncRes.message
          : 'Statistiques, graphiques et historique actualisés.',
        'success',
      );
    } catch (err) {
      this.showToast(toApiError(err).message, 'error');
    } finally {
      this.isSyncing.set(false);
    }
  }

  /* ---------- Navigation onglets ---------- */
  protected switchView(view: ActiveView): void {
    this.activeView.set(view);
    if (view === 'analytics') {
      void Promise.all([this.loadAnalytics(), this.loadHistory()]);
    }
  }

  protected openConversationFromHistory(convId: number): void {
    this.resetAllFilters();
    this.selectedConvId.set(convId);
    const conv = this.conversations().find((c) => c.id_message_conversations === convId);
    if (conv) {
      void this.selectConversation(conv);
    }
    this.activeView.set('inbox');
  }

  /* ---------- Filtres ---------- */
  protected setStatusFilter(val: 'all' | ConversationStatus): void {
    this.statusFilter.set(val);
  }

  protected setChannelFilter(val: 'all' | MessageChannel): void {
    this.channelFilter.set(val);
  }

  protected setPlatformFilter(val: 'all' | MessagePlatform): void {
    this.platformFilter.set(val);
  }

  protected resetAllFilters(): void {
    this.statusFilter.set('all');
    this.channelFilter.set('all');
    this.platformFilter.set('all');
    this.searchQuery.set('');
  }

  /* ---------- Sélection & lecture discrète ---------- */
  protected async selectConversation(conv: ConversationDto): Promise<void> {
    this.selectedConvId.set(conv.id_message_conversations);
    this.scrollChatToBottom();

    if (!conv.internal_viewed) {
      this.patchConversation({ ...conv, internal_viewed: true });
      try {
        const updated = await this.api.markViewed(conv.id_message_conversations);
        this.patchConversation(updated);
      } catch {
        // Garde l'état optimiste si la requête échoue silencieusement
      }
    }
  }

  /* ---------- Fenêtre Meta (E-03) ---------- */
  protected getWindowStatus(conv: ConversationDto): WindowStatusView {
    const expiresMs = new Date(conv.window_expires_at).getTime();
    const remainingMs = expiresMs - this.nowMs();

    if (remainingMs <= 0) {
      return {
        state: 'expired',
        remainingMs: 0,
        label: 'Fenêtre expirée',
        shortLabel: 'Expirée',
        formatted: '00h 00m 00s',
        percent: 0,
      };
    }

    const totalSeconds = Math.floor(remainingMs / 1000);
    const days = Math.floor(totalSeconds / 86400);
    const hours = Math.floor((totalSeconds % 86400) / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    const pad = (n: number) => String(n).padStart(2, '0');

    const formatted =
      days > 0
        ? `${days}j ${pad(hours)}h ${pad(minutes)}m ${pad(seconds)}s`
        : `${pad(hours)}h ${pad(minutes)}m ${pad(seconds)}s`;
    const shortLabel = days > 0 ? `${days}j ${pad(hours)}h` : `${pad(hours)}h ${pad(minutes)}m`;
    const durationMs = Math.max(1000, conv.window_duration_seconds * 1000);
    const percent = Math.min(100, Math.max(2, (remainingMs / durationMs) * 100));

    if (remainingMs < 4 * HOUR_MS) {
      return {
        state: 'warning',
        remainingMs,
        label: 'Alerte < 4h',
        shortLabel,
        formatted,
        percent,
      };
    }

    return {
      state: 'active',
      remainingMs,
      label: 'Fenêtre active',
      shortLabel,
      formatted,
      percent,
    };
  }

  /* ---------- Éditeur & validation humaine (E-02) ---------- */
  protected updateComposerDraft(value: string): void {
    const conv = this.selectedConversation();
    if (!conv) return;
    this.composerDrafts.update((map) => ({
      ...map,
      [conv.id_message_conversations]: value,
    }));
  }

  protected clearEditor(): void {
    this.updateComposerDraft('');
  }

  protected async sendHumanValidatedReply(): Promise<void> {
    const conv = this.selectedConversation();
    if (!conv || this.isSendingReply()) return;

    if (this.getWindowStatus(conv).state === 'expired') {
      this.showToast('Envoi bloqué : fenêtre Meta expirée (E-03).', 'error');
      return;
    }

    const text = this.currentComposerDraft().trim();
    if (!text) return;

    this.isSendingReply.set(true);
    try {
      const updated = await this.api.sendReply(conv.id_message_conversations, text);
      this.patchConversation(updated);
      this.recomputeLocalCounts();
      this.updateComposerDraft('');
      this.scrollChatToBottom();
      if (this.analytics() !== null) {
        void Promise.all([this.loadAnalytics(), this.loadHistory()]);
      }
      this.showToast(`Réponse envoyée à ${conv.contact_name} (Statut : Répondu).`, 'success');
    } catch (err) {
      this.showToast(toApiError(err).message, 'error');
    } finally {
      this.isSendingReply.set(false);
    }
  }

  /* ---------- Assistant IA asynchrone à la demande (E-02) ---------- */
  protected isGeneratingFor(convId: number): boolean {
    return this.generatingProgress()[convId] !== undefined;
  }

  protected progressFor(convId: number): number {
    return this.generatingProgress()[convId] ?? 0;
  }

  protected async triggerAiGeneration(conv: ConversationDto): Promise<void> {
    const convId = conv.id_message_conversations;
    if (this.isGeneratingFor(convId)) return;

    if (this.getWindowStatus(conv).state === 'expired') {
      this.showToast('Génération bloquée : fenêtre Meta expirée (E-03).', 'error');
      return;
    }

    this.setGeneratingProgress(convId, 18);
    this.showToast(
      `Génération IA lancée pour ${conv.contact_name}. Vous pouvez naviguer librement.`,
      'info',
    );

    const progressTimer = setInterval(() => {
      const current = this.generatingProgress()[convId];
      if (current === undefined) {
        clearInterval(progressTimer);
        return;
      }
      this.setGeneratingProgress(convId, Math.min(92, current + 16));
    }, 350);

    try {
      const updated = await this.api.generateAiDraft(convId, this.selectedModelId());
      clearInterval(progressTimer);
      this.clearGeneratingProgress(convId);
      this.patchConversation(updated);
      if (this.analytics() !== null) {
        void this.loadAnalytics();
      }
      this.showToast(`Brouillon IA enregistré en base pour ${conv.contact_name}.`, 'success');
    } catch (err) {
      clearInterval(progressTimer);
      this.clearGeneratingProgress(convId);
      this.showToast(toApiError(err).message, 'error');
    }
  }

  protected insertAiDraftToEditor(): void {
    const conv = this.selectedConversation();
    if (!conv?.ai_data || this.getWindowStatus(conv).state === 'expired') return;
    this.updateComposerDraft(conv.ai_data.draft);
    setTimeout(() => this.replyTextareaRef()?.nativeElement.focus(), 0);
    this.showToast('Proposition insérée dans l’éditeur. Relisez et validez avant envoi.', 'info');
  }

  protected estimatedDraftCost(tokensUsed: number): string {
    const cost = (tokensUsed / 1_000_000) * this.selectedModelRate();
    return `$${cost.toFixed(5)}`;
  }

  /* ---------- Simulation Webhook entrant ---------- */
  protected async simulateIncomingWebhook(): Promise<void> {
    if (this.isSimulating()) return;
    this.isSimulating.set(true);
    try {
      const created = await this.api.simulateIncoming();
      this.conversations.update((list) => [created, ...list]);
      this.recomputeLocalCounts();
      this.lastRefreshedAt.set(Date.now());
      if (this.analytics() !== null) {
        void Promise.all([this.loadAnalytics(), this.loadHistory()]);
      }
      const plat = created.platform === 'instagram' ? 'Instagram' : 'Facebook';
      this.showToast(
        `Nouveau message ${plat} de ${created.contact_name} (0 token consommé)`,
        'webhook',
      );
    } catch (err) {
      this.showToast(toApiError(err).message, 'error');
    } finally {
      this.isSimulating.set(false);
    }
  }

  /* ---------- Contrôles Onglet 2 ---------- */
  protected onModelChange(modelId: string): void {
    this.selectedModelId.set(modelId);
    void this.loadAnalytics();
    this.showToast(`Modèle IA sélectionné : ${modelId}`, 'info');
  }

  protected onDateStartChange(value: string): void {
    this.dateStart.set(value);
    if (value && this.dateEnd() && value > this.dateEnd()) {
      this.dateEnd.set(value);
      this.showToast('Date de fin alignée sur la date de début.', 'info');
    }
    void this.loadAnalytics();
  }

  protected onDateEndChange(value: string): void {
    this.dateEnd.set(value);
    if (value && this.dateStart() && this.dateStart() > value) {
      this.dateStart.set(value);
    }
    void this.loadAnalytics();
  }

  protected changeHistoryPageSize(size: string | number): void {
    const parsed = typeof size === 'number' ? size : Number.parseInt(size, 10) || 5;
    this.historyPageSize.set(parsed);
    this.historyPage.set(1);
    void this.loadHistory();
  }

  protected goToHistoryPage(page: number): void {
    const clamped = Math.min(Math.max(1, page), Math.max(1, this.historyPages()));
    if (clamped === this.historyPage()) return;
    this.historyPage.set(clamped);
    void this.loadHistory();
  }

  /* ---------- Helpers d'affichage ---------- */
  protected platformLabel(platform: MessagePlatform): string {
    return platform === 'instagram' ? 'Instagram' : 'Facebook';
  }

  protected channelShortLabel(channel: MessageChannel): string {
    if (channel === 'dm') return 'DM';
    return channel === 'comment' ? 'Commentaire' : 'Mention';
  }

  protected channelLongLabel(channel: MessageChannel): string {
    if (channel === 'dm') return 'Message privé';
    return channel === 'comment' ? 'Commentaire' : 'Mention';
  }

  protected lastMessage(conv: ConversationDto) {
    return conv.messages[conv.messages.length - 1] ?? null;
  }

  protected formatMessageTime(iso: string): string {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const now = new Date();
    const sameDay =
      d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();
    const hhmm = d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    if (sameDay) return hhmm;
    const diffDays = Math.floor((now.getTime() - d.getTime()) / (24 * HOUR_MS));
    if (diffDays <= 1) return `Hier, ${hhmm}`;
    return `Il y a ${diffDays} jours`;
  }

  protected formatNumber(value: number | undefined): string {
    return (value ?? 0).toLocaleString('fr-FR');
  }

  protected formatTokensM(tokens: number | undefined): string {
    const val = tokens ?? 0;
    if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
    if (val >= 1_000) return `${(val / 1_000).toFixed(1)}k`;
    return String(val);
  }

  protected formatUsd(value: number | undefined, digits = 2): string {
    return `$${(value ?? 0).toFixed(digits)}`;
  }

  /* ---------- Helpers internes ---------- */
  private patchConversation(updated: ConversationDto): void {
    this.conversations.update((list) =>
      list.map((c) =>
        c.id_message_conversations === updated.id_message_conversations ? updated : c,
      ),
    );
  }

  private recomputeLocalCounts(): void {
    const all = this.conversations();
    this.counts.set({
      total: all.length,
      pending: all.filter((c) => c.status === 'pending').length,
      replied: all.filter((c) => c.status === 'replied').length,
      dm: all.filter((c) => c.channel === 'dm').length,
      comment: all.filter((c) => c.channel === 'comment').length,
      mention: all.filter((c) => c.channel === 'mention').length,
      instagram: all.filter((c) => c.platform === 'instagram').length,
      facebook: all.filter((c) => c.platform === 'facebook').length,
    });
  }

  private setGeneratingProgress(convId: number, pct: number): void {
    this.generatingProgress.update((map) => ({ ...map, [convId]: pct }));
  }

  private clearGeneratingProgress(convId: number): void {
    this.generatingProgress.update((map) => {
      const next = { ...map };
      delete next[convId];
      return next;
    });
  }

  private scrollChatToBottom(): void {
    setTimeout(() => {
      const el = this.chatMessagesRef()?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
    }, 0);
  }

  private showToast(message: string, tone: ToastTone = 'info'): void {
    const id = this.nextToastId++;
    this.toasts.update((list) => [...list, { id, message, tone }]);
    setTimeout(() => {
      this.toasts.update((list) => list.filter((t) => t.id !== id));
    }, 3500);
  }

  private formatIsoDateOffset(daysOffset: number): string {
    const d = new Date();
    d.setDate(d.getDate() + daysOffset);
    return d.toISOString().split('T')[0];
  }
}
