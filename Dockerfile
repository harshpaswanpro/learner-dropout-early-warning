FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY config.yml ./
COPY data ./data
RUN useradd --create-home app && chown -R app /app
USER app
CMD ["dropwatch", "run"]
