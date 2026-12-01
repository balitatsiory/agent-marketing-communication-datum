import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { Page } from './page';

export type SpeakerStatusCode = 'confirmed' | 'to_review';

/** Un intervenant tel qu'une fiche webinaire le porte. */
export interface SpeakerCardDto {
  readonly id_meeting_speakers: number;
  readonly full_name: string;
  readonly honorific: string | null;
  readonly organizations: readonly string[];
  readonly roles: readonly string[];
  readonly status_code: SpeakerStatusCode;
  readonly status_label: string;
  /** `null` tant qu'aucune photo n'est saisie. */
  readonly photo_url: string | null;
}

/** La fiche complète d'une personne, avec ses webinaires. */
export interface SpeakerDto extends SpeakerCardDto {
  readonly code: string;
  /** Présentation saisie à l'écran, distincte de la description de la photo. */
  readonly description: string | null;
  readonly name_variants: readonly string[];
  readonly is_name_partial: boolean;
  /** Référence média qui porte la photo. */
  readonly id_media_references: number | null;
  readonly id_media: number | null;
  readonly webinars: readonly { readonly id_webinars: number; readonly title: string }[];
}

const PAGE_SIZE = 200;

@Injectable({ providedIn: 'root' })
export class MeetingSpeakersApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/meeting-speakers`;

  /** Toutes les personnes, par ordre alphabétique : les écrans les filtrent sur place. */
  async listAll(): Promise<readonly SpeakerDto[]> {
    const speakers: SpeakerDto[] = [];
    for (let page = 1; ; page++) {
      const result = await firstValueFrom(
        this.http.get<Page<SpeakerDto>>(this.base, {
          params: { page: String(page), size: String(PAGE_SIZE) },
        }),
      );
      speakers.push(...result.items);
      if (page >= result.pages) return speakers;
    }
  }

  /** Enregistre la présentation de la personne ; un texte vide l'efface. */
  setDescription(idSpeaker: number, description: string): Promise<SpeakerDto> {
    return firstValueFrom(
      this.http.patch<SpeakerDto>(`${this.base}/${idSpeaker}`, { description }),
    );
  }

  /**
   * Donne à la personne l'image servie à cette adresse. L'API la copie dans le
   * stockage : la réponse porte l'adresse de la copie, pas celle saisie.
   */
  setPhoto(idSpeaker: number, url: string): Promise<SpeakerDto> {
    return firstValueFrom(
      this.http.post<SpeakerDto>(`${this.base}/${idSpeaker}/photo`, { url }),
    );
  }
}
