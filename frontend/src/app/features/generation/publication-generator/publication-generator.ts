import { DatePipe, NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import {
  GenerationApi,
  GenerationFormat,
  GenerationOptionsDto,
  GenerationProposalDto,
  GenerationRequestDto,
  GenerationRequestPatch,
  GenerationRunDto,
  GenerationVisualDto,
  GenerationVisualPreviewDto,
} from '../../../core/api/generation.api';
import { MediaApi } from '../../../core/api/media.api';
import {
  AiModelDto,
  AiReasoningEffort,
  OpenRouterApi,
  PublicationGenerationContextDto,
} from '../../../core/api/openrouter.api';
import { FormatsStore } from '../../../core/services/formats-store';
import { NotificationBadgeStore } from '../../../core/services/notification-badge-store';
import {
  MediaReferenceNature,
  MediaReferenceView,
  toMediaReferenceNature,
  toMediaReferenceView,
  toMediaView,
} from '../../../core/models/media-reference';
import { PUBLICATION_FORMAT_LABELS, PublicationFormat } from '../../../core/models/publication';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

/** Les cinq étapes du parcours, dans l'ordre. */
const STEPS = [
  { n: 1, label: 'Forme et destination' },
  { n: 2, label: 'Le sujet' },
  { n: 3, label: 'Les propositions' },
  { n: 4, label: 'Le visuel' },
  { n: 5, label: 'Récapitulatif' },
] as const;

type RoleFilter = string;

interface FormatVisualSpec {
  readonly ratio: string;
  readonly dimensions: string;
}

/** Ce que le format impose au visuel, tel que `FORMAT_ASPECT_RATIOS` le demande au serveur. */
const FORMAT_VISUAL_SPECS: Readonly<Record<PublicationFormat, FormatVisualSpec>> = {
  image: { ratio: '4 / 5', dimensions: '1080 × 1350' },
  carousel: { ratio: '1 / 1', dimensions: '1080 × 1080' },
  reel: { ratio: '9 / 16', dimensions: '1080 × 1920' },
  video: { ratio: '16 / 9', dimensions: '1920 × 1080' },
  story: { ratio: '9 / 16', dimensions: '1080 × 1920' },
  document: { ratio: '4 / 5', dimensions: 'PDF A4' },
  text: { ratio: '1 / 1', dimensions: 'aucun média' },
};

const RETOUCH_QUICK_PROMPTS: readonly string[] = [
  'Agrandis le logo et remonte la date.',
  'Utilise la palette bleu nuit #232F3E et orange #FF9900.',
  'Renforce le contraste sous le titre.',
];

const REASONING_EFFORT_OPTIONS: readonly {
  readonly value: AiReasoningEffort | '';
  readonly label: string;
}[] = [
  { value: '', label: 'Par défaut' },
  { value: 'none', label: 'Aucun (none)' },
  { value: 'minimal', label: 'Minimal' },
  { value: 'low', label: 'Faible (low)' },
  { value: 'medium', label: 'Moyen (medium)' },
  { value: 'high', label: 'Élevé (high)' },
];

export interface ModelSelectOption {
  readonly id: string;
  readonly name: string;
  readonly provider: string;
}

export interface ChatBubble {
  readonly author: 'ai' | 'me';
  readonly text: string;
}

/** Délai minimal (en minutes) avant l'heure programmée d'une publication. */
const MIN_SCHEDULE_LEAD_MINUTES = 10;
const MIN_SCHEDULE_LEAD_MS = MIN_SCHEDULE_LEAD_MINUTES * 60_000;

/** Date locale « 2027-01-12 » et heure « 09:00 » d'un instant ISO. */
function localParts(iso: string): { date: string; time: string } {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, '0');
  return {
    date: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`,
    time: `${p(d.getHours())}:${p(d.getMinutes())}`,
  };
}

/**
 * Générer une publication — parcours en cinq étapes, écrit au fil de l'eau.
 *
 * Chaque génération a son adresse `/publications/generer/:id` : le brief, les textes,
 * les visuels et leurs coûts sont enregistrés par le serveur, on peut recharger la page
 * ou reprendre plus tard depuis l'historique sans rien perdre.
 *
 * Branché sur : Modèles IA et prompts (contexte), Médias de référence, Comptes sociaux,
 * Webinaires, et Publications pour la création finale.
 */
@Component({
  selector: 'app-publication-generator',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, NgTemplateOutlet, FormsModule, RouterLink, Topbar, Icon, NetworkLogo],
  templateUrl: './publication-generator.html',
  styleUrl: './publication-generator.scss',
  host: {
    '(document:keydown)': 'onLightboxKeydown($event)',
  },
})
export class PublicationGenerator {
  private readonly api = inject(GenerationApi);
  private readonly mediaApi = inject(MediaApi);
  private readonly openRouterApi = inject(OpenRouterApi);
  private readonly formatsStore = inject(FormatsStore);
  private readonly badgeStore = inject(NotificationBadgeStore);

  /** Identifiant de la demande, lu dans l'adresse. */
  readonly id = input<string>();
  /** Date pré-sélectionnée (AAAA-MM-JJ), transmise par exemple depuis le calendrier. */
  readonly date = input<string>();

  protected readonly steps = STEPS;
  protected readonly formatLabels = PUBLICATION_FORMAT_LABELS;
  /** Formats proposés : ceux de la base, dans son ordre. */
  protected readonly formats = this.formatsStore.formatCodes;

  protected hintOf(format: PublicationFormat): string {
    return this.formatsStore.hintOf(format);
  }
  protected readonly quickPrompts = RETOUCH_QUICK_PROMPTS;
  protected readonly effortOptions = REASONING_EFFORT_OPTIONS;
  protected readonly variantChoices = [1, 2, 3] as const;

  /* ---------- la demande ---------- */

  protected readonly request = signal<GenerationRequestDto | null>(null);
  protected readonly options = signal<GenerationOptionsDto | null>(null);
  protected readonly loadError = signal<string | null>(null);
  protected readonly loading = signal(true);
  protected readonly requestId = computed(() => this.request()?.id_generation_requests ?? null);
  protected readonly readonly = computed(() => !(this.request()?.can_edit ?? false));
  protected readonly step = signal(1);
  protected readonly noticeMessage = signal<string | null>(null);

  /* ---------- le brief (copie locale, écrite au serveur au fil des changements) ---------- */

  protected readonly format = signal<GenerationFormat>('image');
  protected readonly briefNetworks = signal<ReadonlySet<string>>(new Set());
  protected readonly subject = signal('');
  protected readonly visualDescription = signal('');
  protected readonly toneId = signal<number | null>(null);
  protected readonly languageId = signal<number | null>(null);
  protected readonly publicationTypeId = signal<number | null>(null);
  protected readonly webinarId = signal<number | null>(null);
  protected readonly eventName = signal('');
  protected readonly eventStartsAt = signal('');
  protected readonly registrationUrl = signal('');
  protected readonly targetAudience = signal('');
  protected readonly durationText = signal('');
  protected readonly hashtagsMin = signal(3);
  protected readonly hashtagsMax = signal(6);
  protected readonly referenceIds = signal<ReadonlySet<number>>(new Set());
  protected readonly scheduleMode = signal<'now' | 'later'>('later');
  protected readonly scheduledDate = signal('');
  protected readonly scheduledTime = signal('09:00');

  protected readonly currentFormatSpec = computed<FormatVisualSpec>(
    () => FORMAT_VISUAL_SPECS[this.format()],
  );
  protected readonly hasVisualStep = computed(() => this.format() !== 'text');

  /**
   * Le générateur ne retient qu'un seul visuel : un format qui exige plusieurs médias
   * (ex. carrousel) ne peut pas être envoyé directement à la validation et reste en brouillon
   * afin d'ajouter les médias manquants dans le cycle.
   */
  protected readonly requiresDraftForMedia = computed(() => {
    const minMedia = this.formatsStore.bounds()[this.format()]?.minMediaCount;
    if (minMedia !== undefined) return minMedia > 1;
    return this.format() === 'carousel';
  });

  protected readonly willSubmitForValidation = computed(() => !this.requiresDraftForMedia());

  protected readonly currentPublicationType = computed(() => {
    const id = this.publicationTypeId();
    return this.options()?.publication_types.find((t) => t.id_publication_types === id) ?? null;
  });

  /** Seuls les réseaux où un compte est raccordé sont proposés, comme à la saisie manuelle. */
  protected readonly platforms = computed(() =>
    (this.options()?.platforms ?? []).filter((p) => p.account_names.length > 0),
  );
  protected readonly targets = computed(() =>
    this.platforms().filter((p) => this.briefNetworks().has(p.code)),
  );

  /* ---------- écriture au fil de l'eau ---------- */

  protected readonly saveState = signal<'idle' | 'saving' | 'saved' | 'error'>('idle');
  protected readonly saveError = signal<string | null>(null);
  protected readonly savedAt = signal<Date | null>(null);
  private pending: Record<string, unknown> = {};
  private saveTimer: ReturnType<typeof setTimeout> | null = null;
  private saving: Promise<void> = Promise.resolve();
  private hydrating = false;

  /* ---------- contexte IA et choix des modèles ---------- */

  protected readonly aiContext = signal<PublicationGenerationContextDto | null>(null);
  protected readonly aiContextError = signal<string | null>(null);
  private contextSeq = 0;
  protected readonly isAiConfigOpen = signal(false);
  protected readonly isVisualAiConfigOpen = signal(false);
  protected readonly availableModels = signal<readonly AiModelDto[]>([]);
  protected readonly loadingModels = signal(false);
  protected readonly selectedTextModelId = signal<string>('');
  protected readonly selectedTextEffort = signal<AiReasoningEffort | ''>('');
  protected readonly selectedImageModelId = signal<string>('');
  protected readonly selectedImageEffort = signal<AiReasoningEffort | ''>('');

  private modelOptions(
    defaultId: string | null | undefined,
    defaultName: string | null | undefined,
    keep: (model: AiModelDto) => boolean,
  ): readonly ModelSelectOption[] {
    const options: ModelSelectOption[] = [];
    const seen = new Set<string>();
    const push = (id: string | null | undefined, name: string | null | undefined, provider = '') => {
      if (!id || seen.has(id)) return;
      seen.add(id);
      options.push({ id, name: name || id, provider });
    };
    push(defaultId, defaultName);
    for (const m of this.availableModels()) {
      if (keep(m)) push(m.openrouter_model_id, m.name, m.provider_slug);
    }
    return options;
  }

  protected readonly textModelOptions = computed(() => {
    const ctx = this.aiContext();
    return this.modelOptions(
      ctx?.text_model.model_id,
      ctx?.text_model.model_name,
      (m) => m.output_modalities.length === 0 || m.output_modalities.includes('text'),
    );
  });

  protected readonly imageModelOptions = computed(() => {
    const ctx = this.aiContext();
    return this.modelOptions(ctx?.image_model.model_id, ctx?.image_model.model_name, (m) =>
      m.output_modalities.includes('image'),
    );
  });

  protected readonly activeTextModelLabel = computed(() => {
    const id = this.selectedTextModelId() || this.aiContext()?.text_model.model_id;
    if (!id) return 'Non affecté';
    return (
      this.textModelOptions().find((m) => m.id === id)?.name ??
      this.aiContext()?.text_model.model_name ??
      id
    );
  });

  protected readonly activeImageModelLabel = computed(() => {
    const id = this.selectedImageModelId() || this.aiContext()?.image_model.model_id;
    if (!id) return 'Non affecté';
    return (
      this.imageModelOptions().find((m) => m.id === id)?.name ??
      this.aiContext()?.image_model.model_name ??
      id
    );
  });

  protected readonly activeTextEffort = computed<AiReasoningEffort | null>(
    () =>
      (this.selectedTextEffort() ||
        this.aiContext()?.text_model.reasoning_effort ||
        null) as AiReasoningEffort | null,
  );

  protected readonly activeImageEffort = computed<AiReasoningEffort | null>(
    () =>
      (this.selectedImageEffort() ||
        this.aiContext()?.image_model.reasoning_effort ||
        null) as AiReasoningEffort | null,
  );

  protected readonly hasCustomModelSelection = computed(() => {
    const ctx = this.aiContext();
    if (!ctx) return false;
    return (
      (this.selectedTextModelId() !== '' &&
        this.selectedTextModelId() !== (ctx.text_model.model_id ?? '')) ||
      (this.selectedImageModelId() !== '' &&
        this.selectedImageModelId() !== (ctx.image_model.model_id ?? '')) ||
      this.selectedTextEffort() !== (ctx.text_model.reasoning_effort ?? '') ||
      this.selectedImageEffort() !== (ctx.image_model.reasoning_effort ?? '')
    );
  });

  /* ---------- médias de référence (bibliothèque et pop-up) ---------- */

  private readonly natures = signal<readonly MediaReferenceNature[]>([]);
  protected readonly library = signal<readonly MediaReferenceView[]>([]);
  protected readonly references = computed(() =>
    this.library().filter((entry) => this.referenceIds().has(entry.idMediaReferences)),
  );
  protected readonly isLibraryOpen = signal(false);
  protected readonly librarySearch = signal('');
  protected readonly libraryRoleFilter = signal<RoleFilter>('all');
  protected readonly libraryDraft = signal<ReadonlySet<number>>(new Set<number>());

  protected readonly roleFilterOptions = computed(() => {
    const all = this.library();
    return [
      { key: 'all' as RoleFilter, label: 'Tous', count: all.length },
      ...this.natures().map((nature) => ({
        key: nature.code as RoleFilter,
        label: nature.label,
        count: all.filter((entry) => entry.natureCode === nature.code).length,
      })),
    ];
  });

  protected readonly libraryResults = computed(() => {
    const roleFilter = this.libraryRoleFilter();
    const needle = this.librarySearch().trim().toLowerCase();
    let list = this.library();
    if (roleFilter !== 'all') list = list.filter((entry) => entry.natureCode === roleFilter);
    if (!needle) return list;
    return list.filter(
      (entry) =>
        entry.label.toLowerCase().includes(needle) ||
        (entry.description?.toLowerCase().includes(needle) ?? false) ||
        entry.natureLabel.toLowerCase().includes(needle),
    );
  });

  /* ---------- étape 3 : propositions ---------- */

  protected readonly isGenerating = signal(false);
  protected readonly textError = signal<string | null>(null);
  protected readonly pageSize = signal(3);
  protected readonly hasGeneratedTexts = computed(
    () => (this.request()?.proposals.length ?? 0) > 0,
  );
  protected readonly textRuns = computed(
    () => this.request()?.runs.filter((r) => r.run_kind === 'text') ?? [],
  );
  protected readonly lastTextRun = computed<GenerationRunDto | null>(() => {
    const runs = this.textRuns().filter((r) => r.status_code === 'done');
    return runs.length ? runs[runs.length - 1] : null;
  });

  protected readonly editingProposal = signal<GenerationProposalDto | null>(null);
  protected readonly editBodyDraft = signal('');
  protected readonly editTagsDraft = signal('');

  /* ---------- étape 4 : visuel ---------- */

  protected readonly variantCount = signal<number>(3);
  protected readonly retouchDraft = signal('');
  protected readonly isGeneratingVisual = signal(false);
  protected readonly visualError = signal<string | null>(null);
  protected readonly visualImportError = signal<string | null>(null);
  protected readonly isVisualDragOver = signal(false);
  protected readonly isFormatDrawerOpen = signal(false);
  protected readonly promptPreview = signal<GenerationVisualPreviewDto | null>(null);
  protected readonly promptLoading = signal(false);
  protected readonly promptError = signal<string | null>(null);
  protected readonly promptMode = signal<'create' | 'retouch'>('create');

  protected readonly visuals = computed(() => this.request()?.visuals ?? []);
  protected readonly selectedVisual = computed<GenerationVisualDto | null>(
    () => this.visuals().find((v) => v.is_selected) ?? null,
  );
  protected readonly lightboxVisualId = signal<number | null>(null);
  protected readonly lightboxIndex = computed(() => {
    const id = this.lightboxVisualId();
    if (id === null) return -1;
    return this.visuals().findIndex((v) => v.id_generation_visuals === id);
  });
  protected readonly lightboxVisual = computed<GenerationVisualDto | null>(() => {
    const idx = this.lightboxIndex();
    return idx >= 0 ? (this.visuals()[idx] ?? null) : null;
  });

  protected readonly conversation = computed<readonly ChatBubble[]>(() => {
    const bubbles: ChatBubble[] = [
      {
        author: 'ai',
        text: "Choisissez les médias de référence, vérifiez le prompt, puis lancez la génération. Une fois un visuel retenu, vous pouvez me demander de le retoucher.",
      },
    ];
    const ordered = [...this.visuals()].sort((a, b) => a.version_number - b.version_number);
    for (const v of ordered) {
      if (v.retouch_prompt) {
        bubbles.push({ author: 'me', text: v.retouch_prompt });
        bubbles.push({ author: 'ai', text: `Nouvelle version v${v.version_number} enregistrée.` });
      }
    }
    return bubbles;
  });

  /* ---------- étape 5 : publication ---------- */

  protected readonly isCreating = signal(false);
  protected readonly createError = signal<string | null>(null);
  protected readonly missingTexts = computed(() =>
    this.targets().filter((t) => !this.selectedProposalFor(t.code)),
  );
  private readonly now = signal(Date.now());

  private readonly earliestScheduleParts = computed(() => {
    const earliestMs = Math.ceil((this.now() + MIN_SCHEDULE_LEAD_MS) / 60_000) * 60_000;
    return localParts(new Date(earliestMs).toISOString());
  });

  protected readonly minScheduleDate = computed(() => this.earliestScheduleParts().date);

  protected readonly minScheduleTime = computed(() => {
    const min = this.earliestScheduleParts();
    return this.scheduledDate() === min.date ? min.time : null;
  });

  protected readonly scheduleError = computed<string | null>(() => {
    if (this.scheduleMode() !== 'later') return null;
    const date = this.scheduledDate().trim();
    const time = this.scheduledTime().trim();
    if (!date || !time) {
      return 'Indiquez une date et une heure de publication.';
    }
    const quand = new Date(`${date}T${time}`);
    if (Number.isNaN(quand.getTime())) {
      return 'Indiquez une date et une heure de publication valides.';
    }
    const nowMs = this.now();
    if (quand.getTime() <= nowMs) {
      return "La date et l'heure de publication ne peuvent pas être dans le passé.";
    }
    if (quand.getTime() < nowMs + MIN_SCHEDULE_LEAD_MS) {
      return `L'heure de publication doit être au moins ${MIN_SCHEDULE_LEAD_MINUTES} minutes après l'heure actuelle.`;
    }
    return null;
  });

  protected readonly createBlockers = computed<readonly string[]>(() => {
    const reasons: string[] = [];
    if (this.targets().length === 0) {
      reasons.push("Sélectionnez au moins un réseau à l'étape 1.");
    }
    if (!this.subject().trim()) {
      reasons.push("Renseignez un sujet à l'étape 2.");
    }
    const missing = this.missingTexts();
    if (missing.length > 0) {
      reasons.push(
        `Choisissez ou saisissez une légende pour : ${missing.map((t) => t.label).join(', ')}.`,
      );
    }
    if (this.hasVisualStep() && !this.selectedVisual()) {
      reasons.push("Retenez un visuel à l'étape 4, ou passez le format en « Texte seul ».");
    }
    const scheduleErr = this.scheduleError();
    if (scheduleErr) {
      reasons.push(scheduleErr);
    }
    return reasons;
  });

  protected readonly canCreatePublication = computed(
    () => !this.isCreating() && this.createBlockers().length === 0,
  );

  constructor() {
    void this.formatsStore.load();
    const clock = setInterval(() => this.now.set(Date.now()), 15_000);
    inject(DestroyRef).onDestroy(() => {
      clearInterval(clock);
      void this.flush();
    });
    effect(() => {
      const raw = this.id();
      untracked(() => void this.load(raw));
    });
  }

  /* ========================================================================
     Chargement
     ======================================================================== */

  private async load(raw: string | undefined): Promise<void> {
    const id = Number(raw);
    if (!raw || !Number.isInteger(id) || id < 1) {
      this.loading.set(false);
      this.loadError.set('Adresse de génération invalide.');
      return;
    }
    this.loading.set(true);
    this.loadError.set(null);
    try {
      const [dto, options] = await Promise.all([this.api.get(id), this.api.options()]);
      this.options.set(options);
      this.request.set(dto);
      this.hydrate(dto);
      this.applyQueryDate(dto);
      this.step.set(this.firstStepToShow(dto));
      this.loading.set(false);
      void this.chargerContexteIA(dto);
      void this.chargerReferences();
    } catch (err) {
      this.loading.set(false);
      this.loadError.set(toApiError(err).message);
    }
  }

  /** Reprend à l'étape atteinte, sans dépasser ce que les données permettent. */
  private firstStepToShow(dto: GenerationRequestDto): number {
    if (dto.status === 'completed') return 5;
    return dto.format_code === 'text' && dto.current_step === 4 ? 5 : dto.current_step;
  }

  private hydrate(dto: GenerationRequestDto): void {
    this.hydrating = true;
    this.format.set(dto.format_code);
    this.briefNetworks.set(new Set(dto.platform_codes));
    this.subject.set(dto.subject);
    this.visualDescription.set(dto.visual_description);
    this.toneId.set(dto.id_tones);
    this.languageId.set(dto.id_languages);
    this.publicationTypeId.set(dto.id_publication_types);
    this.webinarId.set(dto.id_webinars);
    this.eventName.set(dto.event_name ?? '');
    this.eventStartsAt.set(dto.event_starts_at ? dto.event_starts_at.slice(0, 16) : '');
    this.registrationUrl.set(dto.registration_url ?? '');
    this.targetAudience.set(dto.target_audience ?? '');
    this.durationText.set(dto.duration_text ?? '');
    this.hashtagsMin.set(dto.hashtags_min);
    this.hashtagsMax.set(dto.hashtags_max);
    this.referenceIds.set(new Set(dto.reference_media_ids));
    this.scheduleMode.set(dto.schedule_mode);
    if (dto.scheduled_at) {
      const parts = localParts(dto.scheduled_at);
      this.scheduledDate.set(parts.date);
      this.scheduledTime.set(parts.time);
    } else {
      const demain = new Date(Date.now() + 24 * 3600 * 1000);
      this.scheduledDate.set(localParts(demain.toISOString()).date);
    }
    this.selectedTextEffort.set(dto.text_reasoning_effort ?? '');
    this.selectedImageEffort.set(dto.image_reasoning_effort ?? '');
    this.hydrating = false;
  }

  /** Applique la date passée en paramètre d'URL (`?date=AAAA-MM-JJ`) quand la demande est modifiable. */
  private applyQueryDate(dto: GenerationRequestDto): void {
    const raw = this.date()?.trim();
    if (!raw || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) return;
    if (!dto.can_edit || dto.status === 'completed') return;
    const parsed = new Date(`${raw}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) return;

    this.now.set(Date.now());
    this.scheduleMode.set('later');
    this.scheduledDate.set(raw);
    const min = this.earliestScheduleParts();
    if (raw === min.date && this.scheduledTime() < min.time) {
      this.scheduledTime.set(min.time);
    }
    this.queue({ schedule_mode: 'later' });
    this.queueSchedule();
  }

  private selectedLanguageLabel(): string {
    const id = this.languageId();
    return this.options()?.languages.find((l) => l.id_languages === id)?.label ?? 'Français';
  }

  private async chargerContexteIA(dto: GenerationRequestDto): Promise<void> {
    this.loadingModels.set(true);
    const seq = ++this.contextSeq;
    try {
      const [ctx, enabledModels] = await Promise.all([
        this.openRouterApi.generationContext(this.selectedLanguageLabel()),
        this.openRouterApi
          .listModels({ enabledOnly: true })
          .catch(() => [] as readonly AiModelDto[]),
      ]);
      if (seq === this.contextSeq) {
        this.aiContext.set(ctx);
        this.aiContextError.set(null);
        this.selectedTextModelId.set(dto.text_model_id ?? ctx.text_model.model_id ?? '');
        this.selectedImageModelId.set(dto.image_model_id ?? ctx.image_model.model_id ?? '');
        if (!dto.text_reasoning_effort) {
          this.selectedTextEffort.set(ctx.text_model.reasoning_effort ?? '');
        }
        if (!dto.image_reasoning_effort) {
          this.selectedImageEffort.set(ctx.image_model.reasoning_effort ?? '');
        }
      }
      this.availableModels.set(
        enabledModels.length > 0
          ? enabledModels
          : await this.openRouterApi.listModels().catch(() => [] as readonly AiModelDto[]),
      );
    } catch (err) {
      if (seq === this.contextSeq) this.aiContextError.set(toApiError(err).message);
    } finally {
      this.loadingModels.set(false);
    }
  }

  private async chargerReferences(): Promise<void> {
    try {
      const [naturesDto, refsPage, mediasPage] = await Promise.all([
        this.mediaApi.natures(),
        this.mediaApi.listReferences({ page: 1, size: 200 }, false),
        this.mediaApi.list({ page: 1, size: 200 }, false),
      ]);
      const natures = naturesDto
        .map(toMediaReferenceNature)
        .sort((a, b) => a.sortOrder - b.sortOrder);
      const mediasParId = new Map(mediasPage.items.map((m) => [m.id_media, toMediaView(m)]));
      const naturesParCode = new Map(natures.map((n) => [n.code, n]));
      this.natures.set(natures);
      this.library.set(
        refsPage.items
          .filter((r) => r.is_active && r.deleted_at === null)
          .map((r) => toMediaReferenceView(r, mediasParId, naturesParCode)),
      );
    } catch {
      // Sans le droit sur les médias, la bibliothèque reste vide : les médias déjà joints restent.
    }
  }

  /* ========================================================================
     Écriture du brief
     ======================================================================== */

  private queue(patch: GenerationRequestPatch): void {
    if (this.hydrating || this.readonly()) return;
    Object.assign(this.pending, patch);
    if (this.saveTimer) clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => void this.flush(), 700);
  }

  /** Écrit sans attendre ce qui est en attente. À appeler avant toute action du serveur. */
  protected async flush(): Promise<void> {
    if (this.saveTimer) {
      clearTimeout(this.saveTimer);
      this.saveTimer = null;
    }
    const id = this.requestId();
    if (!id) return;
    this.saving = this.saving.then(async () => {
      const patch = this.pending as GenerationRequestPatch;
      if (Object.keys(patch).length === 0) return;
      this.pending = {};
      this.saveState.set('saving');
      try {
        this.request.set(await this.api.update(id, patch));
        this.saveState.set('saved');
        this.saveError.set(null);
        this.savedAt.set(new Date());
      } catch (err) {
        // Ce qui n'a pas pu partir est remis en attente, sans écraser un changement plus récent.
        this.pending = { ...patch, ...this.pending };
        this.saveState.set('error');
        this.saveError.set(toApiError(err).message);
      }
    });
    await this.saving;
  }

  protected setSubject(value: string): void {
    this.subject.set(value);
    this.queue({ subject: value });
  }

  protected setVisualDescription(value: string): void {
    this.visualDescription.set(value);
    this.queue({ visual_description: value });
  }

  protected setTone(id: number): void {
    this.toneId.set(id);
    this.queue({ id_tones: id });
  }

  protected setPublicationType(id: number | null): void {
    this.publicationTypeId.set(id);
    this.queue({ id_publication_types: id });
  }

  protected setEventName(value: string): void {
    this.eventName.set(value);
    this.queue({ event_name: value.trim() || null });
  }

  protected setEventStartsAt(value: string): void {
    this.eventStartsAt.set(value);
    this.queue({ event_starts_at: value || null });
  }

  protected setRegistrationUrl(value: string): void {
    this.registrationUrl.set(value);
    this.queue({ registration_url: value.trim() || null });
  }

  protected setTargetAudience(value: string): void {
    this.targetAudience.set(value);
    this.queue({ target_audience: value.trim() || null });
  }

  protected setDurationText(value: string): void {
    this.durationText.set(value);
    this.queue({ duration_text: value.trim() || null });
  }

  protected setHashtags(which: 'min' | 'max', value: number | string): void {
    const n = Math.max(0, Math.min(30, Number(value) || 0));
    if (which === 'min') {
      this.hashtagsMin.set(n);
      this.queue({ hashtags_min: n });
    } else {
      this.hashtagsMax.set(n);
      this.queue({ hashtags_max: n });
    }
  }

  /** Lier un webinaire renseigne l'événement : on relit ce que le serveur a rempli. */
  protected async setWebinar(id: number | null): Promise<void> {
    this.webinarId.set(id);
    this.queue({ id_webinars: id });
    await this.flush();
    const dto = this.request();
    if (!dto || id === null) return;
    this.hydrating = true;
    this.eventName.set(dto.event_name ?? '');
    this.eventStartsAt.set(dto.event_starts_at ? dto.event_starts_at.slice(0, 16) : '');
    this.registrationUrl.set(dto.registration_url ?? '');
    this.hydrating = false;
  }

  /** Les prompts et le modèle du gabarit dépendent de la langue. */
  protected async changeLanguage(id: number): Promise<void> {
    const previous = this.languageId();
    this.languageId.set(id);
    this.queue({ id_languages: id });
    const seq = ++this.contextSeq;
    try {
      const ctx = await this.openRouterApi.generationContext(this.selectedLanguageLabel());
      if (seq !== this.contextSeq) return;
      const before = this.aiContext();
      // Un modèle choisi à la main est gardé ; sinon on suit le nouveau contexte.
      if (this.selectedTextModelId() === (before?.text_model.model_id ?? '')) {
        this.selectedTextModelId.set(ctx.text_model.model_id ?? '');
      }
      if (this.selectedImageModelId() === (before?.image_model.model_id ?? '')) {
        this.selectedImageModelId.set(ctx.image_model.model_id ?? '');
      }
      this.aiContext.set(ctx);
      this.aiContextError.set(null);
    } catch (err) {
      if (seq === this.contextSeq) {
        // Le contexte affiché reste celui de la langue précédente : on y revient.
        this.languageId.set(previous);
        this.queue({ id_languages: previous });
        this.aiContextError.set(toApiError(err).message);
      }
    }
  }

  /** Modèle à imposer au serveur : seulement s'il a été choisi à la main. */
  private modelOverride(selected: string, byDefault: string | null | undefined): string | null {
    return selected && selected !== byDefault ? selected : null;
  }

  protected setTextModel(id: string): void {
    this.selectedTextModelId.set(id);
    this.queue({ text_model_id: this.modelOverride(id, this.aiContext()?.text_model.model_id) });
  }

  protected setImageModel(id: string): void {
    this.selectedImageModelId.set(id);
    this.queue({ image_model_id: this.modelOverride(id, this.aiContext()?.image_model.model_id) });
  }

  protected setTextEffort(value: AiReasoningEffort | ''): void {
    this.selectedTextEffort.set(value);
    this.queue({ text_reasoning_effort: value || null });
  }

  protected setImageEffort(value: AiReasoningEffort | ''): void {
    this.selectedImageEffort.set(value);
    this.queue({ image_reasoning_effort: value || null });
  }

  protected toggleAiConfig(scope: 'top' | 'visual' = 'top'): void {
    if (scope === 'visual') {
      this.isVisualAiConfigOpen.update((v) => !v);
      return;
    }
    this.isAiConfigOpen.update((v) => !v);
  }

  protected resetModelSelection(): void {
    const ctx = this.aiContext();
    if (!ctx) return;
    this.setTextModel(ctx.text_model.model_id ?? '');
    this.setTextEffort(ctx.text_model.reasoning_effort ?? '');
    this.setImageModel(ctx.image_model.model_id ?? '');
    this.setImageEffort(ctx.image_model.reasoning_effort ?? '');
  }

  protected setScheduleMode(mode: 'now' | 'later'): void {
    this.now.set(Date.now());
    this.scheduleMode.set(mode);
    this.queue({ schedule_mode: mode });
    this.queueSchedule();
  }

  protected setScheduledDate(value: string): void {
    this.now.set(Date.now());
    this.scheduledDate.set(value);
    this.queueSchedule();
  }

  protected setScheduledTime(value: string): void {
    this.now.set(Date.now());
    this.scheduledTime.set(value);
    this.queueSchedule();
  }

  private queueSchedule(): void {
    if (this.scheduleMode() !== 'later' || !this.scheduledDate()) {
      this.queue({ scheduled_at: null });
      return;
    }
    const quand = new Date(`${this.scheduledDate()}T${this.scheduledTime() || '09:00'}`);
    this.queue({ scheduled_at: Number.isNaN(quand.getTime()) ? null : quand.toISOString() });
  }

  /* ========================================================================
     Navigation
     ======================================================================== */

  protected async goTo(n: number): Promise<void> {
    if (n === 4 && !this.hasVisualStep() && this.step() !== 4) return;
    this.step.set(n);
    this.queue({ current_step: n });
    // La date affichée par défaut à l'étape 5 doit aussi être écrite.
    if (n === 5) {
      this.now.set(Date.now());
      this.queueSchedule();
    }
    await this.flush();
  }

  protected next(): void {
    const n = this.step() + 1;
    void this.goTo(n === 4 && !this.hasVisualStep() ? 5 : n);
  }

  protected previous(): void {
    const n = this.step() - 1;
    void this.goTo(n === 4 && !this.hasVisualStep() ? 3 : Math.max(1, n));
  }

  /* ========================================================================
     Format, réseaux, médias de référence
     ======================================================================== */

  protected toggleFormatDrawer(): void {
    this.isFormatDrawerOpen.update((open) => !open);
  }

  protected chooseFormat(option: PublicationFormat): void {
    this.format.set(option);
    this.queue({ format_code: option });
  }

  protected toggleNetwork(code: string): void {
    this.briefNetworks.update((current) => {
      const next = new Set(current);
      if (!next.delete(code)) next.add(code);
      return next;
    });
    // Un brouillon ancien peut viser un réseau qui n'est plus proposé : il est retiré.
    const proposes = new Set(this.platforms().map((p) => p.code));
    this.queue({ platform_codes: [...this.briefNetworks()].filter((c) => proposes.has(c)) });
  }

  protected logo(code: string): SocialNetworkCode {
    return code as SocialNetworkCode;
  }

  protected removeReference(id: number): void {
    this.referenceIds.update((current) => {
      const next = new Set(current);
      next.delete(id);
      return next;
    });
    this.queue({ reference_media_ids: [...this.referenceIds()] });
  }

  protected openLibrary(): void {
    this.libraryDraft.set(new Set(this.referenceIds()));
    this.librarySearch.set('');
    this.libraryRoleFilter.set('all');
    this.isLibraryOpen.set(true);
  }

  protected setLibraryRoleFilter(role: RoleFilter): void {
    this.libraryRoleFilter.set(role);
  }

  protected toggleDraft(id: number): void {
    this.libraryDraft.update((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  protected confirmLibrary(): void {
    this.referenceIds.set(new Set(this.libraryDraft()));
    this.queue({ reference_media_ids: [...this.referenceIds()] });
    this.isLibraryOpen.set(false);
  }

  protected closeLibrary(): void {
    this.isLibraryOpen.set(false);
  }

  /* ========================================================================
     Étape 3 : textes
     ======================================================================== */

  protected paragraphsOf(content: string): readonly string[] {
    return content
      .split(/\n{2,}/)
      .map((p) => p.trim())
      .filter(Boolean);
  }

  protected proposalsFor(code: string): readonly GenerationProposalDto[] {
    const all = (this.request()?.proposals ?? []).filter((p) => p.platform_code === code);
    return all.slice(0, this.pageSize());
  }

  protected selectedProposalFor(code: string): GenerationProposalDto | null {
    return (
      (this.request()?.proposals ?? []).find((p) => p.platform_code === code && p.is_selected) ??
      null
    );
  }

  protected proposalCount(code: string): number {
    return (this.request()?.proposals ?? []).filter((p) => p.platform_code === code).length;
  }

  protected lengthOf(proposal: GenerationProposalDto): number {
    return proposal.content.length;
  }

  protected async generateTexts(): Promise<void> {
    const id = this.requestId();
    if (!id || this.isGenerating()) return;
    if (this.subject().trim().length < 3) {
      this.textError.set('Saisissez un sujet d’au moins 3 caractères avant de générer.');
      return;
    }
    if (this.targets().length === 0) {
      this.textError.set('Sélectionnez au moins un réseau à l’étape 1.');
      return;
    }
    this.textError.set(null);
    this.isGenerating.set(true);
    this.step.set(3);
    try {
      this.queue({ current_step: 3 });
      await this.flush();
      this.request.set(await this.api.generateTexts(id));
    } catch (err) {
      this.textError.set(toApiError(err).message);
      await this.refresh();
    } finally {
      this.isGenerating.set(false);
    }
  }

  protected async select(proposal: GenerationProposalDto): Promise<void> {
    if (proposal.is_selected || this.readonly()) return;
    await this.apply(() =>
      this.api.updateProposal(proposal.id_generation_proposals, { is_selected: true }),
    );
  }

  protected openEditProposal(event: Event, proposal: GenerationProposalDto): void {
    event.stopPropagation();
    this.editingProposal.set(proposal);
    this.editBodyDraft.set(proposal.content);
    this.editTagsDraft.set(proposal.hashtags.join(' '));
  }

  protected openEditForNetwork(code: string): void {
    const proposal = this.selectedProposalFor(code);
    if (!proposal) return;
    this.editingProposal.set(proposal);
    this.editBodyDraft.set(proposal.content);
    this.editTagsDraft.set(proposal.hashtags.join(' '));
  }

  protected async saveEditProposal(): Promise<void> {
    const target = this.editingProposal();
    if (!target) return;
    const body = this.editBodyDraft().trim();
    if (!body) return;
    const hashtags = this.editTagsDraft()
      .split(/[\s,]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    this.editingProposal.set(null);
    const ok = await this.apply(() =>
      this.api.updateProposal(target.id_generation_proposals, {
        edited_content: body,
        hashtags,
      }),
    );
    if (ok) this.flashNotice('Texte de la proposition mis à jour.');
  }

  protected async copyProposalToOthers(event: Event, proposal: GenerationProposalDto): Promise<void> {
    event.stopPropagation();
    const ok = await this.apply(() => this.api.copyProposalToAll(proposal.id_generation_proposals));
    if (ok) this.flashNotice('Texte repris et retenu pour les autres réseaux.');
  }

  /* ========================================================================
     Étape 4 : visuel (rien ne part sans un clic)
     ======================================================================== */

  protected runOf(visual: GenerationVisualDto): GenerationRunDto | null {
    return (
      this.request()?.runs.find((r) => r.id_generation_runs === visual.id_generation_runs) ?? null
    );
  }

  protected async generateVisuals(): Promise<void> {
    const id = this.requestId();
    if (!id || this.isGeneratingVisual()) return;
    this.visualError.set(null);
    this.isGeneratingVisual.set(true);
    try {
      await this.flush();
      this.request.set(
        await this.api.generateVisuals(id, { mode: 'create', count: this.variantCount() }),
      );
    } catch (err) {
      this.visualError.set(toApiError(err).message);
      await this.refresh();
    } finally {
      this.isGeneratingVisual.set(false);
    }
  }

  protected async sendRetouch(): Promise<void> {
    const id = this.requestId();
    const parent = this.selectedVisual();
    const prompt = this.retouchDraft().trim();
    if (!id || !parent || !prompt || this.isGeneratingVisual()) return;
    this.visualError.set(null);
    this.isGeneratingVisual.set(true);
    try {
      await this.flush();
      this.request.set(
        await this.api.generateVisuals(id, {
          mode: 'retouch',
          id_generation_visuals_parent: parent.id_generation_visuals,
          retouch_prompt: prompt,
        }),
      );
      this.retouchDraft.set('');
    } catch (err) {
      this.visualError.set(toApiError(err).message);
      await this.refresh();
    } finally {
      this.isGeneratingVisual.set(false);
    }
  }

  protected applyQuickPrompt(prompt: string): void {
    this.retouchDraft.set(prompt);
  }

  protected async selectVisual(visual: GenerationVisualDto): Promise<void> {
    if (visual.is_selected || this.readonly()) return;
    await this.apply(() => this.api.selectVisual(visual.id_generation_visuals));
  }

  protected openVisualLightbox(visual: GenerationVisualDto, event?: Event): void {
    event?.stopPropagation();
    this.lightboxVisualId.set(visual.id_generation_visuals);
  }

  protected closeVisualLightbox(): void {
    this.lightboxVisualId.set(null);
  }

  protected stepVisualLightbox(delta: number): void {
    const list = this.visuals();
    const idx = this.lightboxIndex();
    if (list.length <= 1 || idx < 0) return;
    const next = (idx + delta + list.length) % list.length;
    this.lightboxVisualId.set(list[next].id_generation_visuals);
  }

  protected jumpVisualLightbox(visual: GenerationVisualDto): void {
    this.lightboxVisualId.set(visual.id_generation_visuals);
  }

  protected onLightboxKeydown(event: KeyboardEvent): void {
    if (!this.lightboxVisual()) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      this.closeVisualLightbox();
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      this.stepVisualLightbox(-1);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      this.stepVisualLightbox(1);
    }
  }

  /** « Voir le prompt » : ce qui partirait au modèle, sans l'appeler. */
  protected async openPrompt(mode: 'create' | 'retouch'): Promise<void> {
    const id = this.requestId();
    if (!id) return;
    this.promptMode.set(mode);
    this.promptError.set(null);
    this.promptPreview.set(null);
    this.promptLoading.set(true);
    try {
      await this.flush();
      const parent = this.selectedVisual();
      this.promptPreview.set(
        await this.api.previewVisual(id, {
          mode,
          id_generation_visuals_parent: mode === 'retouch' ? (parent?.id_generation_visuals ?? null) : null,
          retouch_prompt: mode === 'retouch' ? this.retouchDraft().trim() || 'consigne de retouche' : null,
        }),
      );
    } catch (err) {
      this.promptError.set(toApiError(err).message);
    } finally {
      this.promptLoading.set(false);
    }
  }

  protected closePrompt(): void {
    this.promptPreview.set(null);
    this.promptError.set(null);
    this.promptLoading.set(false);
  }

  protected isPromptOpen(): boolean {
    return this.promptLoading() || this.promptPreview() !== null || this.promptError() !== null;
  }

  protected onVisualFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) void this.importVisualFile(file);
    input.value = '';
  }

  protected onVisualDragOver(event: DragEvent): void {
    event.preventDefault();
    this.isVisualDragOver.set(true);
  }

  protected onVisualDragLeave(): void {
    this.isVisualDragOver.set(false);
  }

  protected onVisualDrop(event: DragEvent): void {
    event.preventDefault();
    this.isVisualDragOver.set(false);
    const file = event.dataTransfer?.files?.[0];
    if (file) void this.importVisualFile(file);
  }

  /** Le fichier est déposé dans la Médiathèque, puis devient un visuel de la demande. */
  private async importVisualFile(file: File): Promise<void> {
    const id = this.requestId();
    if (!id || this.readonly()) return;
    if (!file.type.startsWith('image/')) {
      this.visualImportError.set(
        `« ${file.name} » n'est pas une image. Formats acceptés : PNG, JPG, WebP.`,
      );
      return;
    }
    this.visualImportError.set(null);
    this.isGeneratingVisual.set(true);
    try {
      const media = await this.mediaApi.upload(file);
      this.request.set(await this.api.importVisual(id, media.id_media));
      this.flashNotice(`Fichier « ${file.name} » enregistré dans la Médiathèque et retenu.`);
    } catch (err) {
      this.visualImportError.set(toApiError(err).message);
    } finally {
      this.isGeneratingVisual.set(false);
    }
  }

  /* ========================================================================
     Étape 5 : créer la publication
     ======================================================================== */

  protected async createPublication(): Promise<void> {
    const id = this.requestId();
    if (!id || this.isCreating()) return;
    this.now.set(Date.now());
    const blockers = this.createBlockers();
    if (blockers.length > 0) {
      this.createError.set(blockers[0]);
      return;
    }
    this.createError.set(null);
    this.isCreating.set(true);
    try {
      const submit = this.willSubmitForValidation();
      this.queue({ current_step: 5 });
      this.queueSchedule();
      await this.flush();
      this.request.set(await this.api.createPublication(id, { submit_for_validation: submit }));
      if (submit) {
        void this.badgeStore.refresh();
      }
      this.flashNotice(
        submit
          ? 'Publication créée et envoyée à la validation.'
          : 'Publication créée en brouillon : ajoutez les médias manquants dans le cycle puis envoyez-la à la validation.',
      );
    } catch (err) {
      this.createError.set(toApiError(err).message);
    } finally {
      this.isCreating.set(false);
    }
  }

  /* ========================================================================
     Utilitaires
     ======================================================================== */

  /** Relit la demande : après un échec, le serveur a quand même gardé une trace. */
  private async refresh(): Promise<void> {
    const id = this.requestId();
    if (!id) return;
    try {
      this.request.set(await this.api.get(id));
    } catch {
      // L'erreur déjà affichée reste la plus utile.
    }
  }

  /** Lance une action du serveur sur la demande et en garde le résultat. */
  private async apply(action: () => Promise<GenerationRequestDto>): Promise<boolean> {
    try {
      await this.flush();
      this.request.set(await action());
      return true;
    } catch (err) {
      this.noticeMessage.set(toApiError(err).message);
      return false;
    }
  }

  protected formatCost(value: string | number | null | undefined): string {
    return `$${Number(value ?? 0).toFixed(4)}`;
  }

  private flashNotice(msg: string): void {
    this.noticeMessage.set(msg);
    setTimeout(() => {
      if (this.noticeMessage() === msg) this.noticeMessage.set(null);
    }, 4000);
  }
}
