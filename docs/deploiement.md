# Mettre IAGORA en ligne (VPS OVH, Ubuntu 24)

Pile : PostgreSQL, l'API, le site et Caddy (HTTPS automatique), par Docker Compose
(`deploy/docker-compose.yml`). La base du serveur est une **copie** de celle de votre poste (D49).

**Le dépôt est public.** Les secrets ne vont que dans `deploy/.env`, sur le serveur. La copie de la
base contient des données de personnes : ne jamais la mettre dans git, la supprimer après usage.

Dans la suite, `NOM` est le nom du serveur donné par OVH (`vps-xxxxxxxx.vps.ovh.net`, dans le
courriel de livraison). Les blocs `powershell` se lancent sur votre poste, les blocs `bash` sur le
serveur.

## 1. Se connecter et protéger le serveur

```powershell
ssh ubuntu@NOM
```

L'utilisateur est celui indiqué par OVH (en général `ubuntu`). Changez le mot de passe reçu, puis :

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y docker.io docker-compose-v2 git ufw
sudo usermod -aG docker "$USER"
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
exit
```

Reconnectez-vous (pour que le groupe `docker` soit pris en compte).

## 2. Récupérer le projet

```bash
git clone https://github.com/balitatsiory/agent-marketing-communication-datum.git iagora
cd iagora/deploy
cp .env.example .env
chmod 600 .env
nano .env
```

Remplissez `.env`. Les valeurs aléatoires se fabriquent avec `openssl rand -hex 48`.
**`TOKEN_ENCRYPTION_KEY`, `META_APP_ID`, `META_APP_SECRET` et les `R2_*` sont les mêmes que dans
`backend/.env` de votre poste** : copiez-les à la main, sans les envoyer par messagerie.

## 3. Copier la base de votre poste

Sur votre poste, base à jour (`alembic upgrade head`) :

```powershell
docker exec iagora-db pg_dump -U iagora -Fc -f /tmp/iagora.dump iagora
```

```powershell
docker cp iagora-db:/tmp/iagora.dump $HOME\iagora.dump
```

```powershell
scp $HOME\iagora.dump ubuntu@NOM:iagora.dump
```

```powershell
Remove-Item $HOME\iagora.dump; docker exec iagora-db rm /tmp/iagora.dump
```

Sur le serveur, dans `iagora/deploy` :

```bash
./restaurer.sh ~/iagora.dump
docker compose up -d --build --wait api
rm ~/iagora.dump
```

La sauvegarde est d'abord chargée à côté : si elle est abîmée, la base en place reste intacte.
La première construction prend quelques minutes. **Le site n'est pas encore ouvert**, et c'est
voulu : on ne démarre ici que l'API, sans adresse publique.

## 4. Fermer les comptes d'essai, créer votre compte, ouvrir le site

Les comptes de la base copiée ont des mots de passe publics : **cette étape n'est pas facultative.**

```bash
docker compose exec api python -m app.outils.preparer_serveur
```

La commande demande votre adresse, votre nom et un mot de passe (12 caractères au moins), puis
ferme tous les comptes `example.com`.

Seulement quand elle répond « Administrateur créé », ouvrez le site :

```bash
docker compose up -d --build
```

Si elle échoue, corrigez et relancez-la ; ne démarrez pas le site avant.

## 5. Vérifier

Ouvrez `https://NOM` : la page de connexion s'affiche avec un cadenas. `https://NOM/health` répond
`"status": "ok"`. En cas de souci :

```bash
docker compose ps
docker compose logs api --tail 50
docker compose logs web --tail 50
```

## 6. Donner le webhook à Meta

Dans le [tableau de bord de l'application Meta](https://developers.facebook.com/apps/), webhooks de
Messenger puis d'Instagram :

| Champ | Valeur |
|---|---|
| Adresse de rappel (*Callback URL*) | `https://NOM/api/v1/webhooks/meta` |
| Jeton de vérification (*Verify Token*) | la valeur de `META_WEBHOOK_VERIFY_TOKEN` |
| Champs à cocher (Page) | `messages`, `messaging_postbacks`, `message_echoes`, `feed`, `mention` |
| Champs à cocher (Instagram) | `messages`, `comments`, `mentions` |

Le jeton enregistré dans « Comptes sociaux » doit garder ses droits actuels et porter en plus :

| Pour | Droits à ajouter |
|---|---|
| Messages privés | `pages_messaging`, `pages_manage_metadata`, `instagram_manage_messages` |
| Commentaires et mentions | `pages_read_user_content`, `pages_manage_engagement`, `instagram_manage_comments` |

Puis abonnez la Page ; si Meta refuse, la commande écrit pourquoi.

```bash
docker compose exec api python -m app.outils.abonner_page_meta --abonner
```

Sur Instagram : *Messages et réponses aux stories > Contrôles des messages > Outils connectés >
Autoriser l'accès aux messages*.

**Essai :** depuis un compte ayant un rôle sur l'application (administrateur ou testeur), envoyez
un message privé à la Page, puis :

```bash
docker compose exec db psql -U iagora -d iagora -c "select object_type, count(*), max(received_at) from webhook_events group by 1"
```

Sans revue de l'application par Meta, seuls les messages de ces comptes arrivent. Après une heure
d'échecs, Meta désabonne la Page : relancez alors la commande d'abonnement.

Enfin, dans l'écran « Droits », donnez « Lire la messagerie » et « Répondre aux messages » aux
personnes concernées. **Sur le serveur, les réponses partent réellement vers Meta** : pour les
enregistrer sans les envoyer, ajoutez `MESSAGING_SIMULATION=true` dans `deploy/.env`, puis
`docker compose up -d`. L'adresse du webhook, son jeton et les champs à cocher s'affichent aussi
dans l'écran « Messages unifiés », onglet « Statistiques & Analyse ».
## 7. Sauvegardes et mises à jour

Sauvegarde chaque nuit (14 jours gardés) :

```bash
(crontab -l 2>/dev/null; echo "0 2 * * * $HOME/iagora/deploy/sauvegarder.sh >> $HOME/sauvegardes.log 2>&1") | crontab -
```

Copiez de temps en temps un fichier de `~/sauvegardes` hors du serveur. Mettre à jour :

```bash
cd ~/iagora && git pull && cd deploy && docker compose up -d --build
```

Les migrations de la base s'appliquent au démarrage de l'API.

## 8. Avant d'activer les envois sur le serveur

Au départ, rien ne part tout seul et les courriels sont simulés. Deux serveurs sur les mêmes
données enverraient deux fois : **avant d'activer un automatisme dans `deploy/.env`, coupez-le sur
votre poste** (`PUBLICATION_SENDING_ENABLED`, `NEWSLETTER_AUTOMATIC_SENDING`,
`SOCIAL_COLLECTION_ENABLED`), puis `docker compose up -d`.

Le poste et le serveur partagent le même espace de fichiers R2 : supprimer définitivement un média
sur l'un le retire aussi à l'autre. Prévoir un espace séparé pour le serveur.
