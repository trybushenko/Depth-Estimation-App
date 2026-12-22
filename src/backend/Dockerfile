FROM python:3.12.13-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 DOWNLOAD_WEIGHTS=1
COPY src/backend/requirements*.txt ./
RUN pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.10.0+cpu torchvision==0.25.0+cpu \
    && pip install --no-cache-dir -r requirements-cpu.txt \
    && groupadd --gid 10001 depth \
    && useradd --uid 10001 --gid depth --create-home --shell /usr/sbin/nologin depth \
    && mkdir -p tmp/model-weights && chown depth:depth tmp/model-weights
COPY src/backend /app/src/backend
COPY src/depth_estimation /app/src/depth_estimation
COPY entrypoint.sh ./
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["sh", "/app/entrypoint.sh"]
