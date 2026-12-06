import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { GenerationApi } from '../../../core/api/generation.api';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';

/**
 * Point d'entrée de « Générer une publication ».
 *
 * Il ouvre une demande (ou reprend la demande vierge restée ouverte) puis redirige vers
 * `/publications/generer/:id` : chaque génération a ainsi une adresse dès sa première
 * seconde, et rien de ce qui s'y fait n'est perdu.
 */
@Component({
  selector: 'app-generation-start',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Topbar, Icon],
  template: `
    <app-topbar [trail]="['Publier', 'Générer une publication']" />
    <div class="start">
      @if (error(); as message) {
        <p class="err" role="alert">
          <app-icon name="warn" size="sm" />
          {{ message }}
        </p>
        <div class="actions">
          <button class="btn btn-primary" type="button" (click)="open()">Réessayer</button>
          <a class="btn" routerLink="/publications/generations">Historique des générations</a>
        </div>
      } @else {
        <p class="wait" role="status">Ouverture d'une nouvelle génération…</p>
      }
    </div>
  `,
  styles: `
    :host {
      display: contents;
    }
    .start {
      flex: 1;
      padding: 40px 24px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 16px;
    }
    .wait {
      color: var(--muted);
      font-size: var(--t-sm);
    }
    .err {
      display: inline-flex;
      gap: 6px;
      align-items: center;
      color: var(--err);
      background: var(--err-soft);
      padding: 8px 12px;
      border-radius: var(--radius);
    }
    .actions {
      display: flex;
      gap: 10px;
    }
  `,
})
export class GenerationStart {
  private readonly api = inject(GenerationApi);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  protected readonly error = signal<string | null>(null);

  constructor() {
    void this.open();
  }

  protected async open(): Promise<void> {
    this.error.set(null);
    try {
      const request = await this.api.open();
      const date = this.route.snapshot.queryParamMap.get('date');
      await this.router.navigate(['/publications/generer', request.id_generation_requests], {
        replaceUrl: true,
        queryParams: date ? { date } : undefined,
      });
    } catch (err) {
      this.error.set(toApiError(err).message);
    }
  }
}
