# syntax=docker/dockerfile:1
#
# aitu-backend, development image (implementation 08, Phase 3; plan section 10.3).
#
# The image holds the system tools and the Python environment, nothing else. `compose.yaml` mounts
# the repository at the same place (/work/aimpromptu), so the code, the tests and the data are the
# host's own files, uvicorn reloads on every edit, and a note written in the container is a note on
# the host. A production image, with the code copied in, comes later (Q-5).
#
# PyTorch comes from PyPI exactly as `uv.lock` pins it. Its Linux wheel carries its own CUDA
# libraries (the nvidia-* packages), so the base does not need to be a CUDA image: the NVIDIA
# Container Toolkit adds the driver at run time, and that is all torch needs.
#
# Build from the repository root with `make build` (or `docker compose build backend`).

FROM ghcr.io/astral-sh/uv:0.11.3 AS uv
FROM denoland/deno:bin-2.9.7 AS deno

# opencode, the client of the structure reader of the work skeleton (implementation 09, Phase 5, task 5.6): the release binary
# of the same version as on the host (2.4.5; its sha256 is the one of the release's SHA256SUMS, and the extracted file is
# byte-identical to the host's). `ADD --checksum` stops the build if the download differs. Its login is not here: it is the
# user's OpenCode subscription, kept in /home/app (the mounted AITU_CACHE_DIR), see the comment at the ENV below.
FROM python:3.12-slim-bookworm AS opencode
ADD --checksum=sha256:51a439e5522d4dd05c2ac8e97cf3cfddeffdc3d4116f644acb901741d940fdff \
    https://github.com/anomalyco/opencode/releases/download/v2.4.5/opencode-linux-x64.tar.gz /opencode.tar.gz
RUN tar -xzf /opencode.tar.gz -C / opencode && chmod 755 /opencode

# sfizz_render, the offline piano renderer (the sound of the piano, implementation 10): sfizz 1.2.3 (BSD-2), built from the
# release tarball (which carries its own externals) with only the command-line renderer: no JACK, no plugins, no tests. It reads an
# SFZ sample set (Accurate-Salamander) and a MIDI file and writes a stereo WAV (`sfizz_render --sfz X.sfz --midi Y.mid --wav out.wav
# -s 44100 -q 2 -b 1024`). It is built here, on the same Debian as the final stage, so the libraries it links to are the ones the
# final stage has; the compilers stay in this stage and only the binary travels. `ADD --checksum` stops the build if the download differs.
FROM python:3.12-slim-bookworm AS sfizz
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake ninja-build ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:a9339eac7620d7f0f6b44bdfe860680fab73e66efad4b5f15b21198dd9436822 \
    https://github.com/sfztools/sfizz/releases/download/1.2.3/sfizz-1.2.3.tar.gz /sfizz.tar.gz
RUN mkdir /src /out \
    && tar -xzf /sfizz.tar.gz -C /src --strip-components=1 \
    && cd /src \
    && cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DSFIZZ_JACK=OFF -DSFIZZ_VST=OFF -DSFIZZ_LV2=OFF -DSFIZZ_PUREDATA=OFF -DSFIZZ_AU=OFF \
        -DSFIZZ_RENDER=ON -DSFIZZ_TESTS=OFF -DSFIZZ_DEVTOOLS=OFF -DSFIZZ_BENCHMARKS=OFF -DSFIZZ_DEMOS=OFF \
        -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    && cmake --build build -j 4 --target sfizz_render \
    && install -m 755 "$(find build -type f -name sfizz_render | head -n 1)" /out/sfizz_render

FROM python:3.12-slim-bookworm

# ffmpeg: the audio normaliser and yt-dlp's mp3 extraction. deno: the JavaScript runtime yt-dlp
# needs to read YouTube's player. curl: the healthcheck. tesseract-ocr-*: the language data of the text OCR of the work
# skeleton (`tesserocr`, a Python wheel that carries its own Tesseract library, reads them from /usr/share/tesseract-ocr/5/tessdata;
# the `tesseract` command line is the fallback). opencode: see its stage above; it is on the PATH of every user.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu tesseract-ocr-fra tesseract-ocr-ita tesseract-ocr-pol \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /uvx /usr/local/bin/
COPY --from=deno /deno /usr/local/bin/deno
COPY --from=opencode /opencode /usr/local/bin/opencode

# The host user's id, so files written into the mounted repository belong to the host user and not
# to root. `make build` passes the real ids.
ARG UID=1000
ARG GID=1000
RUN groupadd --gid "${GID}" app \
    && useradd --uid "${UID}" --gid "${GID}" --create-home --home-dir /home/app app \
    && install -d -o app -g app /opt/venv /opt/python /work/aimpromptu/aitu-backend

# opencode keeps its login (table `credential`) and its sessions in ~/.local/share/opencode/opencode.db, its configuration in
# ~/.config/opencode and its cache in ~/.cache/opencode: with HOME=/home/app that is the mounted AITU_CACHE_DIR, so a login made
# once survives a new container. The user logs in once:
#   docker compose run --rm --no-deps backend opencode auth login --standalone opencode
# (or `docker compose exec backend ...` with the app up). Autoupdate is off: the version is pinned in the stage above.

# The environment lives outside the mounted folder, so the host's own `.venv` (built for the host)
# is never used in here and the other way round.
#
# The Python of the environment is uv's (python-build-standalone), not Debian's: the new sheet engine draws about
# 30 % faster on it (implementation 03, Phase 3 section 7.2: the container went from 32 % slower than the host to
# about 8 %). It is downloaded once, in its own layer, into /opt/python; every later uv call stays offline.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PYTHON_PREFERENCE=only-managed \
    UV_PYTHON_DOWNLOADS=never \
    UV_FROZEN=1 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    OPENCODE_DISABLE_AUTOUPDATE=true

USER app
WORKDIR /work/aimpromptu/aitu-backend

RUN UV_PYTHON_DOWNLOADS=automatic uv python install 3.12

# Every engine, the PDF sheet reader (implementation 07) and the dev tools (pytest, black, flake8,
# mypy). Only the two files that decide the environment are needed here, so a code change never
# rebuilds this layer.
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=${UID},gid=${GID} \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --no-install-project \
        --extra transcription --extra transkun --extra muscriptor --extra omr --group dev

# sfizz_render: see its stage above; it links only to libraries the base image already has. It is copied
# after the environment, so a new renderer never rebuilds the layers above.
COPY --from=sfizz /out/sfizz_render /usr/local/bin/sfizz_render

# The package itself comes from the mounted `src/` (pytest's `pythonpath` does the same for tests).
ENV PYTHONPATH=/work/aimpromptu/aitu-backend/src \
    AITU_HOST=0.0.0.0 \
    AITU_PORT=8765

EXPOSE 8765
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
    CMD curl -fsS "http://127.0.0.1:${AITU_PORT}/health" || exit 1

CMD ["sh", "-c", "exec python -m uvicorn aitu_backend.main:app --host \"$AITU_HOST\" --port \"$AITU_PORT\" --reload --reload-dir src"]
