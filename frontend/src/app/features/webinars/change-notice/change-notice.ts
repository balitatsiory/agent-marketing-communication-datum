import { ChangeDetectionStrategy, Component, computed, input, linkedSignal, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { ChangeNoticeDto, ChangeNoticeKind } from '../../../core/api/webinars.api';
import { Dialog } from '../../../shared/dialog/dialog';
import { Icon } from '../../../shared/icon/icon';

/**
 * Le message qui part avec un report ou une annulation (WEB-13).
 *
 * Il n'y a pas de bouton pour enregistrer sans envoyer : les inscrits sont
 * prévenus ou rien ne change. Ce qui empêche l'envoi est dit, avec le moyen d'y
 * remédier.
 */
@Component({
  selector: 'app-change-notice',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Dialog, Icon],
  templateUrl: './change-notice.html',
  styleUrl: './change-notice.scss',
})
export class ChangeNoticeDialog {
  readonly kind = input.required<ChangeNoticeKind>();
  readonly preparation = input.required<ChangeNoticeDto>();
  readonly busy = input(false);
  /** Refus du serveur à l'enregistrement : rien n'a été changé. */
  readonly error = input<string | null>(null);
  /** Les valeurs du message, validées par la personne. */
  readonly confirmed = output<Record<string, string>>();
  readonly closed = output<void>();

  protected readonly nature = linkedSignal(
    () => this.preparation().variables['nature_du_changement'] ?? '',
  );
  protected readonly detail = linkedSignal(
    () => this.preparation().variables['detail_du_changement'] ?? '',
  );
  protected readonly defaultName = signal('');

  protected readonly canSend = computed(
    () =>
      !this.preparation().blockers.length &&
      !!this.nature().trim() &&
      !!this.detail().trim() &&
      (!this.preparation().needs_default_name || !!this.defaultName().trim()),
  );

  protected blockedBy(code: string): boolean {
    return this.preparation().blockers.some((blocker) => blocker.code === code);
  }

  /** Pendant l'envoi la fenêtre reste : son résultat doit être vu. */
  protected dismiss(): void {
    if (!this.busy()) this.closed.emit();
  }

  protected send(): void {
    if (!this.canSend() || this.busy()) return;
    const name = this.defaultName().trim();
    this.confirmed.emit({
      nature_du_changement: this.nature().trim(),
      detail_du_changement: this.detail().trim(),
      ...(name ? { prenom: name } : {}),
    });
  }
}
