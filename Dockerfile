# PartiturasWeb: Node (front + API) + Python/music21 + Audiveris (OMR)
# + MuseScore 3 (renderização A4/Kindle).
FROM node:22-slim

# 1. Dependências do sistema: Python, Java (Audiveris), Tesseract (OCR
#    dos títulos), MuseScore e bibliotecas gráficas.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv \
    openjdk-17-jre-headless \
    tesseract-ocr tesseract-ocr-por tesseract-ocr-eng \
    musescore3 xvfb xauth libegl1 libopengl0 libxkbcommon0 \
    wget ca-certificates fontconfig libfreetype6 liblept5 libxtst6 \
    && rm -rf /var/lib/apt/lists/*

# 2. Audiveris oficial 5.11.0 (instala em /opt/audiveris).
RUN wget -q https://github.com/Audiveris/audiveris/releases/download/5.11.0/Audiveris-5.11.0-ubuntu22.04-x86_64.deb -O /tmp/audiveris.deb \
    && dpkg-deb -x /tmp/audiveris.deb / \
    && chmod +x /opt/audiveris/bin/Audiveris \
    && rm /tmp/audiveris.deb

# 2b. MuseScore 4 (AppImage extraído) só para abrir .mscz salvo nele —
#     o MuseScore 3 recusa arquivo da versão nova. Quem renderiza
#     A4/Kindle continua sendo o 3, cujo estilo/cabeçalho é o testado.
RUN wget -q https://github.com/musescore/MuseScore/releases/download/v4.7.8/MuseScore-Studio-4.7.8.261202124-x86_64.AppImage -O /tmp/musescore4.AppImage \
    && echo "afd44bd4917225b6ec6e7030ed2e9085250ac5f33e5ff617d7f9cdab7b4d5979  /tmp/musescore4.AppImage" | sha256sum -c - \
    && chmod +x /tmp/musescore4.AppImage \
    && cd /tmp && /tmp/musescore4.AppImage --appimage-extract > /dev/null \
    && mv /tmp/squashfs-root /opt/musescore4 \
    && rm /tmp/musescore4.AppImage

# 3. Python: music21 (anotações/Criar Baixos) + pypdf (contagem de
#    páginas para o título paginado).
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# 4. Ambiente headless.
ENV JAVA_OPTS="-Xmx2G -Djava.awt.headless=true"
ENV QT_QPA_PLATFORM=offscreen
ENV NODE_ENV=production

# 5. Aplicação Node.
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps
COPY . .
RUN npm run build

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD wget -qO- "http://127.0.0.1:${PORT:-8080}/api/health" || exit 1
CMD ["npm", "start"]
