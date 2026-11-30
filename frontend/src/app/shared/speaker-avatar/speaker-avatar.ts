import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';

import { speakerInitials } from '../../core/models/speaker';

/**
 * Portrait rond d'un intervenant, ou ses initiales tant qu'il n'a pas de photo.
 *
 * Décoratif : le nom est toujours écrit à côté, ou porté par l'infobulle du
 * conteneur.
 *
 * Exemple : `<app-speaker-avatar name="Serge Miranda" [photoUrl]="url" size="lg" />`
 */
@Component({
  selector: 'app-speaker-avatar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    'aria-hidden': 'true',
    '[class.is-large]': "size() === 'lg'",
    '[class.is-small]': "size() === 'sm'",
  },
  template: `
    @if (photo(); as url) {
      <img [src]="url" alt="" loading="lazy" referrerpolicy="no-referrer" (error)="failed.set(url)" />
    } @else {
      {{ initials() }}
    }
  `,
  styles: `
    :host {
      --size: 34px;
      width: var(--size);
      height: var(--size);
      flex: none;
      display: inline-grid;
      place-items: center;
      overflow: hidden;
      border-radius: 50%;
      background: var(--accent-soft);
      color: var(--accent-deep);
      font-size: calc(var(--size) * 0.34);
      font-weight: var(--w-bold);
    }
    :host(.is-small) {
      --size: 24px;
    }
    :host(.is-large) {
      --size: 96px;
    }
    img {
      width: 100%;
      height: 100%;
      object-fit: cover;
    }
  `,
})
export class SpeakerAvatar {
  readonly name = input.required<string>();
  readonly photoUrl = input<string | null>(null);
  readonly size = input<'sm' | 'md' | 'lg'>('md');

  /** Adresse qui n'a pas chargé : les initiales reprennent sa place. */
  protected readonly failed = signal<string | null>(null);
  protected readonly photo = computed(() =>
    this.photoUrl() === this.failed() ? null : this.photoUrl(),
  );
  protected readonly initials = computed(() => speakerInitials(this.name()));
}
