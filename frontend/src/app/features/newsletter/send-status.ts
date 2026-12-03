/** Couleur d'un état d'envoi, la même dans la Boîte d'envois et sur la fiche d'un webinaire. */
export function sendStatusClass(code: string): string {
  switch (code) {
    case 'sent':
      return 'status-published';
    case 'scheduled':
      return 'status-scheduled';
    case 'in_progress':
      return 'status-review';
    case 'failed':
    case 'partial':
      return 'status-failed';
    default:
      return 'status-draft';
  }
}
