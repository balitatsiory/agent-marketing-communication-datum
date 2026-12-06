import { MessageChannel, MessagePlatform } from '../../core/api/messages.api';

export const CHANNEL_LABELS: Readonly<Record<MessageChannel, string>> = {
  dm: 'Message privé',
  comment: 'Commentaire',
  mention: 'Mention',
};

export const CHANNEL_SHORT: Readonly<Record<MessageChannel, string>> = {
  dm: 'DM',
  comment: 'Commentaire',
  mention: 'Mention',
};

export const PLATFORM_LABELS: Readonly<Record<MessagePlatform, string>> = {
  facebook: 'Facebook',
  instagram: 'Instagram',
};

/** D'où vient la conversation, et ce que Meta autorise pour y répondre. */
export const ORIGIN_LABELS: Readonly<Record<MessageChannel, string>> = {
  dm: 'Message privé — fenêtre de 24 h',
  comment: 'Commentaire public — sans fenêtre',
  mention: 'Mention — sans fenêtre',
};

export const ATTACHMENT_LABELS: Readonly<Record<string, string>> = {
  image: 'Image',
  video: 'Vidéo',
  audio: 'Message vocal',
  file: 'Fichier',
};

const MINUTE = 60_000;
const HEURE = 60 * MINUTE;
export const FENETRE_MS = 24 * HEURE;
const ALERTE_MS = 4 * HEURE;

export interface WindowInfo {
  readonly state: 'active' | 'warning' | 'expired';
  readonly label: string;
  /** « 05h 12m 03s » */
  readonly formatted: string;
  /** « 05h 12m » */
  readonly short: string;
  readonly percent: number;
}

const deux = (n: number): string => String(n).padStart(2, '0');

/** La fenêtre de 24 h d'un message privé, ou `null` : le canal n'en a pas. */
export function windowInfo(expires: string | null, now: number): WindowInfo | null {
  if (!expires) return null;
  const reste = new Date(expires).getTime() - now;
  if (reste <= 0) {
    return {
      state: 'expired',
      label: 'Fenêtre expirée',
      formatted: '00h 00m 00s',
      short: 'Expirée',
      percent: 0,
    };
  }
  const secondes = Math.floor(reste / 1000);
  const h = Math.floor(secondes / 3600);
  const m = Math.floor((secondes % 3600) / 60);
  const s = secondes % 60;
  return {
    state: reste < ALERTE_MS ? 'warning' : 'active',
    label: reste < ALERTE_MS ? 'Alerte < 4 h' : 'Fenêtre active',
    formatted: `${deux(h)}h ${deux(m)}m ${deux(s)}s`,
    short: `${deux(h)}h ${deux(m)}m`,
    percent: Math.min(100, Math.max(2, (reste / FENETRE_MS) * 100)),
  };
}

export function initialsOf(name: string | null): string {
  const mots = (name ?? '?').split(/\s+/).filter(Boolean);
  return (
    mots
      .slice(0, 2)
      .map((mot) => mot.charAt(0).toUpperCase())
      .join('') || '?'
  );
}

/** Une teinte stable par conversation, pour reconnaître un avatar d'un coup d'œil. */
export function toneOf(id: number): number {
  return id % 6;
}

/** « Actualisé il y a 12 s » */
export function elapsedLabel(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  if (total < 5) return "Actualisé à l'instant";
  if (total < 60) return `Actualisé il y a ${total} s`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `Actualisé il y a ${minutes} min ${deux(total % 60)} s`;
  return `Actualisé il y a ${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
