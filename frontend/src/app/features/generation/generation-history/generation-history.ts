import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import {
  GenerationApi,
  GenerationFormat,
  GenerationRequestDto,
  GenerationRequestStatus,
  GenerationRequestSummaryDto,
  GenerationRunDetailDto,
  GenerationRunDto,
} from '../../../core/api/generation.api';
import { Page } from '../../../core/api/page';
import { PUBLICATION_FORMAT_LABELS, PublicationFormat } from '../../../core/models/publication';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import { Pager } from '../../../shared/pager/pager';

const PAGE_SIZES = [10, 20, 50, 100] as const;

/**
 * Historique des générations : qui a généré quoi, quand et comment, et de quoi reprendre
 * une génération inachevée.
 *
 * Chaque ligne se déplie sur ses essais (texte ou visuel, modèle, jetons, durée, coût,
 * erreur) et chaque essai montre les prompts tels qu'ils ont été envoyés.
 */
@Component({
  selector: 'app-generation-history',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, FormsModule, RouterLink, Topbar, Icon, NetworkLogo, Pager],
  templateUrl: './generation-history.html',
  styleUrl: './generation-history.scss',
})
export class GenerationHistory {
  private readonly api = inject(GenerationApi);
  private readonly session = inject(Session);

  protected readonly formatLabels = PUBLICATION_FORMAT_LABELS;
  protected readonly formats = Object.keys(PUBLICATION_FORMAT_LABELS) as PublicationFormat[];
  protected readonly pageSizes = PAGE_SIZES;
  protected readonly canSeeAll = computed(() => this.session.has('review_publications'));

  /* ---------- filtres ---------- */

  protected readonly scope = signal<'mine' | 'all'>('mine');
  protected readonly status = signal<GenerationRequestStatus | ''>('');
  protected readonly format = signal<GenerationFormat | ''>('');
  protected readonly search = signal('');
  protected readonly page = signal(1);
  protected readonly pageSize = signal<number>(20);
  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  /* ---------- liste ---------- */

  protected readonly result = signal<Page<GenerationRequestSummaryDto> | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly hasFilters = computed(
    () => !!this.status() || !!this.format() || !!this.search().trim(),
  );

  /* ---------- détail d'une ligne ---------- */

  protected readonly expandedId = signal<number | null>(null);
  protected readonly detail = signal<GenerationRequestDto | null>(null);
  protected readonly detailLoading = signal(false);
  protected readonly detailError = signal<string | null>(null);

  /* ---------- prompts d'un essai ---------- */

  protected readonly runDetail = signal<GenerationRunDetailDto | null>(null);
  protected readonly runLoading = signal(false);
  protected readonly runError = signal<string | null>(null);

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      if (this.searchTimer) clearTimeout(this.searchTimer);
    });
    void this.load();
  }

  protected async load(): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      this.result.set(
        await this.api.history({
          page: this.page(),
          size: this.pageSize(),
          scope: this.scope(),
          status: this.status() || null,
          format: this.format() || null,
          q: this.search().trim() || null,
        }),
      );
    } catch (err) {
      this.error.set(toApiError(err).message);
    } finally {
      this.loading.set(false);
    }
  }

  protected setScope(scope: 'mine' | 'all'): void {
    this.scope.set(scope);
    this.restart();
  }

  protected setStatus(value: GenerationRequestStatus | ''): void {
    this.status.set(value);
    this.restart();
  }

  protected setFormat(value: GenerationFormat | ''): void {
    this.format.set(value);
    this.restart();
  }

  protected onSearch(value: string): void {
    this.search.set(value);
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.restart(), 350);
  }

  protected resetFilters(): void {
    this.status.set('');
    this.format.set('');
    this.search.set('');
    this.restart();
  }

  private restart(): void {
    this.page.set(1);
    this.expandedId.set(null);
    void this.load();
  }

  protected goToPage(n: number): void {
    const pages = this.result()?.pages ?? 1;
    this.page.set(Math.min(Math.max(1, n), Math.max(1, pages)));
    this.expandedId.set(null);
    void this.load();
  }

  protected setPageSize(size: number): void {
    this.pageSize.set(size);
    this.restart();
  }

  /* ---------- lignes ---------- */

  protected logo(code: string): SocialNetworkCode {
    return code as SocialNetworkCode;
  }

  protected formatCost(value: string | number | null | undefined): string {
    return `$${Number(value ?? 0).toFixed(4)}`;
  }

  protected formatLabel(code: GenerationFormat): string {
    return this.formatLabels[code];
  }

  protected async toggle(row: GenerationRequestSummaryDto): Promise<void> {
    if (this.expandedId() === row.id_generation_requests) {
      this.expandedId.set(null);
      return;
    }
    this.expandedId.set(row.id_generation_requests);
    this.detail.set(null);
    this.detailError.set(null);
    this.detailLoading.set(true);
    try {
      const dto = await this.api.get(row.id_generation_requests);
      if (this.expandedId() === row.id_generation_requests) this.detail.set(dto);
    } catch (err) {
      this.detailError.set(toApiError(err).message);
    } finally {
      this.detailLoading.set(false);
    }
  }

  protected async archive(row: GenerationRequestSummaryDto): Promise<void> {
    try {
      await this.api.archive(row.id_generation_requests);
      this.notice.set(`« ${row.subject || 'Génération sans titre'} » retirée de l'historique.`);
      if (this.expandedId() === row.id_generation_requests) this.expandedId.set(null);
      await this.load();
    } catch (err) {
      this.error.set(toApiError(err).message);
    }
  }

  protected runKind(run: GenerationRunDto): string {
    return run.run_kind === 'text' ? 'Texte' : 'Visuel';
  }

  protected async openRun(run: GenerationRunDto): Promise<void> {
    this.runError.set(null);
    this.runDetail.set(null);
    this.runLoading.set(true);
    try {
      this.runDetail.set(await this.api.run(run.id_generation_runs));
    } catch (err) {
      this.runError.set(toApiError(err).message);
    } finally {
      this.runLoading.set(false);
    }
  }

  protected closeRun(): void {
    this.runDetail.set(null);
    this.runError.set(null);
    this.runLoading.set(false);
  }

  protected isRunOpen(): boolean {
    return this.runLoading() || this.runDetail() !== null || this.runError() !== null;
  }

  protected variablesOf(run: GenerationRunDetailDto): string {
    return run.variables_values ? JSON.stringify(run.variables_values, null, 2) : '';
  }
}
