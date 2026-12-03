/** Vocabulaire d'affichage du cycle de vie des publications (lot P2). */

import { CycleAction } from '../api/publications-cycle.api';

/** Classe de pastille d'un statut de publication ou de compte visé. */
export function cycleStatusClass(code: string): string {
  switch (code) {
    case 'published':
      return 'status status-published';
    case 'scheduled':
    case 'approved':
    case 'publishing':
      return 'status status-scheduled';
    case 'pending_review':
    case 'awaiting_scheduling':
      return 'status status-review';
    case 'failed':
    case 'rejected':
    case 'partially_published':
    case 'removed':
      return 'status status-failed';
    default:
      // brouillon, à corriger, annulée
      return 'status status-draft';
  }
}

/** Libellé court d'un geste proposé par le serveur. */
export const CYCLE_ACTION_LABELS: Readonly<Record<CycleAction, string>> = {
  comment: 'Commenter',
  edit: 'Modifier',
  submit: 'Envoyer à la validation',
  edit_targets: 'Modifier les légendes',
  request_changes: 'Demander une correction',
  approve: 'Approuver',
  reject: 'Refuser',
  schedule: 'Programmer',
  reschedule: 'Reprogrammer',
  retry: 'Relancer',
  cancel: 'Annuler',
};

/** Décalage d'Antananarivo par rapport à GMT, en heures. */
const LOCAL_UTC_OFFSET = 3;

/** Date et heure d'Antananarivo, lisibles. */
export function formatCycleDateTime(iso: string | null): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('fr-FR', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'Indian/Antananarivo',
  });
}

/** Valeur d'un champ `datetime-local` (heure d'Antananarivo) pour un instant UTC. */
export function toLocalInput(iso: string | null): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Date(date.getTime() + LOCAL_UTC_OFFSET * 3_600_000).toISOString().slice(0, 16);
}

/** Instant UTC (ISO) d'une valeur `datetime-local` saisie à l'heure d'Antananarivo. */
export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const [datePart, timePart] = value.split('T');
  const [year, month, day] = datePart.split('-').map(Number);
  const [hour, minute] = (timePart ?? '00:00').split(':').map(Number);
  if ([year, month, day, hour, minute].some(Number.isNaN)) return null;
  return new Date(Date.UTC(year, month - 1, day, hour - LOCAL_UTC_OFFSET, minute)).toISOString();
}
