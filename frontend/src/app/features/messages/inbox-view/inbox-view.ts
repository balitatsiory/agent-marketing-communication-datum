import { DatePipe, DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { FormsModule } from '@angular/forms';

import { toApiError } from '../../../core/api/api-error';
import {
  ConversationDto,
  ConversationStatus,
  ConversationSummaryDto,
  InboxPageDto,
  MessageChannel,
  MessageDto,
  MessagePlatform,
  MessagesApi,
} from '../../../core/api/messages.api';
import { Session } from '../../../core/services/session';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';
import {
  ATTACHMENT_LABELS,
  CHANNEL_LABELS,
  CHANNEL_SHORT,
  ORIGIN_LABELS,
  PLATFORM_LABELS,
  elapsedLabel,
  initialsOf,
  toneOf,
  windowInfo,
} from '../messages.util';

const ACTUALISATION = 15_000;
const RECHERCHE_DELAI = 300;

/**
 * Boîte de réception : filtres, file des conversations, fil ouvert et assistant IA.
 *
 * Rien ne part sans une action explicite : le brouillon de l'IA s'insère dans la zone de
 * saisie, c'est une personne qui l'envoie. Ouvrir un fil ne signale rien à Meta
 * (« lecture discrète » : pas de `mark_seen`).
 */
@Component({
  selector: 'app-inbox-view',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, DecimalPipe, FormsModule, Icon, NetworkLogo],
  templateUrl: './inbox-view.html',
  styleUrl: './inbox-view.scss',
})
export class InboxView {
  private readonly api = inject(MessagesApi);
  private readonly session = inject(Session);

  /** Une conversation à ouvrir (lien d'une notification, bouton « Ouvrir » de l'historique). */
  readonly requested = input<number | null>(null);
  /** Nombre de conversations à répondre, pour le badge de l'onglet. */
  readonly pendingChange = output<number>();

  protected readonly channelLabels = CHANNEL_LABELS;
  protected readonly channelShort = CHANNEL_SHORT;
  protected readonly platformLabels = PLATFORM_LABELS;
  protected readonly originLabels = ORIGIN_LABELS;
  protected readonly channels: readonly MessageChannel[] = ['dm', 'comment', 'mention'];
  protected readonly platforms: readonly MessagePlatform[] = ['instagram', 'facebook'];
  protected readonly statuses: readonly { code: ConversationStatus; label: string }[] = [
    { code: 'pending', label: 'En attente' },
    { code: 'replied', label: 'Répondu' },
  ];

  protected readonly canReply = computed(() => this.session.has('reply_messages'));

  protected readonly status = signal<ConversationStatus | null>(null);
  protected readonly channel = signal<MessageChannel | null>(null);
  protected readonly platform = signal<MessagePlatform | null>(null);
  protected readonly search = signal('');
  protected readonly page = signal(1);

  protected readonly inbox = signal<InboxPageDto | null>(null);
  protected readonly selectedId = signal<number | null>(null);
  protected readonly conversation = signal<ConversationDto | null>(null);
  protected readonly now = signal(Date.now());
  protected readonly refreshedAt = signal(Date.now());
  protected readonly spinning = signal(false);

  // Chaque erreur s'efface quand son opération réussit, pas quand une autre passe.
  protected readonly listError = signal<string | null>(null);
  private readonly threadError = signal<{ id: number; message: string } | null>(null);
  private readonly actionError = signal<{ id: number; message: string } | null>(null);
  protected readonly errors = computed(() => {
    const id = this.selectedId();
    const duFil = [this.actionError(), this.threadError()]
      .filter((erreur) => erreur !== null && erreur.id === id)
      .map((erreur) => erreur!.message);
    const liste = this.listError();
    return [...new Set([...(liste ? [liste] : []), ...duFil])];
  });

  /** Une action en cours par conversation : changer de fil ne la perd pas. */
  private readonly busy = signal<ReadonlyMap<number, 'send' | 'draft'>>(new Map());
  private readonly saisies = signal<ReadonlyMap<number, string>>(new Map());

  protected readonly pageCount = computed(() => {
    const inbox = this.inbox();
    return inbox ? Math.max(1, Math.ceil(inbox.total / inbox.size)) : 1;
  });
  protected readonly hasFilter = computed(
    () => !!(this.status() || this.channel() || this.platform() || this.search().trim()),
  );
  protected readonly action = computed(() => {
    const id = this.selectedId();
    return id === null ? null : (this.busy().get(id) ?? null);
  });
  protected readonly reply = computed(() => {
    const id = this.selectedId();
    return id === null ? '' : (this.saisies().get(id) ?? '');
  });
  protected readonly window = computed(() =>
    windowInfo(this.conversation()?.window_expires_at ?? null, this.now()),
  );
  protected readonly blocked = computed(() => {
    if (this.window()?.state === 'expired') {
      return (
        this.conversation()?.reply_blocked_reason ??
        'La fenêtre de réponse de 24 heures est fermée.'
      );
    }
    return this.conversation()?.reply_blocked_reason ?? null;
  });
  protected readonly syncLabel = computed(() => elapsedLabel(this.now() - this.refreshedAt()));

  private demandeListe = 0;
  private demandeFil = 0;
  private rechercheEnAttente: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    effect(() => {
      const id = this.requested();
      if (id !== null) untracked(() => void this.select(id));
    });
    effect(() => {
      const inbox = this.inbox();
      if (inbox) untracked(() => this.pendingChange.emit(inbox.counts.pending));
    });
    void this.load();
    const horloge = setInterval(() => this.now.set(Date.now()), 1000);
    const minuterie = setInterval(() => void this.refresh(false), ACTUALISATION);
    inject(DestroyRef).onDestroy(() => {
      clearInterval(horloge);
      clearInterval(minuterie);
      clearTimeout(this.rechercheEnAttente);
    });
  }

  protected async load(): Promise<void> {
    const demande = ++this.demandeListe;
    try {
      const inbox = await this.api.list({
        status: this.status(),
        channel: this.channel(),
        platform: this.platform(),
        q: this.search(),
        page: this.page(),
      });
      // Une réponse lente à d'anciens filtres ne remplace pas la plus récente.
      if (demande !== this.demandeListe) return;
      this.inbox.set(inbox);
      this.refreshedAt.set(Date.now());
      this.listError.set(null);
      // La page courante a pu disparaître (conversations répondues) : revenir à la dernière.
      const derniere = Math.max(1, Math.ceil(inbox.total / inbox.size));
      if (this.page() > derniere) {
        this.page.set(derniere);
        await this.load();
      }
    } catch (erreur) {
      if (demande === this.demandeListe) this.listError.set(toApiError(erreur).message);
    }
  }

  /** @param manual vrai pour le bouton « Actualiser » : l'icône tourne. */
  protected async refresh(manual = true): Promise<void> {
    this.now.set(Date.now());
    if (manual) {
      this.spinning.set(true);
      setTimeout(() => this.spinning.set(false), 600);
    }
    const id = this.selectedId();
    await Promise.all([this.load(), id === null ? Promise.resolve() : this.reload(id)]);
  }

  protected async select(id: number): Promise<void> {
    this.selectedId.set(id);
    if (this.conversation()?.id !== id) this.conversation.set(null);
    await this.reload(id, true);
    await this.load();
  }

  private async reload(id: number, opening = false): Promise<void> {
    const demande = ++this.demandeFil;
    try {
      const fil = opening ? await this.api.markViewed(id) : await this.api.get(id);
      if (demande !== this.demandeFil || this.selectedId() !== id) return;
      this.conversation.set(fil);
      this.threadError.set(null);
    } catch (erreur) {
      if (demande === this.demandeFil) {
        this.threadError.set({ id, message: toApiError(erreur).message });
      }
    }
  }

  protected filterStatus(value: ConversationStatus | null): void {
    this.status.set(value);
    this.filtered();
  }

  protected filterChannel(value: MessageChannel | null): void {
    this.channel.set(value);
    this.filtered();
  }

  protected filterPlatform(value: MessagePlatform | null): void {
    this.platform.set(value);
    this.filtered();
  }

  protected filterSearch(value: string): void {
    this.search.set(value);
    clearTimeout(this.rechercheEnAttente);
    this.rechercheEnAttente = setTimeout(() => this.filtered(), RECHERCHE_DELAI);
  }

  protected resetFilters(): void {
    this.status.set(null);
    this.channel.set(null);
    this.platform.set(null);
    this.search.set('');
    this.filtered();
  }

  private filtered(): void {
    this.page.set(1);
    void this.load();
  }

  protected goTo(page: number): void {
    this.page.set(page);
    void this.load();
  }

  protected write(text: string): void {
    const id = this.selectedId();
    if (id !== null) this.setReply(id, text);
  }

  protected clear(): void {
    this.write('');
  }

  private setReply(id: number, text: string): void {
    this.saisies.update((saisies) => new Map(saisies).set(id, text));
  }

  protected async send(): Promise<void> {
    const id = this.selectedId();
    const text = this.reply().trim();
    if (id === null || !text || this.blocked()) return;
    await this.act(id, 'send', async () => {
      const fil = await this.api.reply(id, text);
      // La réponse est enregistrée, même en échec : elle se relance depuis le fil.
      // Ce qui a été tapé pendant l'envoi n'est pas parti : on le garde.
      if (this.saisies().get(id)?.trim() === text) this.setReply(id, '');
      return fil;
    });
  }

  protected async retry(message: MessageDto): Promise<void> {
    const id = this.selectedId();
    if (id === null) return;
    await this.act(id, 'send', () => this.api.retry(id, message.id));
  }

  protected async askDraft(): Promise<void> {
    const id = this.selectedId();
    if (id === null) return;
    await this.act(id, 'draft', () => this.api.draft(id));
  }

  protected insertDraft(): void {
    const draft = this.conversation()?.ai?.draft;
    if (draft) this.write(draft);
  }

  private async act(
    id: number,
    kind: 'send' | 'draft',
    call: () => Promise<ConversationDto>,
  ): Promise<void> {
    if (this.busy().has(id)) return;
    this.busy.update((busy) => new Map(busy).set(id, kind));
    this.actionError.set(null);
    try {
      const fil = await call();
      if (this.selectedId() === id) {
        this.demandeFil++;
        this.conversation.set(fil);
      }
    } catch (erreur) {
      this.actionError.set({ id, message: toApiError(erreur).message });
      if (this.selectedId() === id) await this.reload(id);
    } finally {
      this.busy.update((busy) => {
        const suite = new Map(busy);
        suite.delete(id);
        return suite;
      });
      await this.load();
    }
  }

  protected drafting(id: number): boolean {
    return this.busy().get(id) === 'draft';
  }

  protected name(conversation: ConversationSummaryDto): string {
    return conversation.contact_name ?? 'Contact sans nom';
  }

  protected initials(conversation: ConversationSummaryDto): string {
    return initialsOf(conversation.contact_name);
  }

  protected tone(conversation: ConversationSummaryDto): number {
    return toneOf(conversation.id);
  }

  protected windowOf(conversation: ConversationSummaryDto) {
    return windowInfo(conversation.window_expires_at, this.now());
  }

  protected attachment(type: string): string {
    return ATTACHMENT_LABELS[type] ?? 'Pièce jointe';
  }
}
