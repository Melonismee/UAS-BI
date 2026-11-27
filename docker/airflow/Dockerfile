FROM apache/airflow:3.4.0-python3.12@sha256:818f94affc5bd7ce0be0cc04f2ace09aa8382e65190a73a08881229ff32700cb
COPY --chown=airflow:root requirements.txt /opt/airflow/nhg-requirements.txt
# Isolate pipeline packages from Airflow and its provider constraints.
RUN python -m venv /opt/airflow/nhg-venv \
    && /opt/airflow/nhg-venv/bin/pip install --no-cache-dir -r /opt/airflow/nhg-requirements.txt
COPY --chown=airflow:root src /app/src
COPY --chown=airflow:root sql /app/sql
COPY --chown=airflow:root dags /opt/airflow/dags
<<<<<<< HEAD
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
USER airflow
=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
