# The same PostgreSQL image as before, plus the pgvector extension. Keeping the base
# means the existing data volume opens with the same server and collation libraries.
FROM postgres:18.7
RUN apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-18-pgvector=1.0.0*" \
    && rm -rf /var/lib/apt/lists/*
