FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
RUN useradd --create-home --uid 10001 kavach && mkdir -p /data && chown kavach:kavach /data
COPY --chown=kavach:kavach backend /app/backend
COPY --chown=kavach:kavach frontend /app/frontend
COPY --chown=kavach:kavach kavach_simulation.py /app/kavach_simulation.py
USER kavach
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import os,urllib.request,urllib.parse; h=urllib.parse.urlsplit(os.environ.get('PUBLIC_ORIGIN','http://127.0.0.1:8000')).netloc; urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/health',headers={'Host':h}),timeout=3)" || exit 1
CMD ["uvicorn","backend.app:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
