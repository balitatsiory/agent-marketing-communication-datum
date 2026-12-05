import { windowState } from './unified-inbox';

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
