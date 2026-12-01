import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';

import { MeetingSpeakersApi, SpeakerDto } from '../../../core/api/meeting-speakers.api';
import { traduireErreurMedia } from '../../../core/models/media-reference';
import { speakerName } from '../../../core/models/speaker';
import { Icon } from '../../../shared/icon/icon';

/**
 * Description d'un intervenant : lue, puis saisie sur place.
 *
 * `compact` coupe un long texte à trois lignes, pour les cartes de la grille.
 *
 * Exemple : `<app-speaker-description [speaker]="s" [canEdit]="true" (saved)="update($event)" />`
 */
@Component({
  selector: 'app-speaker-description',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  templateUrl: './speaker-description.html',
  styleUrl: './speaker-description.scss',
})
export class SpeakerDescription {
  private readonly api = inject(MeetingSpeakersApi);
  private readonly field = viewChild<ElementRef<HTMLTextAreaElement>>('field');

  readonly speaker = input.required<SpeakerDto>();
  readonly canEdit = input(false);
  readonly compact = input(false);

  readonly saved = output<SpeakerDto>();

  protected readonly name = speakerName;
  protected readonly editing = signal(false);
  protected readonly draft = signal('');
  protected readonly saving = signal(false);
  protected readonly error = signal<string | null>(null);

  /** Personne dont la saisie a commencé : le brouillon ne s'enregistre que pour elle. */
  private editedId: number | null = null;

  constructor() {
    effect(() => this.field()?.nativeElement.focus());
    // Un autre intervenant à l'écran : le brouillon ne le concerne pas.
    effect(() => {
      const id = this.speaker().id_meeting_speakers;
      untracked(() => {
        if (this.editing() && this.editedId !== id) this.editing.set(false);
      });
    });
  }

  protected edit(): void {
    this.editedId = this.speaker().id_meeting_speakers;
    this.draft.set(this.speaker().description ?? '');
    this.error.set(null);
    this.editing.set(true);
  }

  protected cancel(): void {
    if (!this.saving()) this.editing.set(false);
  }

  /**
   * Les flèches et Échap pilotent la fenêtre de détail : dans le champ, elles
   * ne doivent ni changer de référence ni fermer la fenêtre.
   */
  protected onKey(event: KeyboardEvent): void {
    if (!['ArrowLeft', 'ArrowRight', 'Escape'].includes(event.key)) return;
    event.stopPropagation();
    if (event.key === 'Escape') this.cancel();
  }

  protected async save(): Promise<void> {
    if (this.saving() || !this.editing() || this.editedId === null) return;
    this.saving.set(true);
    this.error.set(null);
    try {
      const updated = await this.api.setDescription(this.editedId, this.draft().trim());
      this.editing.set(false);
      this.saved.emit(updated);
    } catch (error) {
      this.error.set(traduireErreurMedia(error));
    } finally {
      this.saving.set(false);
    }
  }
}
