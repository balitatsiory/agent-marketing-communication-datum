import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { AiReasoningEffort } from './openrouter.api';
import { Page, PageQuery } from './page';

export type GenerationFormat =
  | 'reel'
  | 'video'
  | 'image'
  | 'carousel'
  | 'story'
  | 'document'
  | 'text';
export type GenerationRequestStatus = 'in_progress' | 'completed';
export type GenerationScheduleMode = 'now' | 'later';

/* ---------- listes de choix ---------- */

export interface GenerationToneDto {
  readonly id_tones: number;
  readonly code: string;
  readonly label: string;
}

export interface GenerationAngleDto {
  readonly id_generation_text_angles: number;
  readonly code: string;
  readonly label: string;
}

export interface GenerationLanguageDto {
  readonly id_languages: number;
  readonly code: string;
  readonly label: string;
}

export interface GenerationPublicationTypeDto {
  readonly id_publication_types: number;
  readonly code: string;
  readonly label: string;
  readonly description: string | null;
  readonly requires_event_dates: boolean;
  readonly requires_registration_url: boolean;
}

export interface GenerationPlatformDto {
  readonly code: string;
  readonly label: string;
  readonly account_names: readonly string[];
}

export interface GenerationWebinarDto {
  readonly id_webinars: number;
  readonly title: string;
  readonly starts_at: string | null;
  readonly registration_url: string | null;
}

export interface GenerationOptionsDto {
  readonly tones: readonly GenerationToneDto[];
  readonly angles: readonly GenerationAngleDto[];
  readonly languages: readonly GenerationLanguageDto[];
  readonly publication_types: readonly GenerationPublicationTypeDto[];
  readonly platforms: readonly GenerationPlatformDto[];
  readonly webinars: readonly GenerationWebinarDto[];
}

/* ---------- demande ---------- */

export interface GenerationRunDto {
  readonly id_generation_runs: number;
  readonly run_kind: 'text' | 'visual';
  readonly run_number: number;
  readonly status_code: 'pending' | 'running' | 'done' | 'failed' | 'cancelled';
  readonly status_label: string;
  readonly model_id: string | null;
  readonly reasoning_effort: string | null;
  readonly system_prompt_label: string | null;
  readonly template_prompt_label: string | null;
  readonly prompt_tokens: number | null;
  readonly completion_tokens: number | null;
  readonly total_tokens: number | null;
  readonly cost_usd: string | number | null;
  readonly latency_ms: number | null;
  readonly error_message: string | null;
  readonly created_by_name: string | null;
  readonly started_at: string;
  readonly finished_at: string | null;
}

export interface GenerationRunDetailDto extends GenerationRunDto {
  readonly rendered_system_prompt: string | null;
  readonly rendered_user_prompt: string | null;
  readonly variables_values: Readonly<Record<string, unknown>> | null;
}

export interface GenerationProposalDto {
  readonly id_generation_proposals: number;
  readonly platform_code: string;
  readonly id_generation_runs: number | null;
  readonly angle_label: string | null;
  readonly proposal_batch_number: number;
  readonly slot_number: number;
  readonly title: string;
  readonly initial_content: string;
  readonly edited_content: string | null;
  /** Texte retenu : corrigé s'il l'a été, sinon initial. */
  readonly content: string;
  readonly hashtags: readonly string[];
  readonly is_selected: boolean;
  readonly is_copy: boolean;
}

export interface GenerationVisualDto {
  readonly id_generation_visuals: number;
  readonly id_media: number;
  readonly url: string;
  readonly width: number | null;
  readonly height: number | null;
  readonly origin: 'ai' | 'imported';
  readonly version_number: number;
  readonly visual_batch_number: number;
  readonly slot_number: number;
  readonly id_generation_visuals_parent: number | null;
  readonly id_generation_runs: number | null;
  readonly retouch_prompt: string | null;
  readonly is_selected: boolean;
  readonly created_at: string;
}

export interface GenerationRequestDto {
  readonly id_generation_requests: number;
  readonly status: GenerationRequestStatus;
  readonly current_step: number;
  readonly id_users_created_by: number;
  readonly created_by_name: string | null;
  readonly format_code: GenerationFormat;
  readonly platform_codes: readonly string[];
  readonly reference_media_ids: readonly number[];
  readonly id_publication_types: number | null;
  readonly id_tones: number | null;
  readonly id_languages: number | null;
  readonly id_webinars: number | null;
  readonly webinar_title: string | null;
  readonly subject: string;
  readonly visual_description: string;
  readonly hashtags_min: number;
  readonly hashtags_max: number;
  readonly event_name: string | null;
  readonly event_starts_at: string | null;
  readonly registration_url: string | null;
  readonly target_audience: string | null;
  readonly duration_text: string | null;
  readonly schedule_mode: GenerationScheduleMode;
  readonly scheduled_at: string | null;
  readonly text_model_id: string | null;
  readonly text_reasoning_effort: AiReasoningEffort | null;
  readonly image_model_id: string | null;
  readonly image_reasoning_effort: AiReasoningEffort | null;
  readonly id_publications: number | null;
  readonly completed_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
  readonly can_edit: boolean;
  readonly total_cost_usd: string | number;
  readonly runs: readonly GenerationRunDto[];
  readonly proposals: readonly GenerationProposalDto[];
  readonly visuals: readonly GenerationVisualDto[];
}

/** Brief tel que l'écran l'écrit. Un champ absent reste tel quel ; `null` efface. */
export interface GenerationRequestPatch {
  readonly current_step?: number;
  readonly format_code?: GenerationFormat;
  readonly platform_codes?: readonly string[];
  readonly reference_media_ids?: readonly number[];
  readonly id_publication_types?: number | null;
  readonly id_tones?: number | null;
  readonly id_languages?: number | null;
  readonly id_webinars?: number | null;
  readonly subject?: string;
  readonly visual_description?: string;
  readonly hashtags_min?: number;
  readonly hashtags_max?: number;
  readonly event_name?: string | null;
  /** Heure murale sans fuseau (« 2027-01-12T18:30 »), gardée telle quelle. */
  readonly event_starts_at?: string | null;
  readonly registration_url?: string | null;
  readonly target_audience?: string | null;
  readonly duration_text?: string | null;
  readonly schedule_mode?: GenerationScheduleMode;
  /** Instant réel, avec fuseau (ISO 8601). */
  readonly scheduled_at?: string | null;
  readonly text_model_id?: string | null;
  readonly text_reasoning_effort?: AiReasoningEffort | null;
  readonly image_model_id?: string | null;
  readonly image_reasoning_effort?: AiReasoningEffort | null;
}

export interface GenerationRequestSummaryDto {
  readonly id_generation_requests: number;
  readonly status: GenerationRequestStatus;
  readonly current_step: number;
  readonly subject: string;
  readonly format_code: GenerationFormat;
  readonly platform_codes: readonly string[];
  readonly id_users_created_by: number;
  readonly created_by_name: string | null;
  readonly created_at: string;
  readonly updated_at: string;
  readonly runs_count: number;
  readonly failed_runs_count: number;
  readonly total_cost_usd: string | number;
  readonly models: readonly string[];
  readonly has_texts: boolean;
  readonly has_visual: boolean;
  readonly id_publications: number | null;
  readonly can_resume: boolean;
}

export interface GenerationHistoryQuery extends PageQuery {
  readonly scope?: 'mine' | 'all';
  readonly status?: GenerationRequestStatus | null;
  readonly q?: string | null;
  readonly format?: GenerationFormat | null;
}

export interface GenerationProposalPatch {
  readonly edited_content?: string | null;
  readonly hashtags?: readonly string[];
  readonly is_selected?: boolean;
}

export interface GenerationVisualInput {
  readonly mode: 'create' | 'retouch';
  readonly count?: number;
  readonly id_generation_visuals_parent?: number | null;
  readonly retouch_prompt?: string | null;
}

export interface GenerationVisualPreviewDto {
  readonly system_prompt_text: string;
  readonly user_prompt_text: string;
  readonly model_id: string | null;
  readonly model_name: string | null;
  readonly reasoning_effort: string | null;
  readonly system_prompt_label: string | null;
  readonly template_prompt_label: string | null;
  readonly reference_notes: readonly string[];
  readonly image_count: number;
  readonly unfilled_variables: readonly string[];
  readonly has_api_key: boolean;
}

export interface GenerationPublicationInput {
  readonly submit_for_validation?: boolean;
  readonly id_users_validator?: number | null;
}

@Injectable({ providedIn: 'root' })
export class GenerationApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/generation`;

  options(): Promise<GenerationOptionsDto> {
    return firstValueFrom(this.http.get<GenerationOptionsDto>(`${this.base}/options`));
  }

  /** Ouvre une demande ; sans rien saisir, reprend la demande vierge restée ouverte. */
  open(body: {
    format_code?: GenerationFormat;
    platform_codes?: readonly string[];
    subject?: string;
  } = {}): Promise<GenerationRequestDto> {
    return firstValueFrom(this.http.post<GenerationRequestDto>(`${this.base}/requests`, body));
  }

  get(id: number): Promise<GenerationRequestDto> {
    return firstValueFrom(this.http.get<GenerationRequestDto>(`${this.base}/requests/${id}`));
  }

  update(id: number, patch: GenerationRequestPatch): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.patch<GenerationRequestDto>(`${this.base}/requests/${id}`, patch),
    );
  }

  archive(id: number): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}/requests/${id}`));
  }

  history(query: GenerationHistoryQuery): Promise<Page<GenerationRequestSummaryDto>> {
    let params = new HttpParams();
    if (query.page) params = params.set('page', String(query.page));
    if (query.size) params = params.set('size', String(query.size));
    if (query.scope) params = params.set('scope', query.scope);
    if (query.status) params = params.set('status', query.status);
    if (query.q) params = params.set('q', query.q);
    if (query.format) params = params.set('format', query.format);
    return firstValueFrom(
      this.http.get<Page<GenerationRequestSummaryDto>>(`${this.base}/requests`, { params }),
    );
  }

  generateTexts(id: number): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.post<GenerationRequestDto>(`${this.base}/requests/${id}/texts`, {}),
    );
  }

  updateProposal(
    idProposal: number,
    patch: GenerationProposalPatch,
  ): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.patch<GenerationRequestDto>(`${this.base}/proposals/${idProposal}`, patch),
    );
  }

  copyProposalToAll(idProposal: number): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.post<GenerationRequestDto>(`${this.base}/proposals/${idProposal}/copy-to-all`, {}),
    );
  }

  previewVisual(id: number, input: GenerationVisualInput): Promise<GenerationVisualPreviewDto> {
    return firstValueFrom(
      this.http.post<GenerationVisualPreviewDto>(
        `${this.base}/requests/${id}/visuals/preview`,
        input,
      ),
    );
  }

  generateVisuals(id: number, input: GenerationVisualInput): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.post<GenerationRequestDto>(`${this.base}/requests/${id}/visuals`, input),
    );
  }

  importVisual(id: number, idMedia: number): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.post<GenerationRequestDto>(`${this.base}/requests/${id}/visuals/import`, {
        id_media: idMedia,
      }),
    );
  }

  selectVisual(idVisual: number): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.post<GenerationRequestDto>(`${this.base}/visuals/${idVisual}/select`, {}),
    );
  }

  createPublication(
    id: number,
    input: GenerationPublicationInput = {},
  ): Promise<GenerationRequestDto> {
    return firstValueFrom(
      this.http.post<GenerationRequestDto>(`${this.base}/requests/${id}/publication`, input),
    );
  }

  run(idRun: number): Promise<GenerationRunDetailDto> {
    return firstValueFrom(this.http.get<GenerationRunDetailDto>(`${this.base}/runs/${idRun}`));
  }
}
