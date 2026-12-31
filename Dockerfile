# Team Notes Service
#
#   docker build -t team-notes .
#   docker run -p 5000:5000 -v team-notes-data:/data team-notes
#
# Then the API is on http://localhost:5000 (start with GET /health).
#
# Template note: this file has not been build-tested on a machine
# with Docker installed; it follows the standard shape for a small
# Flask service and may need small adjustments (base image tag,
# port) for your environment. See README, "Running it with Docker".
FROM python:3.12-slim

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.py .

# The database lives on a volume so notes survive container
# restarts and rebuilds. Without the -v mount it still works,
# with an ephemeral database inside the container.
ENV NOTES_DB=/data/notes.db
RUN mkdir -p /data

EXPOSE 5000
CMD ["python", "run.py"]
