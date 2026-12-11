# syntax=docker/dockerfile:1
ARG SPARK_IMAGE=stokora-spark:rd2-sec01-d2
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS build
ADD --checksum=sha256:dbd0a9fe315eab527fe1bca014421bb03e046dc4e8b007e45ed067565f1a3c8e https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt /tmp/airflow-constraints.txt
RUN python -m venv /opt/airflow-runtime \
    && /opt/airflow-runtime/bin/pip install --no-cache-dir --constraint /tmp/airflow-constraints.txt 'apache-airflow[postgres]==3.4.1' \
    && /opt/airflow-runtime/bin/pip check

# Check the local Spark image identity before use, then scan every resulting image.
FROM ${SPARK_IMAGE}
COPY --from=build /opt/airflow-runtime /opt/airflow-runtime
ENTRYPOINT ["/opt/airflow-runtime/bin/airflow"]
