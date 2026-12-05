import { DatePipe, DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';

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
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';
import { NetworkLogo } from '../../../shared/network-logo/network-logo';

export const CHANNEL_LABELS: Readonly<Record<MessageChannel, string>> = {
  dm: 'Message privé',
  comment: 'Commentaire',
  mention: 'Mention',
};

const ATTACHMENT_LABELS: Readonly<Record<string, string>> = {
  image: 'Image',
  video: 'Vidéo',
  audio: 'Message vocal',
  file: 'Fichier',
};

const HEURE = 3_600_000;
const ACTUALISATION = 30_000;

/** Ce qui reste de la fenêtre de 24 h, ou `null` : le canal n'en a pas. */
export function windowState(
  expires: string | null,
  now: number,
): { readonly tone: 'ok' | 'soon' | 'closed'; readonly label: string } | null {
  if (!expires) return null;
  const reste = new Date(expires).getTime() - now;
  if (reste <= 0) return { tone: 'closed', label: 'Fenêtre fermée' };
  const heures = Math.floor(reste / HEURE);
  const minutes = Math.floor((reste % HEURE) / 60_000);
  return {
    tone: reste <= 4 * HEURE ? 'soon' : 'ok',
    label: heures > 0 ? `Reste ${heures} h ${minutes} min` : `Reste ${minutes} min`,
  };
}

/**
 * Messagerie unifiée : filtres, file des conversations, fil ouvert.
 *
 * Les messages privés, commentaires et mentions de Facebook et Instagram.
 * Rien ne part sans une action explicite : le brouillon de l'IA s'insère dans
 * la zone de saisie, c'est une personne qui l'envoie.
 */
@Component({
  selector: 'app-unified-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, DecimalPipe, FormsModule, Topbar, Icon, NetworkLogo],
  templateUrl: './unified-inbox.html',
  styleUrl: './unified-inbox.scss',
})
export class UnifiedInbox {
  private readonly api = inject(MessagesApi);
  private readonly session = inject(Session);

  protected readonly channelLabels = CHANNEL_LABELS;
  protected readonly channels: readonly MessageChannel[] = ['dm', 'comment', 'mention'];
  protected readonly platforms: readonly { code: MessagePlatform; label: string }[] = [
    { code: 'facebook', label: 'Facebook' },
    { code: 'instagram', label: 'Instagram' },
  ];
  protected readonly statuses: readonly { code: ConversationStatus; label: string }[] = [
    { code: 'pending', label: 'À répondre' },
    { code: 'replied', label: 'Répondues' },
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
  protected readonly action = computed(() => {
    const id = this.selectedId();
    return id === null ? null : (this.busy().get(id) ?? null);
  });
  protected readonly reply = computed(() => {
    const id = this.selectedId();
    return id === null ? '' : (this.saisies().get(id) ?? '');
  });
  protected readonly window = computed(() =>
    windowState(this.conversation()?.window_expires_at ?? null, this.now()),
  );
  protected readonly blocked = computed(() => {
    if (this.window()?.tone === 'closed') {
      return (
        this.conversation()?.reply_blocked_reason ??
        'La fenêtre de réponse de 24 heures est fermée.'
      );
    }
    return this.conversation()?.reply_blocked_reason ?? null;
  });

  private demandeListe = 0;
  private demandeFil = 0;

  constructor() {
    inject(ActivatedRoute)
      .queryParamMap.pipe(takeUntilDestroyed())
      .subscribe((params) => {
        // Une notification ouvre directement sa conversation.
        const id = Number(params.get('conversation'));
        if (Number.isInteger(id) && id > 0) void this.select(id);
      });
    void this.load();
    const minuterie = setInterval(() => {
      this.now.set(Date.now());
      void this.refresh();
    }, ACTUALISATION);
    inject(DestroyRef).onDestroy(() => clearInterval(minuterie));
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

  protected async refresh(): Promise<void> {
    this.now.set(Date.now());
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

  protected name(conversation: ConversationSummaryDto): string {
    return conversation.contact_name ?? 'Contact sans nom';
  }

  protected initials(conversation: ConversationSummaryDto): string {
    const mots = (conversation.contact_name ?? '?').split(/\s+/).filter(Boolean);
    return mots
      .slice(0, 2)
      .map((mot) => mot.charAt(0).toUpperCase())
      .join('');
  }

  protected flag(conversation: ConversationSummaryDto): { css: string; label: string } {
    if (conversation.status === 'replied') return { css: 'flag-done', label: 'Répondue' };
    const fenetre = windowState(conversation.window_expires_at, this.now());
    if (fenetre?.tone === 'closed') return { css: 'flag-late', label: fenetre.label };
    if (fenetre?.tone === 'soon') return { css: 'flag-priority', label: fenetre.label };
    return { css: 'flag-ai', label: conversation.viewed ? 'À répondre' : 'Nouveau' };
  }

  protected attachment(type: string): string {
    return ATTACHMENT_LABELS[type] ?? 'Pièce jointe';
  }
}
