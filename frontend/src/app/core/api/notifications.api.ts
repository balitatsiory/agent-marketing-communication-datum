import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { Page, PageQuery } from './page';

export type NotificationSourceScope = 'internal' | 'platform';

/** Code d'un type de `notification_event_types` : la liste vient de la base. */
export type NotificationTypeCode = string;

export type NotificationPriority = 'critical' | 'to_process' | 'info';

export interface NotificationTypeDto {
  readonly code: NotificationTypeCode;
  readonly label: string;
}

export interface NotificationDto {
  readonly id_notifications: number;
  readonly id_users_recipient: number;
  readonly id_users_actor: number | null;
  readonly actor_name: string | null;
  readonly actor_initials: string | null;
  readonly notification_type: NotificationTypeCode;
  readonly notification_type_label: string;
  readonly priority: NotificationPriority;
  readonly source_scope: NotificationSourceScope;
  readonly platform_code: string | null;
  readonly title: string;
  readonly body: string;
  readonly requires_action: boolean;
  readonly action_label: string | null;
  readonly action_url: string | null;
  readonly entity_type: string | null;
  readonly entity_id: number | null;
  readonly is_seen: boolean;
  readonly is_read: boolean;
  readonly is_archived: boolean;
  readonly read_at: string | null;
  readonly created_at: string;
}

export interface NotificationStatsDto {
  readonly total: number;
  readonly unread: number;
  readonly action_required: number;
  readonly internal_count: number;
  readonly platform_count: number;
  readonly archived: number;
  readonly types: readonly NotificationTypeDto[];
  readonly by_type: Readonly<Record<string, number>>;
  readonly by_platform: Readonly<Record<string, number>>;
  readonly pending_actions: readonly NotificationDto[];
}

export interface NotificationQuery extends PageQuery {
  readonly q?: string | null;
  readonly source?: NotificationSourceScope | null;
  readonly types?: readonly string[];
  readonly platforms?: readonly string[];
  readonly unread_only?: boolean;
  readonly requires_action?: boolean;
  readonly seen_only?: boolean;
  readonly archived?: boolean;
}

@Injectable({ providedIn: 'root' })
export class NotificationsApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/notifications`;

  list(query: NotificationQuery = {}): Promise<Page<NotificationDto>> {
    let params = new HttpParams();
    if (query.page) params = params.set('page', String(query.page));
    if (query.size) params = params.set('size', String(query.size));
    if (query.q?.trim()) params = params.set('q', query.q.trim());
    if (query.source) params = params.set('source', query.source);
    if (query.unread_only) params = params.set('unread_only', 'true');
    if (query.requires_action) params = params.set('requires_action', 'true');
    if (query.seen_only) params = params.set('seen_only', 'true');
    if (query.archived) params = params.set('archived', 'true');
    for (const t of query.types ?? []) {
      params = params.append('type', t);
    }
    for (const p of query.platforms ?? []) {
      params = params.append('platform', p);
    }
    return firstValueFrom(this.http.get<Page<NotificationDto>>(this.base, { params }));
  }

  stats(): Promise<NotificationStatsDto> {
    return firstValueFrom(this.http.get<NotificationStatsDto>(`${this.base}/stats`));
  }

  markRead(id: number): Promise<NotificationDto> {
    return firstValueFrom(this.http.post<NotificationDto>(`${this.base}/${id}/read`, {}));
  }

  markUnread(id: number): Promise<NotificationDto> {
    return firstValueFrom(this.http.post<NotificationDto>(`${this.base}/${id}/unread`, {}));
  }

  markAllRead(): Promise<{ readonly updated: number }> {
    return firstValueFrom(this.http.post<{ updated: number }>(`${this.base}/read-all`, {}));
  }

  /** Range sans supprimer : une notification n'est jamais effacée. */
  archive(id: number): Promise<NotificationDto> {
    return firstValueFrom(this.http.post<NotificationDto>(`${this.base}/${id}/archive`, {}));
  }

  unarchive(id: number): Promise<NotificationDto> {
    return firstValueFrom(this.http.post<NotificationDto>(`${this.base}/${id}/unarchive`, {}));
  }
}
