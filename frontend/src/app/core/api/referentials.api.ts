import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';

/** Un format de publication et ses bornes, tels que la base les décrit. */
export interface FormatDto {
  readonly code: string;
  readonly label: string;
  readonly min_media_count: number;
  readonly max_media_count: number;
  /** Natures de fichier acceptées : `image`, `video`, `document`. Vide : aucun média. */
  readonly accepted_media_kinds: readonly string[];
  readonly hint: string | null;
  readonly image_aspect_ratio: string | null;
  readonly is_enabled: boolean;
}

/** Ce qu'un réseau accepte. */
export interface PlatformFormatsDto {
  readonly code: string;
  readonly label: string;
  readonly format_codes: readonly string[];
  readonly max_caption_length: number | null;
  readonly is_enabled: boolean;
}

export interface FormatsDto {
  readonly formats: readonly FormatDto[];
  readonly platforms: readonly PlatformFormatsDto[];
}

@Injectable({ providedIn: 'root' })
export class ReferentialsApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/referentials`;

  formats(): Promise<FormatsDto> {
    return firstValueFrom(this.http.get<FormatsDto>(`${this.base}/formats`));
  }
}
