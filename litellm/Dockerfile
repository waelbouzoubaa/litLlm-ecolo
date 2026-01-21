FROM ghcr.io/berriai/litellm:main-stable

# Dépendances: EcoLogits + driver Postgres
RUN pip install --no-cache-dir "ecologits[litellm]" psycopg2-binary

WORKDIR /app

# Copie des fichiers de configuration et scripts
COPY config.yaml /app/config.yaml
COPY custom_logger.py /app/custom_logger.py
COPY ecologits_middleware.py /app/ecologits_middleware.py
COPY dashboard_api.py /app/dashboard_api.py
COPY entrypoint.py /app/entrypoint.py

# Variables d'environnement par défaut
ENV LITELLM_CONFIG_PATH=/app/config.yaml
ENV LITELLM_HOST=0.0.0.0
ENV LITELLM_PORT=4000
ENV DETAILED_DEBUG=true

# Expose le port
EXPOSE 4000

# Utiliser notre entrypoint custom au lieu de la commande litellm
ENTRYPOINT ["python", "/app/entrypoint.py"]
