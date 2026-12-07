import { Injectable, inject, signal } from '@angular/core';
import { NotificationsApi, NotificationStatsDto } from '../api/notifications.api';

/**
 * État léger partagé pour le compteur de notifications non lues (barre latérale)
 * et le rafraîchissement après une action de validation.
 */
@Injectable({ providedIn: 'root' })
export class NotificationBadgeStore {
  private readonly api = inject(NotificationsApi);
  /** Numéro de séquence partagé : toute réponse plus ancienne qu'une écriture plus récente est ignorée. */
  private writeSeq = 0;

  readonly unreadCount = signal<number>(0);
  readonly stats = signal<NotificationStatsDto | null>(null);

  /** Ouvre une nouvelle écriture de statistiques et renvoie son numéro de séquence. */
  beginWrite(): number {
    return ++this.writeSeq;
  }

  async refresh(): Promise<void> {
    const seq = this.beginWrite();
    try {
      const data = await this.api.stats();
      if (seq !== this.writeSeq) return;
      this.stats.set(data);
      this.unreadCount.set(data.unread);
    } catch {
      // Silencieux : le compteur ne doit pas bloquer la navigation.
    }
  }

  setFromStats(data: NotificationStatsDto, seq?: number): void {
    if (seq !== undefined) {
      if (seq !== this.writeSeq) return;
    } else {
      this.writeSeq += 1;
    }
    this.stats.set(data);
    this.unreadCount.set(data.unread);
  }
}
