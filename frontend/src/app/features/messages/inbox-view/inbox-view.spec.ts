import { TestBed } from '@angular/core/testing';

import { MessagesApi } from '../../../core/api/messages.api';
import { Session } from '../../../core/services/session';
import { InboxView } from './inbox-view';

describe('InboxView', () => {
  const page = (total: number, numero: number) => ({
    items: [],
    total,
    page: numero,
    size: 50,
    counts: { pending: total },
    simulation: true,
  });

  function creer(api: Partial<Record<keyof MessagesApi, unknown>>) {
    TestBed.configureTestingModule({
      providers: [
        { provide: MessagesApi, useValue: api },
        { provide: Session, useValue: { has: () => true } },
      ],
    });
    TestBed.overrideComponent(InboxView, { set: { template: '', imports: [] } });
    const fixture = TestBed.createComponent(InboxView);
    // Les membres du composant sont protégés : l'essai les atteint tels que le gabarit.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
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

  it('annonce au cadre le nombre de conversations à répondre', async () => {
    const inbox = creer({ list: async () => page(3, 1) });
    const annonces: number[] = [];
    inbox.pendingChange.subscribe((n: number) => annonces.push(n));

    await inbox.load();
    TestBed.tick();

    expect(annonces).toEqual([3]);
  });
});
