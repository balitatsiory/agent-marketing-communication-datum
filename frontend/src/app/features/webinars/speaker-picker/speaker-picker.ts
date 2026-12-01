import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  model,
  signal,
} from '@angular/core';

import { toApiError } from '../../../core/api/api-error';
import { MeetingSpeakersApi, SpeakerDto } from '../../../core/api/meeting-speakers.api';
import { matchesSpeaker, speakerName, speakerSubtitle } from '../../../core/models/speaker';
import { Icon } from '../../../shared/icon/icon';
import { SpeakerAvatar } from '../../../shared/speaker-avatar/speaker-avatar';

/**
 * Choix des intervenants d'un webinaire.
 *
 * L'ordre de sélection est l'ordre d'affichage sur la fiche.
 */
@Component({
  selector: 'app-speaker-picker',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon, SpeakerAvatar],
  templateUrl: './speaker-picker.html',
  styleUrl: './speaker-picker.scss',
})
export class SpeakerPicker {
  private readonly api = inject(MeetingSpeakersApi);

  readonly selected = model<readonly number[]>([]);

  protected readonly name = speakerName;
  protected readonly subtitle = speakerSubtitle;

  protected readonly speakers = signal<readonly SpeakerDto[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal<string | null>(null);
  protected readonly search = signal('');

  protected readonly results = computed(() =>
    this.speakers().filter((speaker) => matchesSpeaker(speaker, this.search())),
  );
  protected readonly chosen = computed(() => {
    const byId = new Map(this.speakers().map((s) => [s.id_meeting_speakers, s]));
    return this.selected().flatMap((id) => byId.get(id) ?? []);
  });
  private readonly selectedSet = computed(() => new Set(this.selected()));

  constructor() {
    void this.load();
  }

  protected async load(): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      this.speakers.set(await this.api.listAll());
    } catch (error) {
      this.error.set(toApiError(error).message);
    } finally {
      this.loading.set(false);
    }
  }

  protected isSelected(id: number): boolean {
    return this.selectedSet().has(id);
  }

  protected toggle(id: number): void {
    this.selected.update((ids) =>
      ids.includes(id) ? ids.filter((other) => other !== id) : [...ids, id],
    );
  }
}
