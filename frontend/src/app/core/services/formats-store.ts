import { Injectable, computed, inject, signal } from '@angular/core';

import { toApiError } from '../api/api-error';
import { FormatsDto, ReferentialsApi } from '../api/referentials.api';
import { PublicationFormat } from '../models/publication';

/** Nature d'un fichier importé. */
export type MediaKind = 'image' | 'video' | 'document';

/**
 * Bornes de médias d'un format. Elles vivent sur le format et non sur le couple réseau ×
 * format : un carrousel plafonne à dix médias sur tous les réseaux.
 */
export interface FormatBounds {
  readonly minMediaCount: number;
  readonly maxMediaCount: number;
  /** Natures de fichier acceptées. Vide pour un format sans média. */
  readonly accepts: readonly MediaKind[];
  /** Contrainte affichée sous le nom du format. */
  readonly hint: string;
}

/**
 * Formats, formats par réseau et limites de légende, lus depuis la base (`formats`,
 * `social_platform_formats`, `social_platforms.max_description_length`).
 *
 * Rien n'est écrit en dur : tant que la liste n'est pas arrivée, aucun format n'est proposé.
 */
@Injectable({ providedIn: 'root' })
export class FormatsStore {
  private readonly api = inject(ReferentialsApi);
  private loading: Promise<void> | null = null;

  private readonly data = signal<FormatsDto | null>(null);
  readonly error = signal<string | null>(null);
  readonly isLoaded = computed(() => this.data() !== null);

  /** Formats proposés, dans l'ordre d'affichage. */
  readonly formatCodes = computed<readonly PublicationFormat[]>(
    () =>
      (this.data()?.formats ?? [])
        .filter((format) => format.is_enabled)
        .map((format) => format.code) as PublicationFormat[],
  );

  readonly bounds = computed<Readonly<Partial<Record<PublicationFormat, FormatBounds>>>>(() => {
    const result: Partial<Record<PublicationFormat, FormatBounds>> = {};
    for (const format of this.data()?.formats ?? []) {
      result[format.code as PublicationFormat] = {
        minMediaCount: format.min_media_count,
        maxMediaCount: format.max_media_count,
        accepts: format.accepted_media_kinds as readonly MediaKind[],
        hint: format.hint ?? '',
      };
    }
    return result;
  });

  /** Charge la liste une seule fois ; un échec se retente au prochain appel. */
  load(): Promise<void> {
    if (this.loading) return this.loading;
    this.loading = this.api
      .formats()
      .then((data) => {
        this.data.set(data);
        this.error.set(null);
      })
      .catch((error: unknown) => {
        this.loading = null;
        this.error.set(
          `Impossible de charger les formats et les limites. ${toApiError(error).message}`,
        );
      });
    return this.loading;
  }

  hintOf(format: PublicationFormat): string {
    return this.bounds()[format]?.hint ?? '';
  }

  /** Ce réseau accepte-t-il ce format ? Un réseau non décrit n'est pas bloqué. */
  acceptsFormat(network: string, format: PublicationFormat): boolean {
    const platform = this.data()?.platforms.find((entry) => entry.code === network);
    if (!platform || platform.format_codes.length === 0) return this.isLoaded();
    return platform.format_codes.includes(format);
  }

  /** Longueur maximale d'une légende sur ce réseau ; `null` : pas de limite connue. */
  captionLimit(network: string): number | null {
    return this.data()?.platforms.find((entry) => entry.code === network)?.max_caption_length ?? null;
  }
}
