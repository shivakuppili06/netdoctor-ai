FROM python:3.12-slim AS node
RUN apt-get update && apt-get install -y --no-install-recommends stress-ng iproute2 iputils-ping && rm -rf /var/lib/apt/lists/*
RUN mkdir /key && chown 1000:1000 /key
COPY lab/node.py /node.py
CMD ["python", "-u", "/node.py"]

FROM python:3.12-slim AS monitor
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 ANONYMIZED_TELEMETRY=False
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV MINILM_CACHE=/opt/minilm
RUN python -c "from pathlib import Path; from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2; e=ONNXMiniLM_L6_V2(['CPUExecutionProvider']); e.DOWNLOAD_PATH=Path('/opt/minilm'); assert len(e(['latency'])[0])==384"
RUN useradd -u 1000 --create-home monitor && mkdir -p /data/history /data/key && chown -R monitor /data
COPY app.py .
COPY .streamlit/config.toml .streamlit/
COPY netdoctor/ netdoctor/
COPY tests/ tests/
USER monitor
ENV PYTEST_ADDOPTS="-o cache_dir=/tmp/pytest-cache"
CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0"]
