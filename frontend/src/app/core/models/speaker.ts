import { SpeakerCardDto } from '../api/meeting-speakers.api';

/** « Pr Serge Miranda », ou le nom seul sans civilité. */
export function speakerName(speaker: SpeakerCardDto): string {
  return speaker.honorific ? `${speaker.honorific} ${speaker.full_name}` : speaker.full_name;
}

/**
 * Première fonction citée, puis les organisations.
 *
 * Le relevé garde souvent la même fonction en français et en anglais : une
 * seule suffit à l'affichage.
 */
export function speakerSubtitle(speaker: SpeakerCardDto): string {
  return [speaker.roles[0], speaker.organizations.join(', ')].filter(Boolean).join(' · ');
}

/** « SM » pour Serge Miranda, « T » pour un nom d'un seul mot. */
export function speakerInitials(fullName: string): string {
  const words = fullName.split(/[\s-]+/).filter(Boolean);
  const first = words[0]?.[0] ?? '';
  const last = words.length > 1 ? (words[words.length - 1][0] ?? '') : '';
  return (first + last).toUpperCase();
}

/** Sans accents ni majuscules : « valerie » trouve « Valérie ». */
function fold(text: string): string {
  return text.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
}

/**
 * Vrai quand le terme figure dans le nom, une fonction, une organisation ou la
 * description, quand la fiche la porte.
 */
export function matchesSpeaker(
  speaker: SpeakerCardDto & { readonly description?: string | null },
  term: string,
): boolean {
  const wanted = fold(term.trim());
  if (!wanted) return true;
  const searched = [
    speakerName(speaker),
    ...speaker.roles,
    ...speaker.organizations,
    speaker.description ?? '',
  ];
  return searched.some((text) => fold(text).includes(wanted));
}
