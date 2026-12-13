FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8000
# Hosts such as Hugging Face Spaces run the container as a non-root user,
# so the SQLite files live in /tmp (free hosts have no persistent disk anyway).
ENV TRIPS_DB=/tmp/trips.db CHECKPOINT_DB=/tmp/checkpoints.db
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
