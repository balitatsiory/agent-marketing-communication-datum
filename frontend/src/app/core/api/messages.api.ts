import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';

export type MessagePlatform = 'facebook' | 'instagram';
export type MessageChannel = 'dm' | 'comment' | 'mention';
export type ConversationStatus = 'pending' | 'replied';
export type SendStatus = 'received' | 'sending' | 'sent' | 'failed';

export interface ConversationSummaryDto {
  readonly id: number;
  readonly platform: MessagePlatform;
  readonly channel: MessageChannel;
  readonly status: ConversationStatus;
  readonly account_name: string;
  readonly contact_name: string | null;
  readonly preview: string | null;
  readonly last_direction: 'in' | 'out' | null;
  readonly last_message_at: string;
  readonly window_expires_at: string | null;
  readonly viewed: boolean;
  readonly ai_draft_ready: boolean;
  readonly ai_tokens: number;
}

export interface MessageDto {
  readonly id: number;
  readonly direction: 'in' | 'out';
  readonly author_name: string | null;
  readonly body: string | null;
  readonly attachments: readonly { readonly type: string }[];
  readonly send_status: SendStatus;
  readonly send_error: string | null;
  readonly simulated: boolean;
  readonly occurred_at: string;
  readonly deleted: boolean;
}

export interface AiDraftDto {
  readonly status: 'done' | 'failed';
  readonly draft: string | null;
  readonly error_message: string | null;
  readonly model_id: string | null;
  readonly total_tokens: number;
  readonly cost_usd: number;
  readonly created_at: string;
  readonly outdated: boolean;
}

export interface ConversationDto extends ConversationSummaryDto {
  readonly messages: readonly MessageDto[];
  readonly ai: AiDraftDto | null;
  readonly max_length: number;
  readonly reply_blocked_reason: string | null;
}

export interface InboxCountsDto {
  readonly total: number;
  readonly pending: number;
  readonly replied: number;
  readonly dm: number;
  readonly comment: number;
  readonly mention: number;
  readonly facebook: number;
  readonly instagram: number;
}

export interface InboxPageDto {
  readonly items: readonly ConversationSummaryDto[];
  readonly total: number;
  readonly page: number;
  readonly size: number;
  readonly counts: InboxCountsDto;
  readonly simulation: boolean;
}

export interface InboxQuery {
  readonly status: ConversationStatus | null;
  readonly channel: MessageChannel | null;
  readonly platform: MessagePlatform | null;
  readonly q: string;
  readonly page: number;
}

export interface AnalyticsDto {
  readonly date_start: string;
  readonly date_end: string;
  readonly received_count: number;
  readonly sent_count: number;
  readonly failed_count: number;
  readonly opened_count: number;
  readonly replied_count: number;
  readonly reply_rate_pct: number | null;
  readonly pending_count: number;
  readonly avg_first_reply_minutes: number | null;
  readonly expired_unanswered_count: number;
  readonly ai: {
    readonly generated_count: number;
    readonly failed_count: number;
    readonly total_tokens: number;
    readonly avg_tokens: number;
    readonly total_cost_usd: number;
    readonly avg_cost_usd: number;
    readonly models: readonly { readonly model_id: string; readonly count: number }[];
  };
  readonly daily: {
    readonly labels: readonly string[];
    readonly received: readonly number[];
    readonly sent: readonly number[];
  };
  readonly by_platform: Readonly<Record<string, number>>;
  readonly by_channel: Readonly<Record<string, number>>;
}

export interface HistoryRowDto {
  readonly id: number;
  readonly platform: MessagePlatform;
  readonly channel: MessageChannel;
  readonly status: ConversationStatus;
  readonly contact_name: string | null;
  readonly handled_by: string | null;
  readonly first_received: string | null;
  readonly last_sent: string | null;
  readonly last_message_at: string;
}

export interface HistoryPageDto {
  readonly items: readonly HistoryRowDto[];
  readonly total: number;
  readonly page: number;
  readonly size: number;
}

export interface WebhookInfoDto {
  readonly callback_url: string;
  readonly is_public: boolean;
  readonly verify_token_configured: boolean;
  readonly verify_token: string | null;
  readonly can_see_verify_token: boolean;
  readonly app_secret_configured: boolean;
  readonly fields_page: readonly string[];
  readonly fields_instagram: readonly string[];
  readonly permissions: readonly { readonly topic: string; readonly permissions: readonly string[] }[];
  readonly subscribe_command: string;
  readonly simulation: boolean;
  readonly last_event_at: string | null;
  readonly events_24h: number;
  readonly events_unprocessed: number;
}

@Injectable({ providedIn: 'root' })
export class MessagesApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/messages/conversations`;

  list(query: InboxQuery): Promise<InboxPageDto> {
    let params = new HttpParams().set('page', String(query.page));
    if (query.status) params = params.set('status', query.status);
    if (query.channel) params = params.set('channel', query.channel);
    if (query.platform) params = params.set('platform', query.platform);
    if (query.q.trim()) params = params.set('q', query.q.trim());
    return firstValueFrom(this.http.get<InboxPageDto>(this.base, { params }));
  }

  get(id: number): Promise<ConversationDto> {
    return firstValueFrom(this.http.get<ConversationDto>(`${this.base}/${id}`));
  }

  markViewed(id: number): Promise<ConversationDto> {
    return firstValueFrom(this.http.post<ConversationDto>(`${this.base}/${id}/view`, {}));
  }

  reply(id: number, body: string): Promise<ConversationDto> {
    return firstValueFrom(this.http.post<ConversationDto>(`${this.base}/${id}/reply`, { body }));
  }

  retry(id: number, messageId: number): Promise<ConversationDto> {
    return firstValueFrom(
      this.http.post<ConversationDto>(`${this.base}/${id}/messages/${messageId}/retry`, {}),
    );
  }

  draft(id: number): Promise<ConversationDto> {
    return firstValueFrom(this.http.post<ConversationDto>(`${this.base}/${id}/ai-draft`, {}));
  }

  analytics(start: string, end: string): Promise<AnalyticsDto> {
    const params = new HttpParams().set('date_start', start).set('date_end', end);
    return firstValueFrom(
      this.http.get<AnalyticsDto>(`${environment.apiBaseUrl}/messages/analytics`, { params }),
    );
  }

  history(page: number, size: number): Promise<HistoryPageDto> {
    const params = new HttpParams().set('page', String(page)).set('size', String(size));
    return firstValueFrom(
      this.http.get<HistoryPageDto>(`${environment.apiBaseUrl}/messages/history`, { params }),
    );
  }

  webhook(): Promise<WebhookInfoDto> {
    return firstValueFrom(
      this.http.get<WebhookInfoDto>(`${environment.apiBaseUrl}/messages/webhook`),
    );
  }
}
