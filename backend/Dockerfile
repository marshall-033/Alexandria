FROM python:3.12-slim

WORKDIR /app

# Docker CLI + compose plugin для самообновления: берём из официального образа,
# а не качаем tgz с download.docker.com (на NAS загрузка регулярно обрывается).
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc fonts-dejavu-core git ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY deploy-client-self-update.sh /usr/local/bin/proworks-self-update
RUN chmod +x /usr/local/bin/proworks-self-update

RUN mkdir -p /uploads/documents /uploads/photos

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
