# Operator supplies a vetted, already-loaded immutable Docker Hub python base
# reference with @sha256 digest. No network package setup or local COPY.
ARG PYTHON_BASE
FROM ${PYTHON_BASE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /tmp
USER 65534:65534
ENTRYPOINT ["/usr/local/bin/python", "-I", "-B", "-u", "-"]
