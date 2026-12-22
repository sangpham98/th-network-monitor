FROM python:3.12-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends iputils-ping libcap2-bin tzdata \
    && (setcap -r /usr/bin/ping || test -z "$(getcap /usr/bin/ping)") \
    && rm -rf /var/lib/apt/lists/* && install -d -o 10001 -g 10001 /data
COPY requirements.txt .
RUN --mount=type=secret,id=ca,target=/run/secrets/ca if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi && pip install --no-cache-dir -r requirements.txt && pip check
COPY --chown=10001:10001 . .
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8080"]
