# PartiturasWeb

Processador de partituras para metais (fanfarra): recebe PDF (até 2
páginas, via Audiveris/OMR), MusicXML (`.xml`/`.mxl`) ou MuseScore
(`.mscz`) e devolve um ZIP com os formatos **A4** e **Kindle**
(296,93 × 170 mm paisagem), cada um em PDF, MSCZ, MXL e estilo `.mss`.

## Modos

- **Trompete / Trombone / Tuba / Bombardino** — nome da nota em
  português + dedilhado/posição em cada nota. Bombardino e Trombone
  em clave de Sol são transpostos para clave de Fá (−M9).
- **Apenas Notas** — só o nome das notas.
- **Apenas Formatação** — só reformata para A4/Kindle.
- **Criar Baixos** — gera a parte de tuba (baixo de condução
  tônica/quinta) a partir das cifras da partitura, já anotada com
  nome da nota e posição dos pistos. Lê cifras `<harmony>` e cifras
  escritas como texto, respeita mudança de acorde no meio do compasso,
  inversões (`F/A`), repetições, seções e anacruse. Sem cifra, estima
  a harmonia pela melodia e avisa na tela para conferir no ensaio.

## Título e paginação

O título é resolvido uma única vez (movement-title → work-title →
maior credit da página 1 → nome do arquivo) e aparece **uma vez por
página**: `Título` se for uma página só, `Título (1/3)`, `(2/3)`…
se forem várias, tanto no A4 quanto no Kindle. Quebras de sistema e
de página herdadas do arquivo de origem são removidas, porque foram
pensadas para outro formato.

## Rodar local

Requer Node ≥ 20, Python 3 com `pip install -r requirements.txt`,
MuseScore 3 (`musescore3` no PATH) e, para PDF, o Audiveris em
`/opt/audiveris/bin/Audiveris`.

```bash
npm ci --legacy-peer-deps
npm run dev        # http://localhost:8080
npm run lint       # tsc --noEmit
npm test           # testes do processador Python
npm run build      # build de produção em dist/
```

## Publicar grátis (Oracle Cloud Always Free)

A imagem Docker é multi-arquitetura (amd64 + arm64): o Audiveris é
compilado da fonte oficial (o instalador Linux só existe para x86_64)
e roda na VM ARM gratuita da Oracle com JRE 25. Cada push na `main`
publica `ghcr.io/gutozambon/partituraweb:latest` pelo GitHub Actions.
Passo a passo completo em [`deploy/oracle/README.md`](deploy/oracle/README.md):
VM Ampere A1 (2 OCPU/12 GB) + Docker Compose + Caddy com HTTPS
automático.

## Publicar (Cloud Run + Firebase Hosting)

Alternativa paga conforme o uso. O `firebase.json` aponta o Hosting
para o serviço Cloud Run `partituraweb` em `southamerica-east1`.

```bash
# 1. Build e deploy do serviço
gcloud run deploy partituraweb \
  --source . \
  --region southamerica-east1 \
  --memory 2Gi \
  --timeout 600 \
  --allow-unauthenticated

# 2. Hosting (proxy para o Cloud Run)
firebase deploy --only hosting
```

Memória de 2 GiB é o mínimo confortável: Audiveris (Java, `-Xmx2G`)
e MuseScore rodam no mesmo processo de requisição. O timeout de
600 s cobre o OMR de um PDF de 2 páginas com folga.

## Estrutura

- `src/` — interface React (upload, modo, pré-visualização A4).
- `server.ts` — API Express: valida, roda Audiveris/MuseScore/Python
  sem shell e devolve o ZIP + XML de pré-visualização.
- `scripts/process_score.py` — pipeline musical (music21): título,
  layout A4/Kindle, anotações, Criar Baixos e renderização paginada.
- `scripts/test_process_score.py` — testes (título, layout, baixos;
  renderização quando há MuseScore instalado).
