FROM python:3.13-slim-trixie
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
RUN pip install --no-cache-dir uv==0.11.32
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
RUN uv sync --frozen --no-dev --no-editable \
    && useradd --uid 1000 --create-home mmm && install -d -o mmm -g mmm /datos
USER mmm
WORKDIR /datos
CMD ["sh", "-c", "exec mmm serve --domain \"$DOMINIO\" --host 0.0.0.0"]
