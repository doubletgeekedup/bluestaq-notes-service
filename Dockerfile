# Team Notes Service
#
#   docker build -t team-notes .
#   docker run -p 5000:5000 -v team-notes-data:/data team-notes
#
# Then the API is on http://localhost:5000 (start with GET /health).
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
