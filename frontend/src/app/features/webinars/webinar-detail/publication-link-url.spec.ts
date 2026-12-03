import { publicationLinkTarget } from './publication-link-url';

describe('publicationLinkTarget', () => {
  it('désigne une publication du cycle par son identifiant, parue ou non', () => {
    expect(publicationLinkTarget({ id_publications: 5, source: 'cycle' })).toEqual({
      id_publications: 5,
    });
  });

  it("désigne un post importé par son adresse sur le réseau", () => {
    const permalink = 'https://www.facebook.com/123_456';
    expect(
      publicationLinkTarget({ id_publications: -3, source: 'platform', permalink }),
    ).toEqual({ url: permalink });
  });

  it("refuse un post importé sans adresse : il n'a aucune page", () => {
    expect(publicationLinkTarget({ id_publications: -3, source: 'platform' })).toBeNull();
    expect(
      publicationLinkTarget({ id_publications: -3, source: 'platform', permalink: ' ' }),
    ).toBeNull();
  });
});
