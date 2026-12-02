import { cycleStatusClass, fromLocalInput, toLocalInput } from './publication-cycle';

describe('publication-cycle', () => {
  it("lit l'heure d'Antananarivo (UTC+3) dans un champ datetime-local", () => {
    expect(toLocalInput('2026-12-03T06:00:00Z')).toBe('2026-12-03T09:00');
    expect(toLocalInput(null)).toBe('');
  });

  it("renvoie l'instant UTC d'une saisie à l'heure d'Antananarivo", () => {
    expect(fromLocalInput('2026-12-03T09:00')).toBe('2026-12-03T06:00:00.000Z');
    expect(fromLocalInput('')).toBeNull();
  });

  it('refait le même instant dans les deux sens', () => {
    const iso = '2027-01-01T00:30:00.000Z';
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso);
  });

  it('range chaque statut dans une pastille', () => {
    expect(cycleStatusClass('published')).toContain('status-published');
    expect(cycleStatusClass('pending_review')).toContain('status-review');
    expect(cycleStatusClass('failed')).toContain('status-failed');
    expect(cycleStatusClass('draft')).toContain('status-draft');
    expect(cycleStatusClass('cancelled')).toContain('status-draft');
  });
});
