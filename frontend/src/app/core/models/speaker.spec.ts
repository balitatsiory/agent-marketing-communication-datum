import { SpeakerCardDto } from '../api/meeting-speakers.api';
import { matchesSpeaker, speakerInitials, speakerName, speakerSubtitle } from './speaker';

const speaker: SpeakerCardDto = {
  id_meeting_speakers: 1,
  full_name: 'Valérie Hayotte',
  honorific: null,
  organizations: ['Oracle University'],
  roles: ['Directrice', 'Director'],
  status_code: 'confirmed',
  status_label: 'Confirmé',
  photo_url: null,
};

describe('affichage d’un intervenant', () => {
  it('place la civilité devant le nom quand elle existe', () => {
    expect(speakerName(speaker)).toBe('Valérie Hayotte');
    expect(speakerName({ ...speaker, honorific: 'Dr' })).toBe('Dr Valérie Hayotte');
  });

  it('garde une seule fonction, puis les organisations', () => {
    expect(speakerSubtitle(speaker)).toBe('Directrice · Oracle University');
    expect(speakerSubtitle({ ...speaker, roles: [], organizations: [] })).toBe('');
  });

  it('tire les initiales des premier et dernier mots', () => {
    expect(speakerInitials('Jean-Luc Valente')).toBe('JV');
    expect(speakerInitials('TAPAMO')).toBe('T');
  });

  it('cherche sans tenir compte des accents ni des majuscules', () => {
    expect(matchesSpeaker(speaker, 'valerie')).toBe(true);
    expect(matchesSpeaker(speaker, 'oracle')).toBe(true);
    expect(matchesSpeaker(speaker, '  ')).toBe(true);
    expect(matchesSpeaker(speaker, 'miranda')).toBe(false);
  });

  it('cherche aussi dans la description', () => {
    const described = { ...speaker, description: 'Spécialiste des bases de données' };
    expect(matchesSpeaker(described, 'specialiste')).toBe(true);
    expect(matchesSpeaker({ ...speaker, description: null }, 'specialiste')).toBe(false);
  });
});
