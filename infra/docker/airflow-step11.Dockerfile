FROM apache/airflow:slim-2.10.5-python3.12

RUN pip install --no-cache-dir psycopg2-binary==2.9.10
