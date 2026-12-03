import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { CycleSummaryDto, PublicationsCycleApi } from '../../../core/api/publications-cycle.api';
import { cycleStatusClass, formatCycleDateTime } from '../../../core/models/publication-cycle';
import { SOCIAL_NETWORKS } from '../../../core/data/social-networks.data';
import { Session } from '../../../core/services/session';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import { Pager } from '../../../shared/pager/pager';

/** Statuts proposés au filtre, dans l'ordre du cycle. */
const STATUS_FILTERS: readonly { readonly code: string; readonly label: string }[] = [
  { code: '', label: 'Tous les statuts' },
  { code: 'draft', label: 'Brouillon' },
  { code: 'pending_review', label: 'En attente de validation' },
  { code: 'needs_correction', label: 'À corriger' },
  { code: 'rejected', label: 'Refusée' },
  { code: 'approved', label: 'Validée' },
  { code: 'scheduled', label: 'Programmée' },
  { code: 'publishing', label: "En cours d'envoi" },
  { code: 'published', label: 'Publiée' },
  { code: 'partially_published', label: 'Partiellement publiée' },
  { code: 'failed', label: 'Échec' },
  { code: 'cancelled', label: 'Annulée' },
];

/**
 * Publications du nouveau cycle de vie (lot P3a) : une ligne par publication, un compte visé
 * par réseau. La liste générale, avec les posts importés et leurs mesures, reste sur
 * `/publications` jusqu'au lot P3b.
 */
@Component({
  selector: 'app-publication-cycle-list',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, Topbar, Icon, NetworkLogo, Pager],
  templateUrl: './publication-cycle-list.html',
  styleUrl: './publication-cycle-list.scss',
})
export class PublicationCycleList implements OnInit {
  private readonly api = inject(PublicationsCycleApi);
  private readonly router = inject(Router);
  private readonly session = inject(Session);

  protected readonly canCreate = computed(() => this.session.has('create_publications'));

  protected readonly trail: readonly string[] = ['Publier', 'Cycle de validation'];
  protected readonly statuses = STATUS_FILTERS;
  protected readonly statusClass = cycleStatusClass;
  protected readonly formatDate = formatCycleDateTime;

  protected readonly items = signal<readonly CycleSummaryDto[]>([]);
  protected readonly total = signal(0);
  protected readonly page = signal(1);
  protected readonly pages = signal(1);
  protected readonly size = signal(25);
  protected readonly status = signal('');
  protected readonly mine = signal(false);
  protected readonly isLoading = signal(true);
  protected readonly error = signal<string | null>(null);
  /** Numéro de la dernière requête : une réponse plus ancienne ne remplace pas la récente. */
  private chargement = 0;

  ngOnInit(): void {
    void this.load();
  }

  protected labelOf(code: string): string {
    return SOCIAL_NETWORKS.find((network) => network.code === code)?.label ?? code;
  }

  protected isKnownNetwork(code: string): boolean {
    return SOCIAL_NETWORKS.some((network) => network.code === code);
  }

  protected asNetwork(code: string): (typeof SOCIAL_NETWORKS)[number]['code'] {
    return code as (typeof SOCIAL_NETWORKS)[number]['code'];
  }

  protected setStatus(value: string): void {
    this.status.set(value);
    this.page.set(1);
    void this.load();
  }

  protected setMine(value: boolean): void {
    this.mine.set(value);
    this.page.set(1);
    void this.load();
  }

  protected goTo(page: number): void {
    this.page.set(page);
    void this.load();
  }

  protected setSize(size: number): void {
    this.size.set(size);
    this.page.set(1);
    void this.load();
  }

  protected open(id: number): void {
    void this.router.navigate(['/publications/cycle', id]);
  }

  private async load(): Promise<void> {
    const numero = ++this.chargement;
    this.isLoading.set(true);
    this.error.set(null);
    try {
      const result = await this.api.list({
        page: this.page(),
        size: this.size(),
        status: this.status() || null,
        mine: this.mine(),
      });
      if (numero !== this.chargement) return;
      this.items.set(result.items);
      this.total.set(result.total);
      this.pages.set(result.pages);
    } catch (error) {
      if (numero !== this.chargement) return;
      this.error.set(toApiError(error).message);
    } finally {
      if (numero === this.chargement) this.isLoading.set(false);
    }
  }
}
