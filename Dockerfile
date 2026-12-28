FROM python:3.12-slim AS builder
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim AS runtime
RUN useradd --create-home --shell /bin/bash connector
WORKDIR /app
COPY --from=builder /install /usr/local
USER connector

ENTRYPOINT ["wkconnect"]
CMD ["--help"]
