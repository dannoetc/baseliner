FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/control-plane/src

WORKDIR /app/control-plane

ARG KUBECTL_VERSION=v1.34.3

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash ca-certificates curl \
    && curl -fsSL -o /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
    && chmod +x /usr/local/bin/kubectl \
    && rm -rf /var/lib/apt/lists/*

COPY control-plane/ /app/control-plane/

RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt \
    && pip install -e . \
    && groupadd --system --gid 10001 baseliner \
    && useradd --system --uid 10001 --gid baseliner --create-home baseliner \
    && chown -R baseliner:baseliner /app/control-plane

EXPOSE 8100

USER 10001:10001

CMD ["uvicorn", "baseliner_control_plane.main:app", "--host", "0.0.0.0", "--port", "8100"]
