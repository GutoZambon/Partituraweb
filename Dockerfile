# PartiturasWeb: Node (front + API) + Python/music21 + Audiveris (OMR)
# + MuseScore 3 (renderização A4/Kindle) + MuseScore 4 (abrir .mscz novo).
# Multi-arquitetura: amd64 (Cloud Run/local) e arm64 (Oracle Always Free).
# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# 1. Audiveris compilado da fonte oficial.
#    O instalador Linux oficial só existe para x86_64, mas o Audiveris é
#    Java: compilando em x86_64 o installDist já embute as bibliotecas
#    nativas (tesseract/leptonica) de linux-x86_64 E linux-arm64, então o
#    mesmo artefato roda na VM ARM da Oracle com um JRE 25 arm64.
#    BUILDPLATFORM = compila nativo mesmo quando a imagem final é arm64.
# ---------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM eclipse-temurin:25-jdk-noble AS audiveris-build
ARG AUDIVERIS_VERSION=5.11.0
RUN apt-get update && apt-get install -y --no-install-recommends \
    git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch ${AUDIVERIS_VERSION} \
    https://github.com/Audiveris/audiveris.git /src/audiveris
WORKDIR /src/audiveris
RUN --mount=type=cache,target=/root/.gradle \
    ./gradlew :app:installDist -x test --no-daemon \
    && test -x app/build/install/Audiveris/bin/Audiveris \
    && ls app/build/install/Audiveris/lib | grep -q 'tesseract-.*linux-arm64' \
    && ls app/build/install/Audiveris/lib | grep -q 'tesseract-.*linux-x86_64'

# JRE 25 da arquitetura alvo (o Audiveris 5.11 exige Java 25).
FROM eclipse-temurin:25-jre-noble AS jre

# ---------------------------------------------------------------------------
# 2. Imagem final.
# ---------------------------------------------------------------------------
FROM node:22-slim
ARG TARGETARCH

# Dependências do sistema: Python, Tesseract (OCR dos títulos/dados de
# idioma), MuseScore 3 e bibliotecas gráficas. Todos têm pacote arm64.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv \
    tesseract-ocr tesseract-ocr-por tesseract-ocr-eng \
    musescore3 xvfb xauth libegl1 libopengl0 libxkbcommon0 \
    wget ca-certificates fontconfig libfreetype6 libxtst6 \
    libdbus-1-3 libnss3 \
    && (apt-get install -y --no-install-recommends libasound2t64 \
        || apt-get install -y --no-install-recommends libasound2) \
    && (apt-get install -y --no-install-recommends liblept5t64 \
        || apt-get install -y --no-install-recommends liblept5) \
    && rm -rf /var/lib/apt/lists/*

# Java 25 + Audiveris compilado (bin/Audiveris + lib/*.jar).
COPY --from=jre /opt/java/openjdk /opt/java
COPY --from=audiveris-build /src/audiveris/app/build/install/Audiveris /opt/audiveris
ENV JAVA_HOME=/opt/java
ENV PATH="/opt/java/bin:$PATH"
# Idiomas do OCR vêm dos pacotes tesseract-ocr-* do Debian.
ENV TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
RUN test -d "$TESSDATA_PREFIX" && chmod +x /opt/audiveris/bin/Audiveris

# MuseScore 4 (AppImage extraído) só para abrir .mscz salvo nele — o
# MuseScore 3 recusa arquivo da versão nova. Quem renderiza A4/Kindle
# continua sendo o 3, cujo estilo/cabeçalho é o testado.
# Asset e checksum conforme a arquitetura alvo.
RUN set -eu; \
    case "$TARGETARCH" in \
      amd64) MS_ARCH=x86_64;  MS_SHA=afd44bd4917225b6ec6e7030ed2e9085250ac5f33e5ff617d7f9cdab7b4d5979 ;; \
      arm64) MS_ARCH=aarch64; MS_SHA=384b02f16147eb1dcdf7f75fd41f6dbee8faaa1cd7aa0d2b9e396e1b6b204eba ;; \
      *) echo "arquitetura não suportada: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    wget -q "https://github.com/musescore/MuseScore/releases/download/v4.7.8/MuseScore-Studio-4.7.8.261202124-${MS_ARCH}.AppImage" \
      -O /tmp/musescore4.AppImage; \
    echo "${MS_SHA}  /tmp/musescore4.AppImage" | sha256sum -c -; \
    chmod +x /tmp/musescore4.AppImage; \
    cd /tmp && /tmp/musescore4.AppImage --appimage-extract > /dev/null; \
    mv /tmp/squashfs-root /opt/musescore4; \
    rm /tmp/musescore4.AppImage

# Python: music21 (anotações/Criar Baixos) + pypdf (contagem de páginas
# para o título paginado).
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Ambiente headless.
ENV JAVA_OPTS="-Xmx2G -Djava.awt.headless=true"
ENV QT_QPA_PLATFORM=offscreen
ENV NODE_ENV=production
ENV HOME=/tmp

# Aplicação Node.
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps
COPY . .
RUN npm run build

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD wget -qO- "http://127.0.0.1:${PORT:-8080}/api/health" || exit 1
CMD ["npm", "start"]
