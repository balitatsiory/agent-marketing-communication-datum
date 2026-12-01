import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';

import { toApiError } from '../../../core/api/api-error';
import {
  AiModelDto,
  AiPromptDto,
  AiPromptKind,
  AiPromptOptionsDto,
  AiPromptTaskCode,
  AiPromptTaskDto,
  OpenRouterApi,
} from '../../../core/api/openrouter.api';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';

@Component({
  selector: 'app-ai-prompts',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, NgTemplateOutlet, Topbar, Icon],
  templateUrl: './ai-prompts.html',
  styleUrl: './ai-prompts.scss',
})
export class AiPrompts {
  private readonly api = inject(OpenRouterApi);

  /** Injecté par la route (`data: { kind: 'system' | 'template' }`) via `withComponentInputBinding()`. */
  readonly kind = input<AiPromptKind>('system');

  constructor() {
    effect(() => {
      const currentKind = this.kind();
      void this.loadAll(currentKind);
    });
  }

  /* ---------- États globaux ---------- */
  protected readonly loading = signal<boolean>(true);
  protected readonly busyAction = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly errorMessage = signal<string | null>(null);

  /* ---------- Données API ---------- */
  protected readonly tasks = signal<readonly AiPromptTaskDto[]>([]);
  protected readonly selectedTaskCode = signal<AiPromptTaskCode>('publication_description');
  protected readonly prompts = signal<readonly AiPromptDto[]>([]);
  protected readonly searchTerm = signal<string>('');

  /* ---------- Pop-up agrandi (détail gabarit) ---------- */
  protected readonly expandedPrompt = signal<AiPromptDto | null>(null);

  /* ---------- Modale Création / Édition ---------- */
  protected readonly showEditorModal = signal<boolean>(false);
  protected readonly editingPromptId = signal<number | null>(null);
  protected readonly formTitle = signal<string>('');
  protected readonly formDescription = signal<string>('');
  protected readonly formContent = signal<string>('');
  protected readonly formIsDefault = signal<boolean>(false);
  protected readonly formLanguageId = signal<number | null>(null);
  protected readonly formSystemPromptId = signal<number | null>(null);
  protected readonly formPublicationTypeId = signal<number | null>(null);
  protected readonly formModelId = signal<number | null>(null);
  protected readonly formRepoint = signal<boolean>(true);
  protected readonly formNatureId = signal<number | null>(null);

  /* ---------- Listes de choix ---------- */
  protected readonly options = signal<AiPromptOptionsDto>({
    languages: [],
    publication_types: [],
    media_natures: [],
  });
  private readonly models = signal<readonly AiModelDto[]>([]);
  private readonly systemPrompts = signal<readonly AiPromptDto[]>([]);

  /* ---------- Sélecteurs dérivés ---------- */
  protected readonly isSystemKind = computed(() => this.kind() === 'system');

  protected readonly pageTitle = computed(() =>
    this.isSystemKind() ? 'Prompts système' : 'Prompt templates (Gabarits)',
  );

  protected readonly pageSubtitle = computed(() =>
    this.isSystemKind()
      ? 'Définissez le rôle, le ton et les règles système versionnées appliquées par défaut à chaque tâche IA.'
      : 'Créez et versionnez vos gabarits de prompts réutilisables (avec variables {{...}}) par tâche métier.',
  );

  /** Version en cours de modification ; `null` pour une création. */
  protected readonly editedPrompt = computed(
    () => this.prompts().find((p) => p.id_ai_prompts === this.editingPromptId()) ?? null,
  );

  /** Vrai si l'enregistrement ajoutera une version au lieu de mettre à jour celle-ci. */
  protected readonly createsVersion = computed(() => {
    const edited = this.editedPrompt();
    if (!edited) return true;
    return (
      this.formContent().trim() !== edited.content ||
      this.formLanguageId() !== edited.id_languages ||
      this.formSystemPromptId() !== edited.id_ai_prompts_system ||
      this.formPublicationTypeId() !== edited.id_publication_types ||
      this.formModelId() !== edited.id_ai_models_default ||
      this.formNatureId() !== edited.id_media_reference_natures
    );
  });

  /** Gabarits à faire suivre quand un prompt système lié reçoit une nouvelle version. */
  protected readonly templatesToRepoint = computed(() => {
    const edited = this.editedPrompt();
    if (!edited || !this.createsVersion() || this.formLanguageId() !== edited.id_languages) {
      return 0;
    }
    return edited.linked_templates_count;
  });

  /** Tâche dont les gabarits se rangent par nature de média de référence. */
  protected readonly isReferenceTask = computed(
    () => this.selectedTaskCode() === 'reference_media_usage',
  );

  protected readonly natureChoices = computed(() =>
    this.options().media_natures.filter(
      (n) => n.is_enabled || n.id_media_reference_natures === this.editedPrompt()?.id_media_reference_natures,
    ),
  );

  protected readonly languageChoices = computed(() =>
    this.options().languages.filter(
      (l) => l.is_enabled || l.id_languages === this.editedPrompt()?.id_languages,
    ),
  );

  protected readonly publicationTypeChoices = computed(() =>
    this.options().publication_types.filter(
      (t) => t.is_enabled || t.id_publication_types === this.editedPrompt()?.id_publication_types,
    ),
  );

  /** Prompts système de la tâche, dans la langue choisie. */
  protected readonly systemPromptChoices = computed(() => {
    const choices = this.systemPrompts()
      .filter((p) => p.id_languages === this.formLanguageId())
      .map((p) => ({
        id: p.id_ai_prompts,
        label: `v${p.version_number} · ${p.title}${p.is_default ? ' (en service)' : ''}`,
      }));
    // Un lien vers un prompt supprimé reste affiché tant qu'on ne le change pas.
    const edited = this.editedPrompt();
    const linked = this.formSystemPromptId();
    if (
      edited?.is_system_prompt_deleted &&
      linked &&
      linked === edited.id_ai_prompts_system &&
      this.formLanguageId() === edited.id_languages
    ) {
      choices.push({ id: linked, label: `${edited.system_prompt_label} (supprimé)` });
    }
    return choices;
  });

  /** Modèles activés capables de servir la tâche. */
  protected readonly modelChoices = computed(() => {
    const expected = this.selectedTaskCode() === 'image_generation' ? 'image' : 'text';
    const choices = this.models()
      .filter((m) =>
        (m.output_modalities.length ? m.output_modalities : ['text']).includes(expected),
      )
      .map((m) => ({ id: m.id_ai_models, label: m.name }));
    const edited = this.editedPrompt();
    const current = this.formModelId();
    if (current && edited && current === edited.id_ai_models_default) {
      if (!choices.some((c) => c.id === current)) {
        choices.unshift({ id: current, label: `${edited.default_model_name} (désactivé)` });
      }
    }
    return choices;
  });

  protected readonly selectedTask = computed(
    () => this.tasks().find((t) => t.code === this.selectedTaskCode()) ?? null,
  );

  protected readonly filteredPrompts = computed(() => {
    const term = this.searchTerm().trim().toLowerCase();
    const list = this.prompts();
    if (!term) return list;
    return list.filter(
      (p) =>
        p.title.toLowerCase().includes(term) ||
        p.content.toLowerCase().includes(term) ||
        (p.description?.toLowerCase().includes(term) ?? false) ||
        p.language_label.toLowerCase().includes(term) ||
        `v${p.version_number}`.includes(term),
    );
  });

  private loadSeq = 0;
  private lastTaskLoadFailed = false;
  private modelsSeq = 0;
  private systemPromptsSeq = 0;

  protected readonly modelsError = signal<string | null>(null);
  protected readonly modelsLoading = signal<boolean>(false);

  protected async loadModels(): Promise<void> {
    const seq = ++this.modelsSeq;
    this.modelsLoading.set(true);
    this.modelsError.set(null);
    try {
      const models = await this.api.listModels({ enabledOnly: true });
      if (seq === this.modelsSeq) this.models.set(models);
    } catch (err) {
      if (seq === this.modelsSeq) this.modelsError.set(toApiError(err).message);
    } finally {
      if (seq === this.modelsSeq) this.modelsLoading.set(false);
    }
  }

  protected async loadAll(kindOverride?: AiPromptKind): Promise<void> {
    const seq = ++this.loadSeq;
    this.loading.set(true);
    this.errorMessage.set(null);
    this.lastTaskLoadFailed = false;
    this.prompts.set([]);
    this.expandedPrompt.set(null);
    this.showEditorModal.set(false);
    try {
      const kind = kindOverride ?? this.kind();
      const [tasks, options] = await Promise.all([
        this.api.listPromptTasks(kind),
        this.api.promptOptions(),
      ]);
      if (seq !== this.loadSeq) return;
      this.tasks.set(tasks);
      this.options.set(options);
      // Le catalogue ne bloque pas l'écran : son échec s'affiche près du choix du modèle.
      void this.loadModels();

      const currentCode = this.selectedTaskCode();
      const targetCode = tasks.some((t) => t.code === currentCode)
        ? currentCode
        : (tasks[0]?.code ?? 'publication_description');
      this.selectedTaskCode.set(targetCode);

      const prompts = await this.api.listPrompts(kind, targetCode);
      if (seq !== this.loadSeq) return;
      this.prompts.set(prompts);
    } catch (err) {
      if (seq !== this.loadSeq) return;
      this.lastTaskLoadFailed = true;
      this.errorMessage.set(toApiError(err).message);
    } finally {
      if (seq === this.loadSeq) {
        this.loading.set(false);
      }
    }
  }

  protected async selectTask(code: AiPromptTaskCode): Promise<void> {
    if (this.selectedTaskCode() === code && !this.lastTaskLoadFailed) return;
    const seq = ++this.loadSeq;
    this.selectedTaskCode.set(code);
    this.searchTerm.set('');
    this.prompts.set([]);
    this.loading.set(true);
    this.errorMessage.set(null);
    this.lastTaskLoadFailed = false;
    try {
      const prompts = await this.api.listPrompts(this.kind(), code);
      if (seq !== this.loadSeq) return;
      this.prompts.set(prompts);
    } catch (err) {
      if (seq !== this.loadSeq) return;
      this.lastTaskLoadFailed = true;
      this.errorMessage.set(toApiError(err).message);
    } finally {
      if (seq === this.loadSeq) {
        this.loading.set(false);
      }
    }
  }

  /* =========================================================================
     Actions Gabarits : Agrandir, Activer par défaut, Créer, Modifier, Dupliquer, Supprimer
     ========================================================================= */

  protected openCreateModal(): void {
    this.editingPromptId.set(null);
    this.formTitle.set('');
    this.formDescription.set('');
    this.formContent.set('');
    const french = this.options().languages.find((l) => l.code === 'fr')?.id_languages ?? null;
    this.formLanguageId.set(french);
    this.formNatureId.set(null);
    this.formIsDefault.set(!this.hasPromptInService(french));
    this.formSystemPromptId.set(null);
    this.formPublicationTypeId.set(null);
    this.formModelId.set(null);
    this.openEditor();
  }

  protected openEditModal(prompt: AiPromptDto): void {
    this.expandedPrompt.set(null);
    this.editingPromptId.set(prompt.id_ai_prompts);
    this.formTitle.set(prompt.title);
    this.formDescription.set(prompt.description ?? '');
    this.formContent.set(prompt.content);
    this.formIsDefault.set(prompt.is_default);
    this.copyLinks(prompt);
    this.openEditor();
  }

  protected openDuplicateAsNewVersion(prompt: AiPromptDto): void {
    this.expandedPrompt.set(null);
    this.editingPromptId.set(null);
    this.formTitle.set(`${prompt.title}`);
    this.formDescription.set(prompt.description ?? '');
    this.formContent.set(prompt.content);
    this.formIsDefault.set(false);
    this.copyLinks(prompt);
    // Un prompt système supprimé ou un modèle désactivé ne se recopie pas.
    if (prompt.is_system_prompt_deleted) this.formSystemPromptId.set(null);
    if (!prompt.is_default_model_enabled) this.formModelId.set(null);
    const { languages, publication_types } = this.options();
    if (!languages.find((l) => l.id_languages === prompt.id_languages)?.is_enabled) {
      this.formLanguageId.set(languages.find((l) => l.code === 'fr')?.id_languages ?? null);
    }
    const type = publication_types.find((t) => t.id_publication_types === prompt.id_publication_types);
    if (type && !type.is_enabled) this.formPublicationTypeId.set(null);
    this.openEditor();
  }

  /** Changer de langue retire un prompt système qui n'est pas dans cette langue. */
  protected changeLanguage(idLanguage: number): void {
    this.formLanguageId.set(idLanguage);
    const linked = this.formSystemPromptId();
    if (linked && !this.systemPromptChoices().some((c) => c.id === linked)) {
      this.formSystemPromptId.set(null);
    }
    this.resetInServiceChoice();
  }

  /** Changer de nature de média place la version dans une autre série. */
  protected changeNature(idNature: number | null): void {
    this.formNatureId.set(idNature);
    this.resetInServiceChoice();
  }

  /** La case « en service » suit la série visée : langue et nature. */
  private resetInServiceChoice(): void {
    const edited = this.editedPrompt();
    if (edited) {
      this.formIsDefault.set(
        edited.is_default &&
          this.formLanguageId() === edited.id_languages &&
          this.formNatureId() === edited.id_media_reference_natures,
      );
    } else if (this.editingPromptId() === null) {
      this.formIsDefault.set(!this.hasPromptInService(this.formLanguageId()));
    }
  }

  private hasPromptInService(idLanguage: number | null): boolean {
    return this.prompts().some(
      (p) =>
        p.is_default &&
        p.id_languages === idLanguage &&
        p.id_media_reference_natures === this.formNatureId(),
    );
  }

  private copyLinks(prompt: AiPromptDto): void {
    this.formLanguageId.set(prompt.id_languages);
    this.formSystemPromptId.set(prompt.id_ai_prompts_system);
    this.formPublicationTypeId.set(prompt.id_publication_types);
    this.formModelId.set(prompt.id_ai_models_default);
    this.formNatureId.set(prompt.id_media_reference_natures);
  }

  private openEditor(): void {
    this.formRepoint.set(true);
    this.showEditorModal.set(true);
    this.errorMessage.set(null);
    if (!this.isSystemKind()) void this.loadSystemPrompts();
  }

  private async loadSystemPrompts(): Promise<void> {
    const task = this.selectedTaskCode();
    const seq = ++this.systemPromptsSeq;
    this.systemPrompts.set([]);
    try {
      const prompts = await this.api.listPrompts('system', task);
      if (seq === this.systemPromptsSeq) this.systemPrompts.set(prompts);
    } catch (err) {
      if (seq === this.systemPromptsSeq) this.errorMessage.set(toApiError(err).message);
    }
  }

  protected async submitEditor(): Promise<void> {
    const title = this.formTitle().trim();
    const content = this.formContent().trim();
    if (title.length < 2 || !content) {
      this.errorMessage.set('Le titre (min 2 car.) et le contenu du prompt sont obligatoires.');
      return;
    }

    this.busyAction.set('save-prompt');
    this.errorMessage.set(null);
    try {
      const editId = this.editingPromptId();
      const idLanguage = this.formLanguageId();
      const links = this.isSystemKind()
        ? {}
        : {
            id_ai_prompts_system: this.formSystemPromptId(),
            id_publication_types: this.formPublicationTypeId(),
            id_ai_models_default: this.formModelId(),
            id_media_reference_natures: this.formNatureId(),
          };
      if (editId === null) {
        const created = await this.api.createPrompt({
          prompt_kind: this.kind(),
          task_code: this.selectedTaskCode(),
          title,
          content,
          description: this.formDescription().trim() || null,
          is_default: this.formIsDefault(),
          id_languages: idLanguage,
          ...links,
        });
        this.flashNotice(`Version v${created.version_number} « ${created.title} » créée.`);
      } else {
        const previous = this.editedPrompt();
        const repointed = this.formRepoint() ? this.templatesToRepoint() : 0;
        const saved = await this.api.updatePrompt(editId, {
          title,
          content,
          // Une chaîne vide efface la description.
          description: this.formDescription().trim(),
          ...(idLanguage === null ? {} : { id_languages: idLanguage }),
          ...links,
          is_default: this.formIsDefault(),
          repoint_linked_templates: repointed > 0,
        });
        if (saved.id_ai_prompts === editId) {
          this.flashNotice(`Version v${saved.version_number} « ${saved.title} » mise à jour.`);
        } else {
          const parts = [
            `Version v${saved.version_number} « ${saved.title} » créée.`,
            `La v${previous?.version_number} est conservée.`,
          ];
          if (!saved.is_default) {
            parts.push('Elle n’est pas la version en service de la tâche.');
          }
          if (saved.linked_templates_count > 0) {
            parts.push('Le gabarit en service qui la citait utilise la nouvelle version.');
          }
          this.flashNotice(parts.join(' '));
        }
      }

      this.showEditorModal.set(false);
      await this.refreshCurrentTask();
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async activateDefault(prompt: AiPromptDto): Promise<void> {
    if (prompt.is_default) return;
    this.busyAction.set(`default-${prompt.id_ai_prompts}`);
    this.errorMessage.set(null);
    try {
      const updated = await this.api.setDefaultPrompt(prompt.id_ai_prompts);
      await this.refreshCurrentTask();
      if (this.expandedPrompt()?.id_ai_prompts === updated.id_ai_prompts) {
        this.expandedPrompt.set(updated);
      }
      this.flashNotice(
        `v${updated.version_number} « ${updated.title} » en service (${updated.language_label}).`,
      );
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  protected async deletePrompt(prompt: AiPromptDto): Promise<void> {
    this.busyAction.set(`delete-${prompt.id_ai_prompts}`);
    this.errorMessage.set(null);
    try {
      await this.api.deletePrompt(prompt.id_ai_prompts);
      if (this.expandedPrompt()?.id_ai_prompts === prompt.id_ai_prompts) {
        this.expandedPrompt.set(null);
      }
      await this.refreshCurrentTask();
      this.flashNotice(`v${prompt.version_number} « ${prompt.title} » supprimé.`);
    } catch (err) {
      this.errorMessage.set(toApiError(err).message);
    } finally {
      this.busyAction.set(null);
    }
  }

  private async refreshCurrentTask(): Promise<void> {
    const seq = ++this.loadSeq;
    const kind = this.kind();
    const taskCode = this.selectedTaskCode();
    try {
      const [tasks, prompts] = await Promise.all([
        this.api.listPromptTasks(kind),
        this.api.listPrompts(kind, taskCode),
      ]);
      if (seq !== this.loadSeq) return;
      this.lastTaskLoadFailed = false;
      this.tasks.set(tasks);
      this.prompts.set(prompts);
    } finally {
      if (seq === this.loadSeq) {
        this.loading.set(false);
      }
    }
  }

  /* ---------- Utilitaires ---------- */

  protected extractVariables(content: string): readonly string[] {
    const matches = content.match(/\{\{[^}]+\}\}/g);
    if (!matches) return [];
    return Array.from(new Set(matches));
  }

  protected estimateTokens(charCount: number): number {
    return Math.max(1, Math.round(charCount / 3.7));
  }

  protected async copyContent(content: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(content);
      this.flashNotice('Contenu du prompt copié dans le presse-papiers.');
    } catch {
      this.errorMessage.set('Impossible de copier dans le presse-papiers.');
    }
  }

  protected formatDate(iso: string): string {
    const d = new Date(iso);
    return Number.isNaN(d.getTime())
      ? iso
      : d.toLocaleString('fr-FR', {
          day: '2-digit',
          month: '2-digit',
          year: 'numeric',
          hour: '2-digit',
          minute: '2-digit',
        });
  }

  private flashNotice(msg: string): void {
    this.notice.set(msg);
    setTimeout(() => {
      if (this.notice() === msg) this.notice.set(null);
    }, 4500);
  }
}
