FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MDS_DB=/data/sheets.db PORT=8000
WORKDIR /app
COPY app.py /app/app.py
COPY static /app/static
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8000
CMD ["python", "app.py"]
