# LiteLLM proxy image. PIN to a known-good version: PyPI/images 1.82.7 and 1.82.8
# were compromised with credential-stealing malware — never use those.
ARG LITELLM_VERSION=main-stable
FROM ghcr.io/berriai/litellm:${LITELLM_VERSION}

COPY config.yaml /app/config.yaml

EXPOSE 4000
CMD ["--config", "/app/config.yaml", "--port", "4000"]
