FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --uid 10001 shop && mkdir -p /app/media /app/staticfiles && chown shop:shop /app/media /app/staticfiles
COPY --chown=shop:shop . .
USER shop
CMD ["sh", "infra/start.sh"]
