import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { PublicationFormat, PublicationStatus } from '../models/publication';
import { Page, PageQuery } from './page';

/** Liste générale, statistiques, import et options. Le cycle de vie : `publications-cycle.api.ts`. */

export interface AccountOptionDto {
  readonly id_social_accounts: number;
  readonly name: string;
}

export interface PlatformOptionDto {
  readonly code: string;
  readonly label: string;
  readonly accounts: readonly AccountOptionDto[];
}

export interface WebinarOptionDto {
  readonly id_webinars: number;
  readonly title: string;
  readonly status_code: 'draft' | 'scheduled' | 'past' | 'cancelled';
  readonly starts_at: string | null;
}

export interface WebinarRoleOptionDto {
  readonly code: string;
  readonly label: string;
}

/** Ce que l'écran de rédaction propose : réseaux raccordés, webinaires, rôles. */
export interface PublicationOptionsDto {
  /** Faux : approuver ne fait rien partir vers les réseaux. */
  readonly sending_enabled: boolean;
  readonly platforms: readonly PlatformOptionDto[];
  readonly webinars: readonly WebinarOptionDto[];
  readonly webinar_roles: readonly WebinarRoleOptionDto[];
}

/** « cycle » : créée dans IAGORA ; « platform » : post importé d'un réseau. */
export type PublicationSource = 'cycle' | 'platform';

export type PublicationPeriod = 'all' | '7d' | '30d' | '90d' | '365d';

export type PublicationApiSort = 'recent' | 'views' | 'reactions' | 'comments';

export interface PublicationSummaryDto {
  readonly id_publications: number;
  readonly source: PublicationSource;
  readonly social_post_id: number | null;
  readonly social_account_id: number | null;
  readonly account_display_name: string | null;
  readonly permalink: string | null;
  readonly media_url: string | null;
  readonly thumbnail_url: string | null;
  readonly title: string;
  readonly caption: string;
  readonly format_code: PublicationFormat;
  readonly status_code: PublicationStatus;
  readonly platform_codes: readonly string[];
  readonly hashtags: readonly string[];
  readonly scheduled_at: string | null;
  readonly published_at: string | null;
  readonly id_users_author: number;
  readonly author_name: string;
  readonly author_initials: string;
  readonly id_users_validator: number | null;
  readonly validator_name: string | null;
  readonly view_count: number;
  readonly reaction_count: number;
  readonly comment_count: number;
  readonly share_count: number;
  readonly last_synced_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface PublicationStatsDto {
  readonly total_publications: number;
  readonly total_deliveries: number;
  readonly total_views: number;
  readonly total_reactions: number;
  readonly total_comments: number;
  readonly total_shares: number;
  readonly withdrawn_count: number;
  readonly by_network: Readonly<Record<string, number>>;
  readonly by_status: Readonly<Record<string, number>>;
  readonly by_format: Readonly<Record<string, number>>;
  readonly by_source: Readonly<Record<string, number>>;
  readonly authors: readonly string[];
  readonly last_import_at: string | null;
  readonly connected_accounts_count: number;
}

export interface AccountImportItemDto {
  readonly id_social_accounts: number;
  readonly platform_code: string;
  readonly platform_label: string;
  readonly account_display_name: string;
  readonly ok: boolean;
  readonly imported_count: number;
  readonly total_fetched: number;
  readonly message: string;
}

export interface PublicationImportResultDto {
  readonly ok: boolean;
  readonly imported_count: number;
  readonly total_fetched: number;
  readonly accounts_processed: number;
  readonly last_import_at: string | null;
  readonly message: string;
  readonly results: readonly AccountImportItemDto[];
}

export interface PublicationListQuery extends PageQuery {
  readonly status?: string | readonly string[] | null;
  readonly network?: readonly string[] | null;
  readonly format?: readonly string[] | null;
  readonly source?: PublicationSource | null;
  readonly author?: string | null;
  readonly period?: PublicationPeriod | null;
  readonly include_withdrawn?: boolean;
  readonly q?: string | null;
  readonly sort?: PublicationApiSort;
}

@Injectable({ providedIn: 'root' })
export class PublicationsApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/publications`;

  options(): Promise<PublicationOptionsDto> {
    return firstValueFrom(this.http.get<PublicationOptionsDto>(`${this.base}/options`));
  }

  stats(): Promise<PublicationStatsDto> {
    return firstValueFrom(this.http.get<PublicationStatsDto>(`${this.base}/stats`));
  }

  importFromPlatforms(): Promise<PublicationImportResultDto> {
    return firstValueFrom(this.http.post<PublicationImportResultDto>(`${this.base}/import`, {}));
  }

  list(query: PublicationListQuery = {}): Promise<Page<PublicationSummaryDto>> {
    let params = new HttpParams();
    if (query.page) params = params.set('page', String(query.page));
    if (query.size) params = params.set('size', String(query.size));
    if (query.status) {
      const list = Array.isArray(query.status) ? query.status : [query.status];
      for (const s of list) params = params.append('status', s);
    }
    if (query.network) {
      for (const n of query.network) params = params.append('network', n);
    }
    if (query.format) {
      for (const f of query.format) params = params.append('format', f);
    }
    if (query.source) params = params.set('source', query.source);
    if (query.author) params = params.set('author', query.author);
    if (query.period && query.period !== 'all') params = params.set('period', query.period);
    if (query.include_withdrawn) params = params.set('include_withdrawn', 'true');
    if (query.q && query.q.trim()) params = params.set('q', query.q.trim());
    if (query.sort) params = params.set('sort', query.sort);
    return firstValueFrom(this.http.get<Page<PublicationSummaryDto>>(this.base, { params }));
  }
}
