import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../../../environments/environment';
import { Page, PageQuery } from './page';

/** Les noms de champs sont ceux du backend, sans traduction. */
export type MailTemplateStatus = 'draft' | 'published';

export interface MailCategoryDto {
  readonly code: string;
  readonly label: string;
  readonly note: string;
  readonly sort_order: number;
}

export interface SendStatusDto {
  readonly code: string;
  readonly label: string;
  readonly sort_order: number;
}

export interface MailTemplateDto {
  readonly id_mail_templates: number;
  readonly category_code: string;
  readonly category_label: string;
  readonly category_note: string;
  readonly name: string;
  readonly subject: string;
  readonly preheader: string | null;
  readonly body_html: string;
  readonly variables: readonly string[];
  /** Variables à renseigner pour envoyer ce modèle (sans la coquille ni le prénom). */
  readonly variables_to_fill: readonly string[];
  /** La version qui partirait salue chacun par son prénom. */
  readonly uses_first_name: boolean;
  readonly status: MailTemplateStatus;
  readonly version_label: string;
  readonly latest_version: number;
  readonly in_service_version: number | null;
  readonly language: string;
  readonly languages: readonly string[];
  /** Délais de rappel, en minutes avant la séance. */
  readonly reminder_minutes: readonly number[];
  readonly is_standard: boolean;
  readonly usage_count: number;
  readonly created_by_name: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface MailTemplateCreate {
  readonly category_code: string;
  readonly name: string;
  readonly subject: string;
  readonly preheader?: string | null;
  readonly body_html: string;
  readonly status?: MailTemplateStatus;
}

export interface MailTemplateUpdate {
  readonly category_code?: string;
  readonly name?: string;
  readonly subject?: string;
  readonly preheader?: string | null;
  readonly body_html?: string;
  readonly status?: MailTemplateStatus;
  readonly change_note?: string | null;
  /** Langue du texte donné. */
  readonly language_code?: string;
}

export interface MailTemplateVersionDto {
  readonly id_mail_template_versions: number;
  readonly version_number: number;
  readonly label: string;
  readonly is_in_service: boolean;
  readonly languages: readonly string[];
  readonly subject: string;
  readonly change_note: string | null;
  readonly author_name: string | null;
  readonly created_at: string;
}

export interface MailTemplatePreviewDto {
  readonly subject: string;
  readonly preheader: string;
  readonly html: string;
  readonly text: string;
  readonly variables: readonly string[];
  readonly missing_variables: readonly string[];
}

export interface NewsletterRecipientDto {
  readonly email: string;
  readonly display_name: string | null;
  readonly is_delivered: boolean;
  readonly error_message: string | null;
  readonly sent_at: string | null;
  readonly attempts: number;
  readonly is_rejected: boolean;
  readonly retry_after: string | null;
  /** Départ en cours chez le serveur d'envoi. */
  readonly sending_until: string | null;
}

export interface NewsletterSendDto {
  readonly id_newsletter_sends: number;
  readonly category_code: string;
  readonly category_label: string;
  readonly status_code: string;
  readonly status_label: string;
  readonly subject: string;
  readonly event_title: string | null;
  readonly template_name: string;
  readonly template_version: string;
  readonly id_mail_templates: number | null;
  readonly id_email_accounts: number;
  readonly account_label: string;
  readonly account_from_email: string;
  readonly recipient_count: number;
  readonly delivered_count: number;
  readonly bounce_count: number;
  readonly delivery_rate: number;
  readonly failure_note: string | null;
  readonly scheduled_at: string | null;
  readonly sent_at: string | null;
  readonly created_by_name: string | null;
  readonly created_at: string;
  readonly id_webinars: number | null;
  readonly is_manual: boolean;
  readonly is_registration_confirmation: boolean;
  readonly is_webinar_audience: boolean;
}

export interface NewsletterSendHistoryDto {
  readonly status_code: string;
  readonly status_label: string;
  readonly created_at: string;
  readonly author_name: string | null;
  readonly comment: string | null;
}

export interface NewsletterSendDetailDto extends NewsletterSendDto {
  readonly recipients: readonly NewsletterRecipientDto[];
  readonly history: readonly NewsletterSendHistoryDto[];
  readonly can_cancel: boolean;
  readonly can_retry: boolean;
  /** Adresses écartées parce que désabonnées. */
  readonly excluded_unsubscribed: number;
}

export interface NewsletterSettingsDto {
  readonly simulation: boolean;
  readonly automatic_sending: boolean;
  readonly simulation_folder: string | null;
}

export interface NewsletterCountDto {
  readonly code: string;
  readonly label: string;
  readonly count: number;
}

export interface NewsletterStatsDto {
  readonly sends: number;
  readonly attempted: number;
  readonly targeted: number;
  readonly delivered: number;
  readonly bounced: number;
  readonly delivery_rate: number;
  readonly needing_attention: number;
  readonly by_category: readonly NewsletterCountDto[];
  readonly by_status: readonly NewsletterCountDto[];
  readonly computed_at: string;
}

export interface NewsletterSendCreate {
  readonly id_mail_templates: number;
  readonly id_email_accounts?: number | null;
  readonly event_title?: string | null;
  /** Webinaire dont le serveur tire titre, date, heure, durée et liens (les valeurs saisies priment). */
  readonly id_webinars?: number | null;
  readonly recipients?: readonly { email: string; display_name?: string | null }[];
  /** `prenom` sert de valeur par défaut aux destinataires sans nom. */
  readonly variables?: Record<string, string>;
  /** Tous les inscrits du webinaire, pris au moment de l'envoi. */
  readonly webinar_audience?: boolean;
  /** Vide : tout de suite. */
  readonly scheduled_at?: string | null;
}

/** Valeurs de message qu'un webinaire fournit : seulement celles qu'il connaît. */
export interface WebinarVariablesDto {
  readonly variables: Record<string, string>;
}

/** Ce qu'il reste à annoncer aux inscrits d'un webinaire : rien quand `kind` est vide. */
export interface WebinarNoticeDto {
  readonly kind: 'reschedule' | 'cancellation' | null;
  readonly recipient_count: number;
  readonly id_mail_templates: number | null;
  readonly variables: Record<string, string> | null;
}

/** Filtres de la boîte d'envois. `id_email_accounts` vide = tous les comptes. */
export interface SendQuery extends PageQuery {
  readonly id_email_accounts?: number | null;
  readonly category_code?: string | null;
  readonly status_code?: string | null;
  readonly search?: string | null;
  readonly id_webinars?: number | null;
}

@Injectable({ providedIn: 'root' })
export class NewsletterApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${environment.apiBaseUrl}/newsletter`;

  categories(): Promise<readonly MailCategoryDto[]> {
    return firstValueFrom(this.http.get<MailCategoryDto[]>(`${this.base}/categories`));
  }

  sendStatuses(): Promise<readonly SendStatusDto[]> {
    return firstValueFrom(this.http.get<SendStatusDto[]>(`${this.base}/send-statuses`));
  }

  // ---------------------------------------------------------------- modèles

  templates(query: PageQuery & { category_code?: string | null; status?: string | null; search?: string | null } = {}): Promise<Page<MailTemplateDto>> {
    let params = new HttpParams()
      .set('page', String(query.page ?? 1))
      .set('size', String(query.size ?? 50));
    if (query.category_code) params = params.set('category_code', query.category_code);
    if (query.status) params = params.set('status', query.status);
    if (query.search) params = params.set('search', query.search);
    return firstValueFrom(
      this.http.get<Page<MailTemplateDto>>(`${this.base}/mail-templates`, { params }),
    );
  }

  template(id: number, language = 'fr'): Promise<MailTemplateDto> {
    return firstValueFrom(
      this.http.get<MailTemplateDto>(`${this.base}/mail-templates/${id}`, {
        params: new HttpParams().set('language', language),
      }),
    );
  }

  createTemplate(donnees: MailTemplateCreate): Promise<MailTemplateDto> {
    return firstValueFrom(
      this.http.post<MailTemplateDto>(`${this.base}/mail-templates`, donnees),
    );
  }

  updateTemplate(id: number, donnees: MailTemplateUpdate): Promise<MailTemplateDto> {
    return firstValueFrom(
      this.http.patch<MailTemplateDto>(`${this.base}/mail-templates/${id}`, donnees),
    );
  }

  archiveTemplate(id: number): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}/mail-templates/${id}`));
  }

  /** Installe les cinq modèles standards. Sans effet sur ceux qui existent déjà. */
  installStandards(): Promise<readonly MailTemplateDto[]> {
    return firstValueFrom(
      this.http.post<MailTemplateDto[]>(`${this.base}/mail-templates/install-standards`, {}),
    );
  }

  versions(id: number): Promise<readonly MailTemplateVersionDto[]> {
    return firstValueFrom(
      this.http.get<MailTemplateVersionDto[]>(`${this.base}/mail-templates/${id}/versions`),
    );
  }

  preview(id: number, variables: Record<string, string> = {}): Promise<MailTemplatePreviewDto> {
    return firstValueFrom(
      this.http.post<MailTemplatePreviewDto>(`${this.base}/mail-templates/${id}/preview`, {
        variables,
      }),
    );
  }

  activateVersion(id: number, version: number): Promise<MailTemplateDto> {
    return firstValueFrom(
      this.http.post<MailTemplateDto>(
        `${this.base}/mail-templates/${id}/versions/${version}/activate`,
        {},
      ),
    );
  }

  setReminders(id: number, minutes: readonly number[]): Promise<MailTemplateDto> {
    return firstValueFrom(
      this.http.put<MailTemplateDto>(`${this.base}/mail-templates/${id}/reminders`, { minutes }),
    );
  }

  // ---------------------------------------------------------------- envois

  settings(): Promise<NewsletterSettingsDto> {
    return firstValueFrom(this.http.get<NewsletterSettingsDto>(`${this.base}/settings`));
  }

  cancelSend(id: number, comment: string | null): Promise<NewsletterSendDetailDto> {
    return firstValueFrom(
      this.http.post<NewsletterSendDetailDto>(`${this.base}/sends/${id}/cancel`, { comment }),
    );
  }

  retrySend(id: number): Promise<NewsletterSendDetailDto> {
    return firstValueFrom(
      this.http.post<NewsletterSendDetailDto>(`${this.base}/sends/${id}/retry`, {}),
    );
  }

  // ------------------------------------------------------- désinscription (public)

  private unsubscribeUrl(token: string): string {
    return `${environment.apiBaseUrl}/public/unsubscribe/${encodeURIComponent(token)}`;
  }

  unsubscription(token: string): Promise<{ is_unsubscribed: boolean }> {
    return firstValueFrom(
      this.http.get<{ is_unsubscribed: boolean }>(this.unsubscribeUrl(token)),
    );
  }

  unsubscribe(token: string): Promise<{ is_unsubscribed: boolean }> {
    return firstValueFrom(
      this.http.post<{ is_unsubscribed: boolean }>(this.unsubscribeUrl(token), {}),
    );
  }

  resubscribe(token: string): Promise<{ is_unsubscribed: boolean }> {
    return firstValueFrom(
      this.http.post<{ is_unsubscribed: boolean }>(`${this.unsubscribeUrl(token)}/resubscribe`, {}),
    );
  }


  sends(query: SendQuery = {}): Promise<Page<NewsletterSendDto>> {
    let params = new HttpParams()
      .set('page', String(query.page ?? 1))
      .set('size', String(query.size ?? 20));
    if (query.id_email_accounts) {
      params = params.set('id_email_accounts', String(query.id_email_accounts));
    }
    if (query.category_code) params = params.set('category_code', query.category_code);
    if (query.status_code) params = params.set('status_code', query.status_code);
    if (query.search) params = params.set('search', query.search);
    if (query.id_webinars) params = params.set('id_webinars', String(query.id_webinars));
    return firstValueFrom(this.http.get<Page<NewsletterSendDto>>(`${this.base}/sends`, { params }));
  }

  send(id: number): Promise<NewsletterSendDetailDto> {
    return firstValueFrom(this.http.get<NewsletterSendDetailDto>(`${this.base}/sends/${id}`));
  }

  stats(idEmailAccounts?: number | null): Promise<NewsletterStatsDto> {
    let params = new HttpParams();
    if (idEmailAccounts) params = params.set('id_email_accounts', String(idEmailAccounts));
    return firstValueFrom(
      this.http.get<NewsletterStatsDto>(`${this.base}/sends/stats`, { params }),
    );
  }

  webinarVariables(idWebinars: number): Promise<WebinarVariablesDto> {
    return firstValueFrom(
      this.http.get<WebinarVariablesDto>(`${this.base}/webinar-variables/${idWebinars}`),
    );
  }

  webinarNotice(idWebinars: number): Promise<WebinarNoticeDto> {
    return firstValueFrom(
      this.http.get<WebinarNoticeDto>(`${this.base}/webinar-notice/${idWebinars}`),
    );
  }

  /** Installe le seul modèle d'annulation, absent des bibliothèques plus anciennes. */
  installCancellationTemplate(): Promise<readonly MailTemplateDto[]> {
    return firstValueFrom(
      this.http.post<MailTemplateDto[]>(`${this.base}/mail-templates/install-cancellation`, {}),
    );
  }

  createSend(donnees: NewsletterSendCreate): Promise<NewsletterSendDetailDto> {
    return firstValueFrom(
      this.http.post<NewsletterSendDetailDto>(`${this.base}/sends`, donnees),
    );
  }
}
