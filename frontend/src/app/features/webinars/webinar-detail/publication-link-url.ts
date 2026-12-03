import { PublicationOrigin, publicationLink } from '../../../core/models/publication';

/**
 * Adresse à enregistrer pour lier une publication de la liste à un webinaire.
 *
 * L'adresse sur le réseau quand elle existe ; sinon la fiche IAGORA, qui n'est pas la même
 * pour l'ancien circuit et pour le nouveau cycle. `null` : un post importé sans adresse n'a
 * aucune page à montrer, il ne se lie pas.
 */
export function publicationPageUrl(
  publication: {
    readonly id_publications: number;
    readonly source?: PublicationOrigin;
    readonly permalink?: string | null;
  },
  baseUri: string,
): string | null {
  const permalink = publication.permalink?.trim();
  if (permalink && /^https?:\/\//i.test(permalink)) return permalink;
  if (publication.source === 'platform') return null;
  const path = publicationLink({
    id: publication.id_publications,
    source: publication.source,
  }).join('/');
  return new URL(path, baseUri).href;
}
