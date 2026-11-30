import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { Page } from './page';

export type MessagePlatform = 'instagram' | 'facebook';
export type MessageChannel = 'dm' | 'comment' | 'mention';
export type ConversationStatus = 'pending' | 'replied';
export type AiDraftState = 'none' | 'generating' | 'ready' | 'error';

export interface AiSourceDto {
  readonly title: string;
  readonly section: string;
}

export interface AiDraftDto {
  readonly model_used: string;
  readonly generated_at: string;
  readonly confidence: number;
  readonly tokens_used: number;
  readonly cost_usd: number;
  readonly sources: readonly AiSourceDto[];
  readonly draft: string;
}

export interface ConversationMessageDto {
  readonly id_conversation_messages: number;
  readonly sender_type: 'user' | 'agent';
  readonly sender_name: string | null;
  readonly body: string;
  readonly is_comment: boolean;
  readonly sent_via_meta: boolean;
  readonly meta_error: string | null;
  readonly created_at: string;
}

export interface ConversationDto {
  readonly id_message_conversations: number;
  readonly external_thread_id: string | null;
  readonly platform: MessagePlatform;
  readonly channel: MessageChannel;
  readonly status: ConversationStatus;
  readonly contact_name: string;
  readonly contact_handle: string | null;
  readonly contact_initials: string;
  readonly avatar_tone: string;
  readonly internal_viewed: boolean;
  readonly assigned_agent_name: string | null;
  readonly origin_code: string;
  readonly origin_label: string;
  readonly window_duration_seconds: number;
  readonly window_expires_at: string;
  readonly ai_state: AiDraftState;
  readonly ai_data: AiDraftDto | null;
  readonly first_replied_at: string | null;
  readonly last_message_at: string;
  readonly created_at: string;
  readonly messages: readonly ConversationMessageDto[];
}

export interface InboxCountsDto {
  readonly total: number;
  readonly pending: number;
  readonly replied: number;
  readonly dm: number;
  readonly comment: number;
  readonly mention: number;
  readonly instagram: number;
  readonly facebook: number;
}

export interface InboxResponseDto {
  readonly items: readonly ConversationDto[];
  readonly counts: InboxCountsDto;
  readonly synced_at: string;
}

export interface SyncResultDto {
  readonly synced_at: string;
  readonly accounts_checked: number;
  readonly imported_count: number;
  readonly message: string;
}

export interface AnalyticsModelOptionDto {
  readonly model_id: string;
  readonly label: string;
  readonly rate_per_million: number;
}

export interface DailySeriesDto {
  readonly labels: readonly string[];
  readonly received: readonly number[];
  readonly replied: readonly number[];
}

export interface PlatformBreakdownDto {
  readonly instagram_count: number;
  readonly instagram_pct: number;
  readonly facebook_count: number;
  readonly facebook_pct: number;
}

export interface OriginBreakdownDto {
  readonly organic_24h: number;
  readonly click_to_direct_7d: number;
  readonly comment_private_reply_7d: number;
}

export interface MessagesAnalyticsDto {
  readonly date_start: string;
  readonly date_end: string;
  readonly selected_model_id: string;
  readonly received_count: number;
  readonly replied_count: number;
  readonly pending_count: number;
  readonly reply_rate_pct: number;
  readonly total_tokens: number;
  readonly avg_tokens_per_gen: number;
  readonly noise_skipped_count: number;
  readonly saved_tokens_pct: number;
  readonly total_cost_usd: number;
  readonly avg_cost_usd: number;
  readonly avg_first_reply_minutes: number;
  readonly meta_compliance_pct: number;
  readonly meta_error_10_count: number;
  readonly daily_series: DailySeriesDto;
  readonly platform_breakdown: PlatformBreakdownDto;
  readonly origin_breakdown: OriginBreakdownDto;
  readonly available_models: readonly AnalyticsModelOptionDto[];
}

export interface ConversationHistoryItemDto {
  readonly id_message_conversations: number;
  readonly contact_name: string;
  readonly platform: MessagePlatform;
  readonly channel: MessageChannel;
  readonly status: ConversationStatus;
  readonly assigned_agent_name: string | null;
  readonly first_user_message: string;
  readonly last_agent_message: string | null;
  readonly last_message_at: string;
}

export interface InboxQuery {
  readonly status?: 'all' | ConversationStatus;
  readonly channel?: 'all' | MessageChannel;
  readonly platform?: 'all' | MessagePlatform;
  readonly q?: string;
}

export interface AnalyticsQuery {
  readonly date_start?: string;
  readonly date_end?: string;
  readonly model_id?: string;
}

@Injectable({ providedIn: 'root' })
export class MessagesApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/messages`;

  listConversations(query: InboxQuery = {}): Promise<InboxResponseDto> {
    let params = new HttpParams();
    if (query.status && query.status !== 'all') params = params.set('status', query.status);
    if (query.channel && query.channel !== 'all') params = params.set('channel', query.channel);
    if (query.platform && query.platform !== 'all') params = params.set('platform', query.platform);
    if (query.q?.trim()) params = params.set('q', query.q.trim());
    return firstValueFrom(this.http.get<InboxResponseDto>(`${this.base}/conversations`, { params }));
  }

  markViewed(id: number): Promise<ConversationDto> {
    return firstValueFrom(this.http.post<ConversationDto>(`${this.base}/conversations/${id}/view`, {}));
  }

  sendReply(id: number, body: string): Promise<ConversationDto> {
    return firstValueFrom(
      this.http.post<ConversationDto>(`${this.base}/conversations/${id}/reply`, { body }),
    );
  }

  generateAiDraft(id: number, modelId?: string): Promise<ConversationDto> {
    return firstValueFrom(
      this.http.post<ConversationDto>(`${this.base}/conversations/${id}/ai-draft`, {
        model_id: modelId ?? null,
      }),
    );
  }

  simulateIncoming(): Promise<ConversationDto> {
    return firstValueFrom(this.http.post<ConversationDto>(`${this.base}/simulate-incoming`, {}));
  }

  syncMeta(): Promise<SyncResultDto> {
    return firstValueFrom(this.http.post<SyncResultDto>(`${this.base}/sync`, {}));
  }

  getAnalytics(query: AnalyticsQuery = {}): Promise<MessagesAnalyticsDto> {
    let params = new HttpParams();
    if (query.date_start) params = params.set('date_start', query.date_start);
    if (query.date_end) params = params.set('date_end', query.date_end);
    if (query.model_id) params = params.set('model_id', query.model_id);
    return firstValueFrom(this.http.get<MessagesAnalyticsDto>(`${this.base}/analytics`, { params }));
  }

  getHistory(page = 1, size = 5): Promise<Page<ConversationHistoryItemDto>> {
    const params = new HttpParams().set('page', String(page)).set('size', String(size));
    return firstValueFrom(
      this.http.get<Page<ConversationHistoryItemDto>>(`${this.base}/history`, { params }),
    );
  }
}
