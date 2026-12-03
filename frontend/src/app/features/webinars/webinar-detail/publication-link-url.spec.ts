import { publicationPageUrl } from './publication-link-url';

describe('publicationPageUrl', () => {
  const base = 'https://iagora.test/';

  it('mène à la fiche du nouveau cycle pour une publication du cycle', () => {
    expect(publicationPageUrl({ id_publications: 5, source: 'cycle' }, base)).toBe(
      'https://iagora.test/publications/cycle/5',
    );
  });

  it("garde l'ancienne fiche pour l'ancien circuit, distincte du même numéro", () => {
    expect(publicationPageUrl({ id_publications: 5, source: 'workflow' }, base)).toBe(
      'https://iagora.test/publications/5',
    );
  });

  it("préfère l'adresse sur le réseau", () => {
    const permalink = 'https://www.facebook.com/123_456';
    expect(
      publicationPageUrl({ id_publications: -3, source: 'platform', permalink }, base),
    ).toBe(permalink);
  });

  it('refuse un post importé sans adresse : il n\'a aucune page', () => {
    expect(publicationPageUrl({ id_publications: -3, source: 'platform' }, base)).toBeNull();
    expect(
      publicationPageUrl({ id_publications: -3, source: 'platform', permalink: ' ' }, base),
    ).toBeNull();
  });
});
