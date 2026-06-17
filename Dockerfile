FROM python:3.12-slim

# System dependencies:
#   ffmpeg  -> stages 7-9 (loudnorm, lut3d, sidechaincompress, amix) + ffprobe
#   libGL / libglib -> required by opencv-python and mediapipe at runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first for better layer caching
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the project and install it (provides the `reelforge` console script)
COPY . .
RUN pip install --no-cache-dir .

# Default: run the pipeline. Mount your input.mp4, samples/, assets/, and a .env
# (with API keys) into /app at runtime. Extra CLI flags are appended as args.
ENTRYPOINT ["python", "-m", "reelforge"]
CMD ["--clip_id", "demo-001"]