# Custom MLflow image with PostgreSQL and AWS S3 dependencies
FROM ghcr.io/mlflow/mlflow:v3.18.0@sha256:257204c77980b0f3450a26eb6089e487603fcdd4509529eadaf88f90669f5c13

# Install PostgreSQL driver (psycopg2-binary) and AWS SDK (boto3)
# These are required for:
# - PostgreSQL as backend store (RDS)
# - S3 as artifact store
RUN pip install --no-cache-dir psycopg2-binary==2.9.9 boto3==1.34.0

# Verify installation
RUN python -c "import psycopg2; import boto3; print('psycopg2 and boto3 installed successfully')"

# INF-26: run as a non-root user with a healthcheck. The upstream image
# ships no fixed user, so create one and own the artifact directory.
RUN groupadd --gid 1000 mlflowgroup && \
    useradd --uid 1000 --gid mlflowgroup --create-home --shell /bin/bash mlflow && \
    mkdir -p /mlflow/artifacts && chown -R mlflow:mlflowgroup /mlflow

USER mlflow

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/health', timeout=3)" || exit 1
