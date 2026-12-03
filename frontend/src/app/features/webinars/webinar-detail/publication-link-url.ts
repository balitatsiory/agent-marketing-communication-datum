import { PublicationOrigin } from '../../../core/models/publication';

/** Ce qu'on lie à un webinaire : la publication IAGORA elle-même, ou l'adresse d'un post. */
export type PublicationLinkTarget =
  | { readonly id_publications: number }
  | { readonly url: string };

/**
 * La cible à enregistrer pour une publication de la liste.
 *
 * Une publication IAGORA se désigne par son identifiant. Un post importé d'un réseau par son
 * adresse ; `null` s'il n'en a pas : il n'a aucune page à montrer, il ne se lie pas.
 */
export function publicationLinkTarget(publication: {
  readonly id_publications: number;
  readonly source?: PublicationOrigin;
  readonly permalink?: string | null;
}): PublicationLinkTarget | null {
  if (publication.source !== 'platform') {
    return { id_publications: publication.id_publications };
  }
  const permalink = publication.permalink?.trim();
  return permalink && /^https?:\/\//i.test(permalink) ? { url: permalink } : null;
}
