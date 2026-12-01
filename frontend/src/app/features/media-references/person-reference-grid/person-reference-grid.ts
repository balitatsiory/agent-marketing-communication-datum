import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';

import { MeetingSpeakersApi, SpeakerDto } from '../../../core/api/meeting-speakers.api';
import { traduireErreurMedia } from '../../../core/models/media-reference';
import { speakerName, speakerSubtitle } from '../../../core/models/speaker';
import { Icon } from '../../../shared/icon/icon';
import { SpeakerAvatar } from '../../../shared/speaker-avatar/speaker-avatar';
import { SpeakerDescription } from '../speaker-description/speaker-description';

const ACCEPTED_LINK = /^https:\/\/\S+$/i;

/**
 * Les intervenants parmi les médias de référence : une carte par personne, avec
 * ou sans photo.
 *
 * La photo se donne par son lien : l'API copie l'image dans le stockage et la
 * déclare comme référence de nature « personne ».
 */
@Component({
  selector: 'app-person-reference-grid',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon, SpeakerAvatar, SpeakerDescription],
  templateUrl: './person-reference-grid.html',
  styleUrl: './person-reference-grid.scss',
})
export class PersonReferenceGrid {
  private readonly api = inject(MeetingSpeakersApi);

  readonly speakers = input.required<readonly SpeakerDto[]>();
  /** Saisir un lien demande les droits sur les références et sur les médias. */
  readonly canEdit = input(false);
  /** La description, elle, ne demande que le droit sur les références. */
  readonly canDescribe = input(false);

  readonly photoSaved = output<SpeakerDto>();
  readonly descriptionSaved = output<SpeakerDto>();
  readonly referenceOpened = output<number>();

  protected readonly name = speakerName;
  protected readonly subtitle = speakerSubtitle;

  protected readonly withoutPhoto = computed(
    () => this.speakers().filter((speaker) => !speaker.photo_url).length,
  );

  /** Liens saisis et non encore enregistrés, par personne. */
  private readonly drafts = signal<ReadonlyMap<number, string>>(new Map());
  private readonly errors = signal<ReadonlyMap<number, string>>(new Map());
  private readonly saving = signal<ReadonlySet<number>>(new Set());
  /** Personne dont on remplace la photo : son champ est alors affiché. */
  protected readonly replacing = signal<number | null>(null);

  protected draft(id: number): string {
    return this.drafts().get(id) ?? '';
  }

  protected errorOf(id: number): string | null {
    return this.errors().get(id) ?? null;
  }

  protected isSaving(id: number): boolean {
    return this.saving().has(id);
  }

  protected isValid(id: number): boolean {
    return ACCEPTED_LINK.test(this.draft(id).trim());
  }

  protected type(id: number, link: string): void {
    this.drafts.update((drafts) => new Map(drafts).set(id, link));
    // Le refus affiché portait sur le lien précédent.
    this.setError(id, null);
  }

  protected cancel(id: number): void {
    this.type(id, '');
    this.replacing.set(null);
  }

  protected webinarTitles(speaker: SpeakerDto): string {
    return speaker.webinars.map((webinar) => webinar.title).join('\n');
  }

  protected async save(speaker: SpeakerDto): Promise<void> {
    const id = speaker.id_meeting_speakers;
    if (this.isSaving(id)) return;
    if (!this.isValid(id)) {
      this.setError(id, 'L’adresse doit commencer par « https:// ».');
      return;
    }
    this.setSaving(id, true);
    this.setError(id, null);
    try {
      const saved = await this.api.setPhoto(id, this.draft(id).trim());
      this.type(id, '');
      if (this.replacing() === id) this.replacing.set(null);
      this.photoSaved.emit(saved);
    } catch (error) {
      this.setError(id, traduireErreurMedia(error));
    } finally {
      this.setSaving(id, false);
    }
  }

  private setError(id: number, message: string | null): void {
    this.errors.update((errors) => {
      const next = new Map(errors);
      if (message === null) next.delete(id);
      else next.set(id, message);
      return next;
    });
  }

  private setSaving(id: number, isSaving: boolean): void {
    this.saving.update((saving) => {
      const next = new Set(saving);
      if (isSaving) next.add(id);
      else next.delete(id);
      return next;
    });
  }
}
