# Image de l'API IAGORA.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Les dépendances d'abord : cette couche est réutilisée tant que
# requirements.txt ne change pas.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Dossiers que l'application écrit : les médias en stockage local, les
# courriels en simulation.
#
# Ils sont créés ICI, dans l'image, et pas laissés au démon Docker : un volume
# monté sur un chemin absent de l'image est créé par le démon avec root pour
# propriétaire, et l'utilisateur « iagora » ci-dessous ne pourrait rien y
# écrire — le premier dépôt de média échouerait en « Permission denied ».
# Créés avant le chown, ces dossiers existent dans l'image, et le volume
# reprend leur propriétaire au premier montage.
RUN mkdir -p /app/var/medias /app/var/courriels

# L'application ne tourne pas en root.
RUN useradd --create-home --uid 1000 iagora && chown -R iagora:iagora /app
USER iagora

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
