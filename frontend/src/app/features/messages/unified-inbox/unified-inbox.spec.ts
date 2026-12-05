import { TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { of } from 'rxjs';

import { MessagesApi } from '../../../core/api/messages.api';
import { Session } from '../../../core/services/session';
import { UnifiedInbox, windowState } from './unified-inbox';

describe('windowState', () => {
  const maintenant = Date.parse('2026-12-05T10:00:00Z');
  const dans = (minutes: number): string => new Date(maintenant + minutes * 60_000).toISOString();

  it('donne le temps restant et signale une fin proche', () => {
    expect(windowState(dans(23 * 60 + 5), maintenant)).toEqual({
      tone: 'ok',
      label: 'Reste 23 h 5 min',
    });
    expect(windowState(dans(45), maintenant)).toEqual({ tone: 'soon', label: 'Reste 45 min' });
  });

  it('ferme la fenêtre à son terme et ignore les canaux sans limite', () => {
    expect(windowState(dans(0), maintenant)?.tone).toBe('closed');
    expect(windowState(null, maintenant)).toBeNull();
  });
});

describe('UnifiedInbox', () => {
  const page = (total: number, numero: number) => ({
    items: [],
    total,
    page: numero,
    size: 50,
    counts: {},
    simulation: true,
  });

  function creer(api: Partial<Record<keyof MessagesApi, unknown>>) {
    TestBed.configureTestingModule({
      providers: [
        { provide: MessagesApi, useValue: api },
        { provide: Session, useValue: { has: () => true } },
        { provide: ActivatedRoute, useValue: { queryParamMap: of(new Map()) } },
      ],
    });
    TestBed.overrideComponent(UnifiedInbox, { set: { template: '', imports: [] } });
    const fixture = TestBed.createComponent(UnifiedInbox);
    // Les membres du composant sont protégés : l'essai les atteint tels que le gabarit.
    return fixture.componentInstance as any;
  }

  it('revient à la dernière page quand la page courante disparaît', async () => {
    const demandees: number[] = [];
    const inbox = creer({
      list: async (requete: { page: number }) => {
        demandees.push(requete.page);
        return page(50, requete.page);
      },
    });

    inbox.page.set(2);
    await inbox.load();

    expect(inbox.page()).toBe(1);
    expect(demandees.slice(-2)).toEqual([2, 1]);
  });

  it('garde l’erreur d’envoi et ce qui est tapé pendant l’envoi', async () => {
    let finir: (erreur?: Error) => void = () => undefined;
    const inbox = creer({
      list: async () => page(1, 1),
      get: async () => ({ id: 7, window_expires_at: null, reply_blocked_reason: null }),
      reply: () =>
        new Promise((resoudre, rejeter) => {
          finir = (erreur) => (erreur ? rejeter(erreur) : resoudre({ id: 7 }));
        }),
    });
    inbox.selectedId.set(7);

    inbox.write('Premier');
    const refuse = inbox.send();
    finir(new Error('panne'));
    await refuse;
    await inbox.load();
    expect(inbox.errors().length).toBe(1);
    expect(inbox.reply()).toBe('Premier');

    const envoi = inbox.send();
    inbox.write('Une autre idée');
    finir();
    await envoi;
    expect(inbox.reply()).toBe('Une autre idée');
    expect(inbox.errors()).toEqual([]);
  });
});
