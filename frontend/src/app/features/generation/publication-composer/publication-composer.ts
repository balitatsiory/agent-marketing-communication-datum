import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DomSanitizer, SafeUrl } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { toApiError } from '../../../core/api/api-error';
import { MediaApi } from '../../../core/api/media.api';
import {
  PublicationCreateInput,
  PublicationMediaItemDto,
  PublicationOptionsDto,
  PublicationsApi,
  ValidatorOptionDto,
  WebinarOptionDto,
  WebinarRoleOptionDto,
} from '../../../core/api/publications.api';
import { SOCIAL_NETWORKS } from '../../../core/data/social-networks.data';
import { PUBLICATION_FORMAT_LABELS, PublicationFormat } from '../../../core/models/publication';
import { FormatsStore, MediaKind } from '../../../core/services/formats-store';
import { NotificationBadgeStore } from '../../../core/services/notification-badge-store';
import { Session } from '../../../core/services/session';
import { SocialNetworkCode } from '../../../core/models/social-network';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

/** Moment d'envoi. */
type Timing = 'now' | 'scheduled';

/** Un média importé par l'utilisateur. */
interface MediaItem {
  readonly id: number;
  readonly name: string;
  readonly kind: MediaKind;
  /** URL d'objet, créée à l'import et révoquée au retrait. */
  readonly url: SafeUrl;
  /** Même URL sous forme de chaîne, pour la révoquer. */
  readonly rawUrl: string;
  readonly sizeLabel: string;
  /** Taille brute, qui sert à repérer un doublon. */
  readonly sizeBytes: number;
  /** Durée formatée, pour une vidéo seulement. */
  readonly durationLabel: string | null;
  readonly durationSeconds: number | null;
  /** Le fichier lu par le navigateur : il est déposé dans la Médiathèque à l'envoi. */
  readonly file: File;
  /** Identifiant dans la Médiathèque, une fois le fichier déposé. */
  readonly idMedia: number | null;
}

/** Une erreur dont le message est déjà prêt pour l'écran. */
class DepositError extends Error {}

/** Décalage d'Antananarivo par rapport à GMT, en heures. */
const LOCAL_UTC_OFFSET = 3;

/** Rôles possibles d'une publication liée à un événement : avant la séance… */
const UPCOMING_ROLES: readonly string[] = ['promotion', 'other'];
/** …et après. */
const PAST_ROLES: readonly string[] = ['summary', 'replay', 'other'];

/** Date du jour à Antananarivo (AAAA-MM-JJ), décalée de `offsetDays` jours. */
function localToday(offsetDays = 0): string {
  const shifted = Date.now() + LOCAL_UTC_OFFSET * 3_600_000 + offsetDays * 86_400_000;
  return new Date(shifted).toISOString().slice(0, 10);
}

/**
 * Créer une publication — maquette 3a.
 *
 * L'ordre des quatre étapes est une décision de conception, pas une
 * préférence d'écran : format → réseaux → médias → légendes.
 *
 * Le format vient en premier parce qu'il ne se devine pas. Un Reel et
 * une vidéo de fil portent le même fichier ; une story et un post aussi.
 * Seule l'intention de l'utilisateur les distingue, et aucune détection
 * sur les fichiers déposés ne peut la remplacer. Le format choisi filtre
 * ensuite les réseaux ciblables, et le couple format + réseaux fixe les
 * contraintes du dépôt : nombre de médias, nature de fichier, durée.
 * L'utilisateur ne peut donc pas déposer un fichier qui sera refusé.
 *
 * Une publication ne porte qu'un seul format, commun à tous les réseaux
 * visés : un Reel sur Instagram et un carrousel sur LinkedIn font deux
 * publications. C'est pourquoi changer de format réinitialise tout.
 *
 * L'import est réel : les fichiers sont lus par le navigateur et la durée
 * d'une vidéo est relevée sur le fichier. Rien ne quitte le poste.
 */
@Component({
  selector: 'app-publication-composer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, Topbar, Icon, NetworkLogo],
  templateUrl: './publication-composer.html',
  styleUrl: './publication-composer.scss',
})
export class PublicationComposer implements OnInit {
  private readonly sanitizer = inject(DomSanitizer);
  private readonly publicationsApi = inject(PublicationsApi);
  private readonly mediaApi = inject(MediaApi);
  private readonly formatsStore = inject(FormatsStore);
  private readonly session = inject(Session);

  /** Joindre un fichier : `manage_media` ou `create_publications` (décision D12 du plan). */
  protected readonly canUploadMedia = computed(
    () => this.session.has('manage_media') || this.session.has('create_publications'),
  );
  private readonly badgeStore = inject(NotificationBadgeStore);

  protected readonly title = signal('');
  protected readonly validators = signal<readonly ValidatorOptionDto[]>([]);
  protected readonly selectedValidatorId = signal<string>('');
  protected readonly createdPublicationId = signal<number | null>(null);
  protected readonly isSending = signal(false);
  protected readonly sendError = signal<string | null>(null);

  /** Réseaux raccordés, webinaires et rôles : ce que l'API propose vraiment. */
  protected readonly options = signal<PublicationOptionsDto | null>(null);
  protected readonly optionsError = signal<string | null>(null);
  /** Faux : approuver ne fait rien partir vers les réseaux. L'écran le dit. */
  protected readonly sendingEnabled = computed(() => this.options()?.sending_enabled ?? false);
  protected readonly uploadProgress = signal<string | null>(null);

  ngOnInit(): void {
    void this.publicationsApi
      .validators()
      .then((list) => this.validators.set(list))
      .catch(() => this.validators.set([]));
    void this.formatsStore.load();
    void this.publicationsApi
      .options()
      .then((options) => this.options.set(options))
      .catch((error: unknown) =>
        this.optionsError.set(
          `Impossible de charger les réseaux et les événements. ${toApiError(error).message}`,
        ),
      );
  }

  /** Réseaux sur lesquels un compte est réellement raccordé. */
  protected readonly networks = computed(() => {
    const connected = new Set((this.options()?.platforms ?? []).map((platform) => platform.code));
    return SOCIAL_NETWORKS.filter((network) => connected.has(network.code));
  });

  /** Noms des comptes raccordés d'un réseau, pour l'afficher à côté de son logo. */
  protected accountNames(code: SocialNetworkCode): string {
    const platform = this.options()?.platforms.find((entry) => entry.code === code);
    return platform ? platform.accounts.map((account) => account.name).join(', ') : '';
  }
  /** Formats proposés : ceux de la base, dans son ordre. */
  protected readonly formats = this.formatsStore.formatCodes;
  protected readonly formatsError = this.formatsStore.error;
  protected readonly formatLabels = PUBLICATION_FORMAT_LABELS;
  protected readonly trail: readonly string[] = ['Publier', 'Créer une publication'];

  /* ---------- 1 · format ---------- */

  protected readonly format = signal<PublicationFormat | null>(null);

  /** Format en attente de confirmation, quand le changement efface du travail. */
  protected readonly pendingFormat = signal<PublicationFormat | null>(null);
  protected readonly resetNotice = signal<string | null>(null);

  /** Bornes du format retenu. Sans format, rien n'est permis. */
  protected readonly activeBounds = computed(() => {
    const format = this.format();
    return format ? (this.formatsStore.bounds()[format] ?? null) : null;
  });

  /** Ce format attend-il des médias ? « Texte seul » n'en attend aucun. */
  protected readonly wantsMedia = computed(() => (this.activeBounds()?.maxMediaCount ?? 0) > 0);

  /** Types de fichiers ouverts au sélecteur, selon le format. */
  protected readonly acceptAttribute = computed(() => {
    const accepts = this.activeBounds()?.accepts ?? [];
    const parts: string[] = [];
    if (accepts.includes('image')) parts.push('image/*');
    if (accepts.includes('video')) parts.push('video/*');
    if (accepts.includes('document')) parts.push('application/pdf');
    return parts.join(',');
  });

  /**
   * Choisit un format.
   *
   * Changer de format réinitialise les réseaux, les médias et les
   * légendes : ils dépendent tous du format. On demande confirmation
   * seulement s'il y a quelque chose à perdre — sinon le clic serait
   * ralenti pour rien.
   */
  protected chooseFormat(next: PublicationFormat): void {
    if (this.format() === next) return;
    if (this.format() === null || !this.hasWorkToLose()) {
      this.applyFormat(next);
      return;
    }
    this.pendingFormat.set(next);
  }

  protected confirmFormatChange(): void {
    const next = this.pendingFormat();
    if (!next) return;
    this.applyFormat(next);
    this.pendingFormat.set(null);
    this.resetNotice.set(
      `Format passé à « ${this.formatLabels[next].toLowerCase()} » : réseaux, médias et légendes ont été réinitialisés.`,
    );
  }

  protected cancelFormatChange(): void {
    this.pendingFormat.set(null);
  }

  /** Y a-t-il une saisie que le changement de format effacerait ? */
  private hasWorkToLose(): boolean {
    return (
      this.media().length > 0 ||
      this.selectedNetworks().size > 0 ||
      Object.values(this.captions()).some((text) => text.trim().length > 0)
    );
  }

  private applyFormat(next: PublicationFormat): void {
    for (const item of this.media()) URL.revokeObjectURL(item.rawUrl);
    this.media.set([]);
    this.selectedNetworks.set(new Set());
    this.captions.set({});
    this.importError.set(null);
    this.format.set(next);
  }

  /* ---------- 2 · réseaux ---------- */

  protected readonly selectedNetworks = signal<ReadonlySet<SocialNetworkCode>>(new Set());

  /** Ce réseau accepte-t-il le format retenu ? */
  protected isNetworkAvailable(code: SocialNetworkCode): boolean {
    const format = this.format();
    return format !== null && this.formatsStore.acceptsFormat(code, format);
  }

  /** Pourquoi un réseau est fermé — affiché à côté de son nom. */
  protected networkReason(code: SocialNetworkCode): string {
    const format = this.format();
    if (!format) return 'Choisissez un format.';
    return `${this.formatLabels[format]} n'est pas accepté ici.`;
  }

  protected toggleNetwork(code: SocialNetworkCode): void {
    if (!this.isNetworkAvailable(code)) return;
    this.selectedNetworks.update((current) => {
      const next = new Set(current);
      if (!next.delete(code)) next.add(code);
      return next;
    });
    // L'aperçu doit rester sur un réseau réellement visé.
    const selected = [...this.selectedNetworks()];
    if (selected.length && !this.selectedNetworks().has(this.previewNetwork())) {
      this.previewNetwork.set(selected[0]);
    }
  }

  protected readonly selectedNetworkList = computed(() =>
    this.networks().filter((network) => this.selectedNetworks().has(network.code)),
  );

  protected readonly selectedNetworkLabels = computed(() =>
    this.selectedNetworkList().map((network) => network.label),
  );

  /* ---------- 3 · médias ---------- */

  protected readonly media = signal<readonly MediaItem[]>([]);
  protected readonly isDragOver = signal(false);
  protected readonly importError = signal<string | null>(null);
  private nextMediaId = 1;
  private dragIndex: number | null = null;

  constructor() {
    // Les URL d'objet survivent au composant : sans révocation, le
    // navigateur garde les fichiers en mémoire jusqu'au rechargement.
    inject(DestroyRef).onDestroy(() => {
      for (const item of this.media()) URL.revokeObjectURL(item.rawUrl);
    });
  }

  protected readonly hasMedia = computed(() => this.media().length > 0);
  protected readonly mediaCount = computed(() => this.media().length);

  /** Place restante avant le plafond du format. */
  protected readonly remainingSlots = computed(() => {
    const max = this.activeBounds()?.maxMediaCount ?? 0;
    return Math.max(0, max - this.media().length);
  });

  /** Première vidéo importée — celle dont on affiche la durée. */
  protected readonly firstVideo = computed(
    () => this.media().find((item) => item.kind === 'video') ?? null,
  );

  protected onFilesSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.addFiles(input.files);
    // Remettre le champ à zéro : sans cela, réimporter le même fichier
    // ne déclenche pas d'événement.
    input.value = '';
  }

  protected onDrop(event: DragEvent): void {
    event.preventDefault();
    this.isDragOver.set(false);
    this.addFiles(event.dataTransfer?.files ?? null);
  }

  protected onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.isDragOver.set(true);
  }

  protected onDragLeave(): void {
    this.isDragOver.set(false);
  }

  /**
   * Ajoute des fichiers, en appliquant les règles du format.
   *
   * Trois refus possibles, dits séparément : nature de fichier non
   * attendue par le format, plafond atteint, et doublon. Un même média ne
   * peut pas figurer deux fois dans un carrousel — la base l'interdit par
   * une contrainte d'unicité, l'écran le dit avant.
   */
  private addFiles(files: FileList | null): void {
    const bounds = this.activeBounds();
    if (!bounds || !files || files.length === 0) return;
    // La liste ne change pas pendant l'envoi : un fichier ajouté entre-temps serait oublié.
    if (this.isSending() || !this.canUploadMedia()) return;
    this.importError.set(null);

    const wrongKind: string[] = [];
    const duplicates: string[] = [];
    let overflow = false;

    for (const file of Array.from(files)) {
      const kind = detectKind(file);
      if (!kind || !bounds.accepts.includes(kind)) {
        wrongKind.push(file.name);
        continue;
      }
      if (this.media().some((item) => item.name === file.name && item.sizeBytes === file.size)) {
        duplicates.push(file.name);
        continue;
      }
      if (this.media().length >= bounds.maxMediaCount) {
        overflow = true;
        continue;
      }

      const rawUrl = URL.createObjectURL(file);
      const item: MediaItem = {
        id: this.nextMediaId++,
        name: file.name,
        kind,
        url: this.sanitizer.bypassSecurityTrustUrl(rawUrl),
        rawUrl,
        sizeLabel: formatSize(file.size),
        sizeBytes: file.size,
        durationLabel: null,
        durationSeconds: null,
        file,
        idMedia: null,
      };
      this.media.update((current) => [...current, item]);
      if (kind === 'video') this.readDuration(item);
    }

    const messages: string[] = [];
    if (wrongKind.length) {
      messages.push(
        `${wrongKind.join(', ')} — ce format attend ${describeAccepts(bounds.accepts)}.`,
      );
    }
    if (duplicates.length) {
      messages.push(
        `${duplicates.join(', ')} — déjà dans la sélection. Un même média ne peut figurer qu'une fois.`,
      );
    }
    if (overflow) {
      messages.push(
        `Plafond atteint : ${bounds.maxMediaCount} média${bounds.maxMediaCount > 1 ? 's' : ''} au maximum pour ce format.`,
      );
    }
    this.importError.set(messages.length ? messages.join(' ') : null);
  }

  /** Relève la durée réelle du fichier vidéo, sans le lire. */
  private readDuration(item: MediaItem): void {
    const probe = document.createElement('video');
    probe.preload = 'metadata';
    probe.onloadedmetadata = () => {
      const seconds = Math.round(probe.duration);
      this.media.update((current) =>
        current.map((entry) =>
          entry.id === item.id
            ? { ...entry, durationSeconds: seconds, durationLabel: formatDuration(seconds) }
            : entry,
        ),
      );
    };
    probe.src = item.rawUrl;
  }

  protected removeMedia(id: number): void {
    const item = this.media().find((entry) => entry.id === id);
    if (item) URL.revokeObjectURL(item.rawUrl);
    this.media.update((current) => current.filter((entry) => entry.id !== id));
    this.importError.set(null);
  }

  /**
   * Déplace un média dans l'ordre du carrousel.
   *
   * C'est ce geste qui fixe `carousel_position` : la position d'une
   * vignette est son rang dans la liste, à partir de 1.
   */
  protected moveMedia(from: number, to: number): void {
    if (to < 0 || to >= this.media().length || from === to) return;
    this.media.update((current) => {
      const next = [...current];
      const [moved] = next.splice(from, 1);
      next.splice(to, 0, moved);
      return next;
    });
  }

  protected onTileDragStart(index: number): void {
    this.dragIndex = index;
  }

  protected onTileDragOver(event: DragEvent): void {
    event.preventDefault();
  }

  protected onTileDrop(index: number, event: DragEvent): void {
    event.preventDefault();
    event.stopPropagation();
    if (this.dragIndex !== null) this.moveMedia(this.dragIndex, index);
    this.dragIndex = null;
  }

  /* ---------- 4 · légendes ---------- */

  /**
   * Une légende par réseau.
   *
   * La légende vit sur la cible, pas sur la publication : les limites de
   * longueur diffèrent d'un réseau à l'autre, et une proposition générée
   * par l'IA est produite par plateforme.
   */
  protected readonly captions = signal<Readonly<Partial<Record<SocialNetworkCode, string>>>>({});

  protected captionFor(code: SocialNetworkCode): string {
    return this.captions()[code] ?? '';
  }

  protected setCaption(code: SocialNetworkCode, text: string): void {
    this.captions.update((current) => ({ ...current, [code]: text }));
  }

  /** Longueur maximale d'une légende sur ce réseau ; `null` : pas de limite connue. */
  protected captionLimit(code: SocialNetworkCode): number | null {
    return this.formatsStore.captionLimit(code);
  }

  protected isCaptionOverLimit(code: SocialNetworkCode): boolean {
    const limit = this.captionLimit(code);
    return limit !== null && this.captionFor(code).length > limit;
  }

  protected hintOf(format: PublicationFormat): string {
    return this.formatsStore.hintOf(format);
  }

  /** Recopie une légende sur tous les autres réseaux visés. */
  protected copyCaptionToAll(source: SocialNetworkCode): void {
    const text = this.captionFor(source);
    this.captions.update((current) => {
      const next = { ...current };
      for (const network of this.selectedNetworkList()) next[network.code] = text;
      return next;
    });
  }

  protected readonly hasEmptyCaption = computed(() =>
    this.selectedNetworkList().some((network) => !this.captionFor(network.code).trim()),
  );

  protected readonly hasCaptionOverLimit = computed(() =>
    this.selectedNetworkList().some((network) => this.isCaptionOverLimit(network.code)),
  );

  /* ---------- aperçu ---------- */

  protected readonly previewNetwork = signal<SocialNetworkCode>('instagram');

  /** Rapport d'image de l'aperçu, selon le format retenu. */
  protected readonly previewRatio = computed(() => {
    const format = this.format();
    if (format === 'reel' || format === 'story') return '9 / 16';
    if (format === 'video') return '16 / 9';
    return '4 / 5';
  });

  /** Média montré dans l'aperçu : le premier de l'ordre retenu. */
  protected readonly previewMedia = computed(() => this.media()[0] ?? null);

  protected readonly previewCaption = computed(() => this.captionFor(this.previewNetwork()));

  /* ---------- événement lié ---------- */

  /**
   * Lien facultatif avec un événement — une ligne de `meeting_publications`.
   *
   * L'ordre est celui de la décision du 11/11/2026 : on choisit l'événement
   * d'abord, puis le type de publication. Le type reste grisé tant
   * qu'aucun événement n'est choisi, et ses valeurs dépendent du statut de
   * l'événement : promotion avant la séance, compte rendu ou rediffusion après.
   * La vidéo d'une rediffusion s'importe à l'étape « Médias », comme toute vidéo.
   */
  protected readonly webinarOptions = computed<readonly WebinarOptionDto[]>(
    () => this.options()?.webinars ?? [],
  );
  protected readonly linkedWebinarId = signal<number | null>(null);
  /** Code du rôle (`promotion`, `summary`, `replay`, `other`). */
  protected readonly linkedType = signal<string | null>(null);

  protected readonly linkedWebinar = computed<WebinarOptionDto | null>(() => {
    const id = this.linkedWebinarId();
    return id === null
      ? null
      : (this.webinarOptions().find((webinar) => webinar.id_webinars === id) ?? null);
  });

  /** Valeur de la liste déroulante, qui ne manipule que des chaînes. */
  protected readonly linkedWebinarKey = computed(() => String(this.linkedWebinarId() ?? ''));

  /** Types de publication permis pour un webinaire : une seule règle, pour la liste comme pour la présélection. */
  private rolesFor(webinar: WebinarOptionDto | null): readonly WebinarRoleOptionDto[] {
    if (!webinar) return [];
    const allowed = webinar.status_code === 'past' ? PAST_ROLES : UPCOMING_ROLES;
    return (this.options()?.webinar_roles ?? []).filter((role) => allowed.includes(role.code));
  }

  protected readonly availableTypes = computed<readonly WebinarRoleOptionDto[]>(() =>
    this.rolesFor(this.linkedWebinar()),
  );

  protected readonly linkedTypeLabel = computed(
    () => this.availableTypes().find((role) => role.code === this.linkedType())?.label ?? '—',
  );

  /** Fragment ajouté au message de confirmation quand un événement est lié. */
  protected readonly linkedSummary = computed(() => {
    const webinar = this.linkedWebinar();
    return webinar && this.linkedType()
      ? `, liée à « ${webinar.title} » (${this.linkedTypeLabel().toLowerCase()})`
      : '';
  });

  protected chooseWebinar(value: string): void {
    const id = value === '' ? null : Number(value);
    this.linkedWebinarId.set(id);
    const webinar =
      id === null ? null : (this.webinarOptions().find((w) => w.id_webinars === id) ?? null);
    const types = this.rolesFor(webinar);
    // Un seul type possible : il est présélectionné. Sinon, l'utilisateur choisit.
    this.linkedType.set(types.length === 1 ? types[0].code : null);
  }

  protected chooseType(value: string): void {
    this.linkedType.set(value === '' ? null : value);
  }

  protected webinarOptionLabel(webinar: WebinarOptionDto): string {
    const when = webinar.starts_at
      ? new Date(webinar.starts_at).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' })
      : 'sans date';
    const state =
      webinar.status_code === 'draft'
        ? ' (brouillon)'
        : webinar.status_code === 'past'
          ? ' (passé)'
          : webinar.status_code === 'cancelled'
            ? ' (annulé)'
            : '';
    return `${webinar.title} — ${when}${state}`;
  }

  /* ---------- programmation et envoi ---------- */

  protected readonly timing = signal<Timing>('scheduled');
  /** Par défaut demain matin : une date passée n'est jamais proposée. */
  protected readonly scheduledDate = signal(localToday(1));
  protected readonly scheduledTime = signal('09:00');
  /** Premier jour programmable : aujourd'hui. */
  protected readonly minDate = localToday();

  protected readonly isSummaryOpen = signal(false);
  protected readonly successMessage = signal<string | null>(null);
  protected readonly draftMessage = signal<string | null>(null);

  protected readonly canSubmit = computed(() => this.blockers().length === 0);

  /** Ce qui manque encore, listé sous le bouton d'envoi. */
  protected readonly blockers = computed<readonly string[]>(() => {
    const bounds = this.activeBounds();
    const missing: string[] = [];
    if (!bounds) return ['un format'];
    if (bounds.minMediaCount > 0 && !this.canUploadMedia()) {
      missing.push('le droit de joindre des fichiers (« create_publications »)');
    }
    if (this.selectedNetworks().size === 0) missing.push('au moins un réseau');
    if (this.mediaCount() < bounds.minMediaCount) {
      const need = bounds.minMediaCount - this.mediaCount();
      missing.push(`${need} média${need > 1 ? 's' : ''} de plus`);
    }
    if (this.selectedNetworks().size > 0 && this.hasEmptyCaption()) {
      missing.push('une légende pour chaque réseau');
    }
    if (this.hasCaptionOverLimit()) missing.push('des légendes sous la limite');
    if (this.linkedWebinarId() !== null && this.linkedType() === null) {
      missing.push("le type de publication pour l'événement lié");
    }
    if (this.timing() === 'scheduled' && !this.isScheduleInFuture()) {
      missing.push('une date de publication dans le futur');
    }
    return missing;
  });

  /** L'instant programmé, ou `null` tant que la date ou l'heure est incomplète. */
  private scheduledInstant(): Date | null {
    const [year, month, day] = this.scheduledDate().split('-').map(Number);
    const [hour, minute] = this.scheduledTime().split(':').map(Number);
    if ([year, month, day, hour, minute].some(Number.isNaN)) return null;
    return new Date(Date.UTC(year, month - 1, day, hour - LOCAL_UTC_OFFSET, minute));
  }

  /** PUB-7 : la date programmée doit être à venir (le serveur le vérifie aussi). */
  protected readonly isScheduleInFuture = computed(() => {
    const instant = this.scheduledInstant();
    return instant !== null && instant.getTime() > Date.now();
  });

  /** Ce qui attend la publication une fois approuvée : dit vrai, jamais « publiée ». */
  protected readonly sendingNote = computed(() =>
    this.sendingEnabled()
      ? "Une fois approuvée, elle part vers les réseaux à l'heure choisie."
      : "L'envoi vers les réseaux n'est pas activé : même approuvée, elle ne partira pas toute seule.",
  );

  /** Date et heure de programmation, telles que saisies (UTC+3). */
  protected readonly localSchedule = computed(() => {
    if (this.timing() === 'now') return 'dès validation';
    return `${formatDate(this.scheduledDate())} à ${this.scheduledTime()}`;
  });

  /**
   * La même échéance exprimée en GMT.
   *
   * Les plateformes raisonnent en UTC : afficher les deux évite de
   * découvrir après coup qu'une publication est partie trois heures trop
   * tôt.
   */
  protected readonly gmtSchedule = computed(() => {
    if (this.timing() === 'now') return null;
    const [year, month, day] = this.scheduledDate().split('-').map(Number);
    const [hour, minute] = this.scheduledTime().split(':').map(Number);
    if ([year, month, day, hour, minute].some(Number.isNaN)) return null;
    const utc = new Date(Date.UTC(year, month - 1, day, hour - LOCAL_UTC_OFFSET, minute));
    return `${formatDate(utc.toISOString().slice(0, 10))} à ${utc
      .toISOString()
      .slice(11, 16)} GMT`;
  });

  protected openSummary(): void {
    if (!this.canSubmit()) return;
    this.successMessage.set(null);
    this.isSummaryOpen.set(true);
  }

  protected closeSummary(): void {
    this.isSummaryOpen.set(false);
  }

  protected async confirmSend(): Promise<void> {
    if (this.isSending()) return;
    const format = this.format();
    if (!format) return;

    this.isSending.set(true);
    this.sendError.set(null);
    this.draftMessage.set(null);
    try {
      const created = await this.publicationsApi.create(await this.buildPayload(true));
      this.isSummaryOpen.set(false);
      this.createdPublicationId.set(created.id_publications);
      const networks = this.selectedNetworkLabels().join(', ');
      const when = this.timing() === 'now' ? 'dès validation' : this.localSchedule();
      this.successMessage.set(
        `Publication « ${created.title} » envoyée à la validation pour ${networks}, départ ${when}${this.linkedSummary()}. Le validateur a reçu une notification. Rien n'est publié avant son approbation. ${this.sendingNote()}`,
      );
      void this.badgeStore.refresh();
    } catch (error) {
      this.isSummaryOpen.set(false);
      this.sendError.set(
        this.messageOf(error, "Impossible d'envoyer la publication à la validation."),
      );
    } finally {
      this.uploadProgress.set(null);
      this.isSending.set(false);
    }
  }

  protected async saveDraft(): Promise<void> {
    if (this.isSending()) return;
    const format = this.format() ?? 'text';
    const networks = [...this.selectedNetworks()];
    if (networks.length === 0) {
      this.draftMessage.set('Choisissez au moins un réseau avant d’enregistrer le brouillon.');
      return;
    }
    if (this.timing() === 'scheduled' && !this.isScheduleInFuture()) {
      this.draftMessage.set('Choisissez une date de publication dans le futur.');
      return;
    }
    if (this.linkedWebinarId() !== null && this.linkedType() === null) {
      this.draftMessage.set("Choisissez le type de publication pour l'événement lié.");
      return;
    }

    this.isSending.set(true);
    this.sendError.set(null);
    this.successMessage.set(null);
    try {
      const created = await this.publicationsApi.create(await this.buildPayload(false, format));
      this.createdPublicationId.set(created.id_publications);
      this.draftMessage.set(`Brouillon « ${created.title} » enregistré.`);
    } catch (error) {
      this.draftMessage.set(null);
      this.sendError.set(this.messageOf(error, "Impossible d'enregistrer le brouillon."));
    } finally {
      this.uploadProgress.set(null);
      this.isSending.set(false);
    }
  }

  /** Le message du serveur s'il en a un, sinon la phrase de repli. */
  private messageOf(error: unknown, fallback: string): string {
    if (error instanceof DepositError) return error.message;
    const apiError = toApiError(error);
    return apiError.code === 'unknown_error' || apiError.code === 'http_error'
      ? fallback
      : apiError.message;
  }

  /**
   * PUB-3 : dépose dans la Médiathèque les fichiers qui n'y sont pas encore.
   *
   * Un fichier déjà déposé garde son identifiant : réessayer après une erreur ne le
   * dépose pas deux fois. L'ordre des médias est celui de l'écran.
   */
  private async depositMedia(): Promise<PublicationMediaItemDto[]> {
    const pending = this.media().filter((item) => item.idMedia === null);
    let done = 0;
    for (const item of pending) {
      done += 1;
      this.uploadProgress.set(`Dépôt dans la Médiathèque : ${done} sur ${pending.length}…`);
      try {
        const stored = await this.mediaApi.upload(item.file);
        this.media.update((current) =>
          current.map((entry) =>
            entry.id === item.id ? { ...entry, idMedia: stored.id_media } : entry,
          ),
        );
      } catch (error) {
        throw new DepositError(
          `« ${item.name} » n'a pas pu être déposé dans la Médiathèque : ${toApiError(error).message}`,
        );
      }
    }
    return this.media().flatMap((item) => (item.idMedia === null ? [] : [{ id_media: item.idMedia }]));
  }

  private async buildPayload(
    submitForValidation: boolean,
    fallbackFormat?: PublicationFormat,
  ): Promise<PublicationCreateInput> {
    const format = this.format() ?? fallbackFormat ?? 'text';
    const networks = [...this.selectedNetworks()];
    const captionsMap: Record<string, string> = {};
    for (const code of networks) {
      captionsMap[code] = this.captionFor(code);
    }
    const primaryCaption =
      networks.map((code) => this.captionFor(code).trim()).find((text) => text.length > 0) ?? '';
    const derivedTitle =
      this.title().trim() ||
      primaryCaption.split('\n')[0].slice(0, 80).trim() ||
      `Publication ${this.formatLabels[format]}`;

    const mediaItems = await this.depositMedia();
    const scheduledIso =
      this.timing() === 'scheduled' ? (this.scheduledInstant()?.toISOString() ?? null) : null;
    const validatorId = this.selectedValidatorId() ? Number(this.selectedValidatorId()) : null;
    const webinarId = this.linkedWebinarId();

    return {
      title: derivedTitle,
      caption: primaryCaption,
      captions_by_platform: captionsMap,
      format_code: format,
      platform_codes: networks,
      media_items: mediaItems,
      scheduled_at: scheduledIso,
      id_users_validator: validatorId,
      id_webinars: webinarId,
      webinar_role_code: webinarId === null ? null : this.linkedType(),
      submit_for_validation: submitForValidation,
    };
  }
}

/** Nature d'un fichier, d'après son type MIME. */
function detectKind(file: File): MediaKind | null {
  if (file.type.startsWith('image/')) return 'image';
  if (file.type.startsWith('video/')) return 'video';
  if (file.type === 'application/pdf') return 'document';
  return null;
}

/** Phrase disant ce qu'un format accepte. */
function describeAccepts(accepts: readonly MediaKind[]): string {
  const words = accepts.map((kind) =>
    kind === 'image' ? 'des images' : kind === 'video' ? 'une vidéo' : 'un PDF',
  );
  if (words.length === 0) return 'aucun média';
  if (words.length === 1) return words[0];
  return `${words.slice(0, -1).join(', ')} ou ${words[words.length - 1]}`;
}

/** Taille de fichier lisible. */
function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} ko`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} Mo`;
}

/** Durée en minutes et secondes. */
function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds)) return '—';
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return minutes > 0 ? `${minutes} min ${String(rest).padStart(2, '0')} s` : `${rest} s`;
}

/** Date au format « 12 octobre 2026 ». */
function formatDate(iso: string): string {
  const date = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString('fr-FR', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  });
}
