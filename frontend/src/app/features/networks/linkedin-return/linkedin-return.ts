import { Location } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { toApiError } from '../../../core/api/api-error';
import { LinkedinPagesDto, SocialAccountsApi } from '../../../core/api/social-accounts.api';
import { Topbar } from '../../../layout/topbar/topbar';
import { Icon } from '../../../shared/icon/icon';

/**
 * Retour de l'autorisation LinkedIn : choix des Pages à raccorder.
 *
 * Le code reçu ne sert qu'une fois ; il est retiré de l'adresse dès qu'il est lu.
 */
@Component({
  selector: 'app-linkedin-return',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Topbar, Icon],
  templateUrl: './linkedin-return.html',
  styleUrl: './linkedin-return.scss',
})
export class LinkedinReturn {
  private readonly api = inject(SocialAccountsApi);
  private readonly router = inject(Router);

  protected readonly autorisation = signal<LinkedinPagesDto | null>(null);
  protected readonly choix = signal<ReadonlySet<string>>(new Set());
  protected readonly chargement = signal(true);
  protected readonly enCours = signal(false);
  protected readonly erreur = signal<string | null>(null);

  protected readonly peutValider = computed(() => this.choix().size > 0 && !this.enCours());

  constructor() {
    const parametres = inject(ActivatedRoute).snapshot.queryParamMap;
    inject(Location).replaceState('/reseaux/retour-linkedin');
    void this.charger(
      parametres.get('code'),
      parametres.get('state'),
      parametres.get('error'),
      parametres.get('error_description'),
    );
  }

  private async charger(
    code: string | null,
    etat: string | null,
    refus: string | null,
    detail: string | null,
  ): Promise<void> {
    try {
      if (refus) {
        this.erreur.set(
          refus.startsWith('user_cancelled')
            ? "Vous avez annulé l'autorisation sur LinkedIn."
            : `LinkedIn a refusé l'autorisation : ${detail ?? refus}`,
        );
      } else if (!code || !etat) {
        this.erreur.set('Relancez la connexion depuis l\'écran des réseaux.');
      } else {
        const autorisation = await this.api.linkedinPages(code, etat);
        this.autorisation.set(autorisation);
        this.choix.set(new Set(autorisation.pages.map((p) => p.organization_id)));
      }
    } catch (err) {
      this.erreur.set(toApiError(err).message);
    } finally {
      this.chargement.set(false);
    }
  }

  protected basculer(numero: string): void {
    this.choix.update((actuel) => {
      const suivant = new Set(actuel);
      if (!suivant.delete(numero)) suivant.add(numero);
      return suivant;
    });
  }

  protected async raccorder(): Promise<void> {
    const autorisation = this.autorisation();
    if (!autorisation || !this.peutValider()) return;

    this.enCours.set(true);
    this.erreur.set(null);
    try {
      const comptes = await this.api.linkedinConnect(autorisation.ticket, [...this.choix()]);
      await this.router.navigate(
        comptes.length === 1 ? ['/reseaux', comptes[0].id_social_accounts] : ['/reseaux'],
      );
    } catch (err) {
      this.erreur.set(toApiError(err).message);
      this.enCours.set(false);
    }
  }
}
