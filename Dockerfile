FROM nvidia/cuda:12.2.2-cudnn8-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 python3.11-venv python3.11-dev python3-pip \
    ffmpeg libsndfile1 gcc \
    && rm -rf /var/lib/apt/lists/*

RUN python3.11 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY requirements-server.txt .
RUN pip install --upgrade pip && pip install -r requirements-server.txt

COPY data/quran.json data/quran.json
COPY data/word_timings.json data/word_timings.json
COPY models/quran-ft-v3/ models/quran-ft-v3/
COPY models/silero_vad.onnx models/silero_vad.onnx
COPY src/ src/

ENV PYTHONPATH=/app/src \
    CT2_USE_CUDA=1 \
    ASR_DEVICE=cuda \
    ASR_MODEL=quran-ft-v3
EXPOSE 8000

CMD ["uvicorn", "src.server:app", "--host", "0.0.0.0", "--port", "8000"]
