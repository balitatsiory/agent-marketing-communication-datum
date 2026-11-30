import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { SpeakerCardDto } from '../../../core/api/meeting-speakers.api';
import { speakerName } from '../../../core/models/speaker';
import { SpeakerAvatar } from '../../../shared/speaker-avatar/speaker-avatar';

const AVATARS_SHOWN = 5;
const NAMES_SHOWN = 3;

/** Intervenants d'un webinaire en une ligne : portraits superposés et premiers noms. */
@Component({
  selector: 'app-speaker-strip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [SpeakerAvatar],
  host: { '[title]': 'allNames()' },
  template: `
    <span class="faces">
      @for (speaker of faces(); track speaker.id_meeting_speakers) {
        <app-speaker-avatar size="sm" [name]="speaker.full_name" [photoUrl]="speaker.photo_url" />
      }
    </span>
    <span class="names">
      <span class="sr-only">Intervenants : </span>{{ names() }}
      @if (hidden() > 0) {
        <b>+ {{ hidden() }} {{ hidden() > 1 ? 'autres' : 'autre' }}</b>
      }
    </span>
  `,
  styles: `
    :host {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .faces {
      display: flex;
      flex: none;
    }
    .faces app-speaker-avatar {
      box-shadow: 0 0 0 2px var(--surface);
    }
    .faces app-speaker-avatar + app-speaker-avatar {
      margin-left: -7px;
    }
    .names {
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      font-size: 11.5px;
      color: var(--ink-2);
    }
  `,
})
export class SpeakerStrip {
  readonly speakers = input.required<readonly SpeakerCardDto[]>();

  protected readonly faces = computed(() => this.speakers().slice(0, AVATARS_SHOWN));
  protected readonly names = computed(() =>
    this.speakers().slice(0, NAMES_SHOWN).map(speakerName).join(', '),
  );
  protected readonly hidden = computed(() => Math.max(0, this.speakers().length - NAMES_SHOWN));
  protected readonly allNames = computed(() => this.speakers().map(speakerName).join(', '));
}
