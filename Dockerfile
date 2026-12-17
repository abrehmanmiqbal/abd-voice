FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=7860 \
    SEED_DEMO_PATIENTS=1 DAILY_TOKEN_BUDGET=150000 DAILY_STT_CLIPS=80 RATE_LIMIT_PER_MIN=40
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
RUN useradd -m -u 1000 appuser && chown -R appuser /srv
USER appuser
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT','7860'))"
# One worker on purpose: call sessions live in memory (see README, "Scaling").
# The demo patients are fictional. The database lives inside the container and is wiped on every restart.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1"]
