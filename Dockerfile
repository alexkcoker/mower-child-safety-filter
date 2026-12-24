# Simulation only. Build:  docker build -t mowersafe .
# Run the demo:            docker run --rm -v "$PWD/demo_output:/app/demo_output" mowersafe demo
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    MPLCONFIGDIR=/tmp/mpl
WORKDIR /app
COPY requirements.lock .
RUN pip install --require-hashes -r requirements.lock
COPY . .
RUN pip install --no-deps -e .
ENTRYPOINT ["mowersafe"]
CMD ["demo"]
