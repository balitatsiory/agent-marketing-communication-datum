# Image du frontend IAGORA : construction Angular, puis service par nginx.
#
# Deux étapes. La première a besoin de Node et des 300 Mo de node_modules, la
# seconde ne garde que les fichiers compilés derrière nginx : l'image finale
# pèse une trentaine de mégaoctets et ne contient aucun outil de construction.

# ---------------------------------------------------------------------------
# 1. Construction
# ---------------------------------------------------------------------------
FROM node:22-alpine AS construction

WORKDIR /app

# Les dépendances d'abord : cette couche est réutilisée tant que
# package-lock.json ne change pas, et c'est la plus longue.
#
# « npm ci » et non « npm install » : il installe exactement les versions du
# verrou et échoue si package.json et package-lock.json divergent. Une
# construction de production ne choisit pas de versions.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# La configuration « production » est celle par défaut (angular.json) : elle
# remplace environment.ts par environment.production.ts, où apiBaseUrl vaut
# « /api/v1 » — même origine, relayée par le nginx ci-dessous.
#
# Le résultat est rassemblé sous /sortie plutôt que recopié depuis son chemin
# exact. Le constructeur @angular/build:application écrit dans
# dist/<nom-du-projet>/browser : ce chemin dépend du nom déclaré dans
# angular.json, et « browser » est la part destinée au navigateur. Écrit en
# dur, il casserait silencieusement au premier renommage du projet, et l'image
# se construirait avec un dossier vide. Le « test » final refuse ce cas.
RUN npm run build \
    && mkdir -p /sortie \
    && cp -r dist/*/browser/. /sortie/ \
    && test -f /sortie/index.html

# ---------------------------------------------------------------------------
# 2. Service
# ---------------------------------------------------------------------------
FROM nginx:1.27-alpine

COPY nginx/default.conf /etc/nginx/conf.d/default.conf

COPY --from=construction /sortie /usr/share/nginx/html

# Dossier de lecture des médias quand STORAGE_BACKEND vaut « local » : le
# volume partagé avec l'API s'y monte en lecture seule. Créé ici pour que
# nginx démarre même sans volume monté (il répondra 404, pas 500).
RUN mkdir -p /srv/medias

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget --quiet --spider --tries=1 http://127.0.0.1/index.html || exit 1
