import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';

import { NewsletterSendDto } from '../../../core/api/newsletter.api';
import { Icon } from '../../../shared/icon/icon';
import { sendStatusClass } from '../../newsletter/send-status';

/**
 * Onglet « Envois » d'une fiche : ce qui partira, puis ce qui est parti ou a été annulé.
 *
 * Consultation seule : annuler ou relancer se fait dans la Boîte d'envois, où « Voir » mène.
 */
@Component({
  selector: 'app-webinar-sends',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, RouterLink, Icon],
  templateUrl: './webinar-sends.html',
  styleUrl: './webinar-sends.scss',
})
export class WebinarSends {
  readonly webinarId = input.required<number>();
  /** `null` : pas encore lus. */
  readonly sends = input.required<readonly NewsletterSendDto[] | null>();
  /** Total connu du serveur : la liste peut n'en montrer qu'une partie. */
  readonly total = input(0);
  readonly loading = input(false);
  readonly canSend = input(false);
  /** Faux : le serveur ne fait pas partir les programmés. `null` : inconnu. */
  readonly automaticSending = input<boolean | null>(null);
  readonly refresh = output<void>();

  protected readonly statusClass = sendStatusClass;

  /** Le plus proche d'abord. */
  protected readonly planned = computed(() =>
    (this.sends() ?? [])
      .filter((envoi) => envoi.status_code === 'scheduled')
      .sort((a, b) => instant(a) - instant(b)),
  );

  /** Le plus récent d'abord. */
  protected readonly history = computed(() =>
    (this.sends() ?? [])
      .filter((envoi) => envoi.status_code !== 'scheduled')
      .sort((a, b) => instant(b) - instant(a)),
  );

  protected readonly groups = computed(() => [
    {
      title: 'Programmés',
      empty: 'Aucun envoi programmé.',
      sends: this.planned(),
    },
    {
      title: 'Historique',
      empty: 'Aucun message n’a encore été envoyé pour ce webinaire.',
      sends: this.history(),
    },
  ]);

  protected when(envoi: NewsletterSendDto): string {
    return dateOf(envoi);
  }

  protected origin(envoi: NewsletterSendDto): string {
    if (envoi.is_registration_confirmation) return 'Confirmations d’inscription, automatiques';
    if (!envoi.is_manual) return 'Rappel automatique';
    return envoi.created_by_name ? `À la main · ${envoi.created_by_name}` : 'À la main';
  }

  protected recipients(envoi: NewsletterSendDto): string {
    if (envoi.status_code === 'scheduled') {
      return envoi.is_webinar_audience
        ? 'Les inscrits au moment du départ'
        : `${envoi.recipient_count} adresse(s)`;
    }
    if (envoi.recipient_count === 0) return '—';
    return `${envoi.delivered_count} remis sur ${envoi.recipient_count}`;
  }
}

/** Date qui compte pour la ligne : prévue tant que rien n'est parti. */
function dateOf(envoi: NewsletterSendDto): string {
  if (envoi.status_code === 'scheduled') return envoi.scheduled_at ?? envoi.created_at;
  return envoi.sent_at ?? envoi.scheduled_at ?? envoi.created_at;
}

function instant(envoi: NewsletterSendDto): number {
  return new Date(dateOf(envoi)).getTime();
}
