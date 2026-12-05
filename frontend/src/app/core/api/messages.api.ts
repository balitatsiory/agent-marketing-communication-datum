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
  readonly last_message_at: string;
  readonly window_expires_at: string | null;
  readonly viewed: boolean;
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
}
