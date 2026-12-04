FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY jarvis ./jarvis
COPY apps ./apps
RUN useradd -m jarvis && chown -R jarvis /app
USER jarvis
EXPOSE 8000
CMD ["uvicorn","jarvis.api.app:app_factory","--factory","--host","0.0.0.0","--port","8000"]
