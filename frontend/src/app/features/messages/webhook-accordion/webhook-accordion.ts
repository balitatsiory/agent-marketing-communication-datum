import { DatePipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';

import { toApiError } from '../../../core/api/api-error';
import { MessagesApi, WebhookInfoDto } from '../../../core/api/messages.api';
import { Icon } from '../../../shared/icon/icon';

const TABLEAU_DE_BORD_META = 'https://developers.facebook.com/apps/';

/**
 * Accordéon « Webhook à renseigner dans Meta » : l'adresse de rappel, le jeton de vérification,
 * les champs à cocher, les droits du jeton, l'abonnement de la Page et l'état de la réception.
 */
@Component({
  selector: 'app-webhook-accordion',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, Icon],
  templateUrl: './webhook-accordion.html',
  styleUrl: './webhook-accordion.scss',
})
export class WebhookAccordion {
  private readonly api = inject(MessagesApi);

  /** Change à chaque « Actualiser » de la page : l'état de la réception est relu. */
  readonly refreshToken = input(0);

  protected readonly metaUrl = TABLEAU_DE_BORD_META;
  protected readonly open = signal(false);
  protected readonly info = signal<WebhookInfoDto | null>(null);
  protected readonly error = signal<string | null>(null);
  protected readonly revealed = signal(false);
  protected readonly copied = signal<string | null>(null);

  private demande = 0;
  private copieEnCours: ReturnType<typeof setTimeout> | undefined;

  /** Ce que dit l'en-tête, sans avoir à ouvrir l'accordéon. */
  protected readonly status = computed(() => {
    const info = this.info();
    if (!info) return { tone: 'none', label: 'Chargement…' };
    if (!info.verify_token_configured || !info.app_secret_configured) {
      return { tone: 'err', label: 'Configuration incomplète sur le serveur' };
    }
    if (!info.is_public) return { tone: 'warn', label: 'Adresse non publique' };
    if (info.last_event_at) return { tone: 'ok', label: 'Meta appelle ce webhook' };
    return { tone: 'warn', label: 'Aucun événement reçu pour l’instant' };
  });

  constructor() {
    effect(() => {
      this.refreshToken();
      untracked(() => void this.load());
    });
  }

  private async load(): Promise<void> {
    const demande = ++this.demande;
    try {
      const info = await this.api.webhook();
      if (demande !== this.demande) return;
      this.info.set(info);
      this.error.set(null);
    } catch (erreur) {
      if (demande === this.demande) this.error.set(toApiError(erreur).message);
    }
  }

  protected toggle(): void {
    this.open.update((ouvert) => !ouvert);
  }

  protected async copy(key: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.copied.set(key);
    clearTimeout(this.copieEnCours);
    this.copieEnCours = setTimeout(() => this.copied.set(null), 1800);
  }

  protected masked(token: string): string {
    return '•'.repeat(Math.min(token.length, 24));
  }
}
