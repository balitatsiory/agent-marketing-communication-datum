import { TestBed } from '@angular/core/testing';

import { MeetingSpeakersApi, SpeakerDto } from '../../../core/api/meeting-speakers.api';
import { SpeakerDescription } from './speaker-description';

/** Ce que le test lit et appelle : les membres sont réservés au gabarit. */
interface Editeur {
  edit(): void;
  save(): Promise<void>;
  editing(): boolean;
  draft: { set(texte: string): void };
}

function personne(id: number, nom: string): SpeakerDto {
  return {
    id_meeting_speakers: id,
    code: `personne-${id}`,
    full_name: nom,
    honorific: null,
    description: null,
    organizations: [],
    roles: [],
    name_variants: [],
    is_name_partial: false,
    status_code: 'confirmed',
    status_label: 'Confirmé',
    photo_url: null,
    id_media_references: null,
    id_media: null,
    webinars: [],
  };
}

describe('SpeakerDescription', () => {
  const ada = personne(1, 'Ada Lovelace');
  const alan = personne(2, 'Alan Turing');
  let enregistrements: [number, string][];

  function creer() {
    enregistrements = [];
    TestBed.configureTestingModule({
      providers: [
        {
          provide: MeetingSpeakersApi,
          useValue: {
            setDescription: async (id: number, texte: string) => {
              enregistrements.push([id, texte]);
              return { ...personne(id, 'Enregistré'), description: texte };
            },
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(SpeakerDescription);
    fixture.componentRef.setInput('speaker', ada);
    fixture.componentRef.setInput('canEdit', true);
    fixture.detectChanges();
    return { fixture, editeur: fixture.componentInstance as unknown as Editeur };
  }

  it('enregistre le brouillon pour la personne dont la saisie a commencé', async () => {
    const { fixture, editeur } = creer();
    const recus: SpeakerDto[] = [];
    fixture.componentInstance.saved.subscribe((fiche) => recus.push(fiche));
    editeur.edit();
    editeur.draft.set('  Pionnière de l’informatique  ');

    await editeur.save();

    expect(enregistrements).toEqual([[1, 'Pionnière de l’informatique']]);
    expect(editeur.editing()).toBeFalse();
    expect(recus.length).toBe(1);
  });

  it('abandonne le brouillon quand une autre personne s’affiche', async () => {
    const { fixture, editeur } = creer();
    editeur.edit();
    editeur.draft.set('Texte destiné à Ada');

    fixture.componentRef.setInput('speaker', alan);
    fixture.detectChanges();
    await editeur.save();

    expect(editeur.editing()).toBeFalse();
    expect(enregistrements).toEqual([]);
  });
});
