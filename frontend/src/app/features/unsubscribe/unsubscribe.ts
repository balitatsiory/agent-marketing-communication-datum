import { ChangeDetectionStrategy, Component, OnInit, inject, input, signal } from '@angular/core';

import { toApiError } from '../../core/api/api-error';
import { NewsletterApi } from '../../core/api/newsletter.api';
import { BrandLogo } from '../../shared/brand-logo/brand-logo';
import { Icon } from '../../shared/icon/icon';

/**
 * Désinscription — `/desabonnement/:token`, ouverte sans session depuis un e-mail.
 *
 * La page ne montre jamais l'adresse : le lien ne la porte pas.
 */
@Component({
  selector: 'app-unsubscribe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [BrandLogo, Icon],
  templateUrl: './unsubscribe.html',
  styleUrl: '../public-registration/public-registration.scss',
})
export class Unsubscribe implements OnInit {
  readonly token = input.required<string>();

  private readonly api = inject(NewsletterApi);

  /** `null` tant que l'état de l'adresse n'est pas connu. */
  protected readonly unsubscribed = signal<boolean | null>(null);
  protected readonly loading = signal(true);
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);

  async ngOnInit(): Promise<void> {
    try {
      this.unsubscribed.set((await this.api.unsubscription(this.token())).is_unsubscribed);
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    } finally {
      this.loading.set(false);
    }
  }

  protected async changer(desabonner: boolean): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set(null);
    try {
      const reponse = desabonner
        ? await this.api.unsubscribe(this.token())
        : await this.api.resubscribe(this.token());
      this.unsubscribed.set(reponse.is_unsubscribed);
    } catch (erreur) {
      this.error.set(toApiError(erreur).message);
    } finally {
      this.busy.set(false);
    }
  }
}
