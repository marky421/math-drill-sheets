# Flatten removed files and upgraded packages so older layers do not add weight.
FROM python:3.15-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS rootfs

WORKDIR /app

RUN apt-get update \
    && apt-get -y upgrade --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && (python -m pip uninstall -y pip || true) \
    && rm -rf /usr/local/lib/python3.13/site-packages/pip \
              /usr/local/lib/python3.13/site-packages/pip-* \
              /usr/local/lib/python3.13/site-packages/setuptools \
              /usr/local/lib/python3.13/site-packages/setuptools-* \
              /usr/local/lib/python3.13/site-packages/wheel \
              /usr/local/lib/python3.13/site-packages/wheel-* \
              /usr/local/bin/pip* \
              /usr/local/lib/python3.13/ensurepip/_bundled \
    && mkdir /data \
    && chown 10001:10001 /data

COPY app.py /app/app.py
COPY static /app/static

FROM scratch
COPY --from=rootfs / /

ENV PATH=/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MDS_DB=/data/sheets.db PORT=8000
WORKDIR /app

LABEL org.opencontainers.image.source="https://github.com/marky421/math-drill-sheets" \
      org.opencontainers.image.title="Math Drill Sheets" \
      org.opencontainers.image.description="Printable addition and subtraction worksheets with saved answer keys" \
      org.opencontainers.image.url="https://github.com/marky421/math-drill-sheets"

USER 10001:10001
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["python","-c","import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health', timeout=3)"]
CMD ["python","app.py"]
