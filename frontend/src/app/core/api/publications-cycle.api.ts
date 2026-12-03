import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { Page, PageQuery } from './page';

/**
 * Cycle de vie des publications sur les tables cibles (lot P2), sous `/publications-v2`.
 * Le préfixe est provisoire : il redevient `/publications` au lot P5.
 */

export interface CycleAuthorDto {
  readonly id_users: number;
  readonly name: string;
}

/** Une ligne de journal, de la publication ou d'un compte visé. */
export interface CycleEventDto {
  readonly id: number;
  readonly event_code: string;
  readonly event_label: string;
  readonly status_code: string;
  readonly status_label: string;
  readonly created_at: string;
  /** Vide : ni personne, le planificateur ou le réseau l'a écrit. */
  readonly author: CycleAuthorDto | null;
  readonly comment: string | null;
  readonly new_scheduled_at: string | null;
  readonly new_description: string | null;
  readonly error: Readonly<Record<string, unknown>> | null;
}

export interface CycleTargetDto {
  readonly id_publication_targets: number;
  readonly id_social_accounts: number;
  readonly account_name: string;
  readonly platform_code: string;
  readonly platform_label: string;
  readonly status_code: string;
  readonly status_label: string;
  readonly description: string | null;
  readonly scheduled_at: string | null;
  readonly id_generation_proposals: number | null;
  readonly id_social_posts: number | null;
  readonly events: readonly CycleEventDto[];
}

export interface CycleMediaDto {
  readonly id_media: number;
  readonly name: string;
  readonly kind: string;
  readonly position: number;
  readonly url: string | null;
}

export interface CycleSummaryDto {
  readonly id_publications: number;
  readonly title: string;
  readonly format_code: string;
  readonly status_code: string;
  readonly status_label: string;
  readonly author: CycleAuthorDto;
  readonly platform_codes: readonly string[];
  readonly first_scheduled_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

/** Gestes que le serveur permet à l'utilisateur connecté, pour cette publication. */
export type CycleAction =
  | 'comment'
  | 'edit'
  | 'submit'
  | 'edit_targets'
  | 'request_changes'
  | 'approve'
  | 'reject'
  | 'schedule'
  | 'reschedule'
  | 'retry'
  | 'cancel';

export interface CycleDetailDto extends CycleSummaryDto {
  /** À renvoyer à l'approbation : le serveur refuse (409) si la publication a changé depuis. */
  readonly version: number;
  readonly targets: readonly CycleTargetDto[];
  readonly media: readonly CycleMediaDto[];
  readonly events: readonly CycleEventDto[];
  readonly allowed_actions: readonly CycleAction[];
  /** Faux : même programmée, la publication ne part pas toute seule. */
  readonly sending_enabled: boolean;
}

export interface CycleTargetInput {
  readonly id_social_accounts: number;
  readonly description?: string | null;
  readonly scheduled_at?: string | null;
  readonly id_generation_proposals?: number | null;
}

export interface CycleCreateInput {
  readonly title: string;
  readonly format_code: string;
  readonly media_ids: readonly number[];
  readonly targets: readonly CycleTargetInput[];
  /** Vrai : envoyée à la validation tout de suite. Faux : brouillon. */
  readonly submit: boolean;
  /** Webinaire auquel rattacher la publication, avec le rôle qu'elle y joue (W3). */
  readonly id_webinars?: number | null;
  readonly webinar_role_code?: string | null;
}

export interface CycleUpdateInput {
  readonly title?: string;
  readonly format_code?: string;
  readonly media_ids?: readonly number[];
  readonly targets?: readonly CycleTargetInput[];
}

export interface CycleTargetUpdateInput {
  readonly description?: string | null;
  readonly scheduled_at?: string | null;
}

export interface CycleListQuery extends PageQuery {
  readonly status?: string | null;
  readonly mine?: boolean;
}

@Injectable({ providedIn: 'root' })
export class PublicationsCycleApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/publications-v2`;

  list(query: CycleListQuery = {}): Promise<Page<CycleSummaryDto>> {
    let params = new HttpParams();
    if (query.page) params = params.set('page', String(query.page));
    if (query.size) params = params.set('size', String(query.size));
    if (query.status) params = params.set('status', query.status);
    if (query.mine) params = params.set('mine', 'true');
    return firstValueFrom(this.http.get<Page<CycleSummaryDto>>(this.base, { params }));
  }

  get(id: number): Promise<CycleDetailDto> {
    return firstValueFrom(this.http.get<CycleDetailDto>(`${this.base}/${id}`));
  }

  create(payload: CycleCreateInput): Promise<CycleDetailDto> {
    return firstValueFrom(this.http.post<CycleDetailDto>(this.base, payload));
  }

  update(id: number, payload: CycleUpdateInput): Promise<CycleDetailDto> {
    return firstValueFrom(this.http.patch<CycleDetailDto>(`${this.base}/${id}`, payload));
  }

  updateTarget(
    id: number,
    idTarget: number,
    payload: CycleTargetUpdateInput,
  ): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.patch<CycleDetailDto>(`${this.base}/${id}/targets/${idTarget}`, payload),
    );
  }

  submit(id: number): Promise<CycleDetailDto> {
    return firstValueFrom(this.http.post<CycleDetailDto>(`${this.base}/${id}/submit`, {}));
  }

  requestChanges(id: number, comment: string): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.post<CycleDetailDto>(`${this.base}/${id}/request-changes`, { comment }),
    );
  }

  /** Refus définitif, avec un motif. */
  reject(id: number, comment: string): Promise<CycleDetailDto> {
    return firstValueFrom(this.http.post<CycleDetailDto>(`${this.base}/${id}/reject`, { comment }));
  }

  approve(id: number, version: number, comment?: string | null): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.post<CycleDetailDto>(`${this.base}/${id}/approve`, { version, comment }),
    );
  }

  /** Programme à la main une publication approuvée dont aucune date n'est à venir. */
  schedule(id: number, scheduledAt?: string | null): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.post<CycleDetailDto>(`${this.base}/${id}/schedule`, { scheduled_at: scheduledAt }),
    );
  }

  /** Annule avant l'envoi. Définitif. */
  cancel(id: number, comment?: string | null): Promise<CycleDetailDto> {
    return firstValueFrom(this.http.post<CycleDetailDto>(`${this.base}/${id}/cancel`, { comment }));
  }

  cancelTarget(id: number, idTarget: number, comment?: string | null): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.post<CycleDetailDto>(`${this.base}/${id}/targets/${idTarget}/cancel`, { comment }),
    );
  }

  retryTarget(id: number, idTarget: number): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.post<CycleDetailDto>(`${this.base}/${id}/targets/${idTarget}/retry`, {}),
    );
  }

  addComment(id: number, comment: string): Promise<CycleDetailDto> {
    return firstValueFrom(
      this.http.post<CycleDetailDto>(`${this.base}/${id}/comments`, { comment }),
    );
  }
}
