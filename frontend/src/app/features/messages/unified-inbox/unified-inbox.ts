import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute } from '@angular/router';

import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { InboxView } from '../inbox-view/inbox-view';
import { MessagesStats } from '../messages-stats/messages-stats';

type Vue = 'inbox' | 'stats';

/**
 * Messagerie unifiée : deux onglets, la boîte de réception et « Statistiques & Analyse ».
 *
 * Les deux restent montés : changer d'onglet ne perd ni les filtres, ni le fil ouvert, ni la
 * saisie en cours.
 */
@Component({
  selector: 'app-unified-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Topbar, Icon, InboxView, MessagesStats],
  templateUrl: './unified-inbox.html',
  styleUrl: './unified-inbox.scss',
})
export class UnifiedInbox {
  protected readonly view = signal<Vue>('inbox');
  protected readonly pending = signal(0);
  /** La conversation à ouvrir : lien d'une notification, ou bouton de l'historique. */
  protected readonly requested = signal<number | null>(null);

  constructor() {
    inject(ActivatedRoute)
      .queryParamMap.pipe(takeUntilDestroyed())
      .subscribe((params) => {
        const id = Number(params.get('conversation'));
        if (Number.isInteger(id) && id > 0) this.open(id);
        else if (params.get('vue') === 'statistiques') this.view.set('stats');
      });
  }

  protected show(view: Vue): void {
    this.view.set(view);
  }

  protected open(id: number): void {
    this.requested.set(id);
    this.view.set('inbox');
  }
}
