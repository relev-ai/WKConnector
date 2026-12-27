# syntax=docker/dockerfile:1

FROM python:3.12-slim AS builder
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /usr/sbin/nologin connector
COPY --from=builder /install /usr/local
USER connector
ENTRYPOINT ["wkconnect"]
CMD ["--help"]
