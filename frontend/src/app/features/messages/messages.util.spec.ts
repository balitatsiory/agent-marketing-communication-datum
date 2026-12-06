import { durationLabel } from './messages-stats/messages-stats';
import { elapsedLabel, initialsOf, windowInfo } from './messages.util';

describe('windowInfo', () => {
  const maintenant = Date.parse('2026-12-05T10:00:00Z');
  const dans = (minutes: number): string => new Date(maintenant + minutes * 60_000).toISOString();

  it('donne le temps restant et signale une fin proche', () => {
    expect(windowInfo(dans(23 * 60 + 5), maintenant)).toEqual(jasmine.objectContaining({
      state: 'active',
      label: 'Fenêtre active',
      short: '23h 05m',
    }));
    expect(windowInfo(dans(45), maintenant)).toEqual(jasmine.objectContaining({
      state: 'warning',
      label: 'Alerte < 4 h',
      formatted: '00h 45m 00s',
    }));
  });

  it('ferme la fenêtre à son terme et ignore les canaux sans limite', () => {
    expect(windowInfo(dans(0), maintenant)?.state).toBe('expired');
    expect(windowInfo(null, maintenant)).toBeNull();
  });

  it('remplit la jauge sans jamais la vider tout à fait avant la fin', () => {
    expect(windowInfo(dans(24 * 60), maintenant)?.percent).toBe(100);
    expect(windowInfo(dans(1), maintenant)?.percent).toBe(2);
  });
});

describe('libellés de la messagerie', () => {
  it('dit depuis quand les données sont à jour', () => {
    expect(elapsedLabel(2_000)).toBe("Actualisé à l'instant");
    expect(elapsedLabel(42_000)).toBe('Actualisé il y a 42 s');
    expect(elapsedLabel(125_000)).toBe('Actualisé il y a 2 min 05 s');
  });

  it('tire les initiales d’un nom, avec un repli', () => {
    expect(initialsOf('Hery Rakoto Andry')).toBe('HR');
    expect(initialsOf('lova.dev')).toBe('L');
    expect(initialsOf(null)).toBe('?');
  });

  it('écrit un délai de réponse', () => {
    expect(durationLabel(null)).toBe('—');
    expect(durationLabel(0.4)).toBe('< 1 min');
    expect(durationLabel(14)).toBe('14 min');
    expect(durationLabel(125)).toBe('2 h 05');
  });
});
