import express from 'express';
import path from 'path';
import { fileURLToPath } from 'url';
import { execFile } from 'child_process';
import fs from 'fs/promises';
import fsSync from 'fs';
import os from 'os';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const app = express();
const PORT = Number(process.env.PORT) || 8080;

const MODOS_VALIDOS = [
  'Trompete',
  'Trombone',
  'Tuba',
  'Bombardino',
  'Apenas Notas',
  'Apenas Formatação',
  'Criar Baixos',
] as const;

const EXTENSOES_BASE64 = ['pdf', 'mscz', 'mscx'];
const EXTENSOES_XML = ['xml', 'musicxml', 'mxl'];

// 25 MB de arquivo viram ~33 MB em base64.
app.use(express.json({ limit: '40mb' }));

app.get('/api/health', (_req, res) => {
  res.json({ status: 'ok', time: new Date().toISOString() });
});

interface ResultadoComando {
  stdout: string;
  stderr: string;
}

/** execFile sem shell: nome de arquivo/modo nunca vira comando. */
function rodar(
  comando: string,
  args: string[],
  timeoutMs: number,
  envExtra: NodeJS.ProcessEnv = {},
): Promise<ResultadoComando> {
  return new Promise((resolve, reject) => {
    execFile(
      comando,
      args,
      {
        timeout: timeoutMs,
        maxBuffer: 16 * 1024 * 1024,
        env: { ...process.env, ...envExtra },
      },
      (error, stdout, stderr) => {
        if (error) {
          const detalhe = (stderr || stdout || error.message || '').trim();
          reject(new Error(detalhe.slice(-1200) || error.message));
        } else {
          resolve({ stdout, stderr });
        }
      },
    );
  });
}

async function rodarComXvfb(
  comando: string,
  args: string[],
  timeoutMs: number,
  envExtra: NodeJS.ProcessEnv = {},
): Promise<ResultadoComando> {
  if (fsSync.existsSync('/usr/bin/xvfb-run')) {
    return rodar('xvfb-run', ['-a', comando, ...args], timeoutMs, envExtra);
  }
  return rodar(comando, args, timeoutMs, envExtra);
}

function caminhoScriptPython(): string {
  const candidatos = [
    path.resolve(__dirname, 'scripts', 'process_score.py'),
    path.resolve(process.cwd(), 'scripts', 'process_score.py'),
  ];
  return candidatos.find((c) => fsSync.existsSync(c)) ?? candidatos[0];
}

app.post('/api/process-all', async (req, res) => {
  const { fileBase64, xmlContent, fileName, instrument } = req.body ?? {};

  if (!MODOS_VALIDOS.includes(instrument)) {
    return res.status(400).json({
      error: `Modo inválido. Opções: ${MODOS_VALIDOS.join(', ')}.`,
    });
  }
  if (Boolean(fileBase64) === Boolean(xmlContent)) {
    return res.status(400).json({
      error: 'Envie exatamente um arquivo (fileBase64 ou xmlContent).',
    });
  }
  const nomeOriginal = typeof fileName === 'string' && fileName ? fileName : 'partitura.xml';
  const ext = nomeOriginal.split('.').pop()?.toLowerCase() ?? '';
  if (fileBase64 && !EXTENSOES_BASE64.includes(ext)) {
    return res.status(400).json({ error: `Formato não aceito para upload binário: .${ext}` });
  }
  if (xmlContent && !EXTENSOES_XML.includes(ext)) {
    return res.status(400).json({ error: `Formato não aceito para MusicXML: .${ext}` });
  }

  // Nome seguro para caminhos; o nome original (com acentos) vai como
  // argumento separado só para o título de reserva.
  const cleanName =
    nomeOriginal
      .replace(/\.[^/.]+$/, '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-zA-Z0-9_-]/g, '_')
      .replace(/_+/g, '_')
      .slice(0, 80) || 'partitura';

  const tempDir = await fs.mkdtemp(path.join(os.tmpdir(), 'partituraweb-'));

  try {
    let inputFilePath = '';

    if (fileBase64) {
      const buffer = Buffer.from(fileBase64, 'base64');
      if (buffer.length === 0) {
        return res.status(400).json({ error: 'Arquivo vazio ou base64 inválido.' });
      }

      if (ext === 'pdf') {
        const pdfPath = path.join(tempDir, `${cleanName}.pdf`);
        await fs.writeFile(pdfPath, buffer);
        console.log(`[OMR] Audiveris: ${cleanName}.pdf`);
        await rodarComXvfb(
          '/opt/audiveris/bin/Audiveris',
          ['-batch', '-export', '-output', tempDir, pdfPath],
          300_000,
          { JAVA_OPTS: '-Xmx2G -Djava.awt.headless=true' },
        ).catch((e: Error) => {
          // O Audiveris às vezes sai com erro mas gera o .mxl; só é
          // fatal se nenhum MusicXML aparecer (checagem logo abaixo).
          console.warn(`[Audiveris] ${e.message.slice(-300)}`);
        });

        const arquivos = await fs.readdir(tempDir);
        const candidatos = arquivos
          .filter((f) => /\.(mxl|xml|musicxml)$/i.test(f))
          .sort((a, b) => {
            const score = (f: string) =>
              (f.startsWith(cleanName) ? 0 : 2) + (f.endsWith('.mxl') ? 0 : 1);
            return score(a) - score(b);
          });
        if (candidatos.length === 0) {
          throw new Error(
            'O Audiveris não identificou pautas legíveis nesse PDF. ' +
              'Confira se a partitura está nítida e sem cortes.',
          );
        }
        if (candidatos.length > 1) {
          console.warn(
            `[OMR] ${candidatos.length} movimentos gerados; usando ${candidatos[0]}`,
          );
        }
        inputFilePath = path.join(tempDir, candidatos[0]);
      } else {
        // .mscz/.mscx -> MusicXML via MuseScore
        const msczPath = path.join(tempDir, `${cleanName}.${ext}`);
        await fs.writeFile(msczPath, buffer);
        const mxlConvertido = path.join(tempDir, `${cleanName}.mxl`);
        // MuseScore 4 primeiro: arquivo .mscz salvo nele não abre no 3
        // (que continua sendo quem renderiza A4/Kindle). Se o 4 não
        // estiver instalado ou falhar, tenta o 3.
        const candidatos = [
          process.env.MUSESCORE4_BIN,
          '/opt/musescore4/AppRun',
          'musescore4',
          'mscore4portable',
          'musescore3',
          'mscore3',
          'musescore',
          'mscore',
        ].filter((c): c is string => Boolean(c));
        let convertido = false;
        let ultimoErro = '';
        for (const candidato of candidatos) {
          const existe = candidato.includes('/')
            ? fsSync.existsSync(candidato)
            : fsSync.existsSync(`/usr/bin/${candidato}`) ||
              fsSync.existsSync(`/usr/local/bin/${candidato}`);
          if (!existe) continue;
          try {
            await rodarComXvfb(candidato, [msczPath, '-o', mxlConvertido], 120_000);
            if (fsSync.existsSync(mxlConvertido)) {
              convertido = true;
              break;
            }
          } catch (e) {
            ultimoErro = e instanceof Error ? e.message : String(e);
          }
        }
        if (!convertido) {
          throw new Error(
            'Não consegui converter o arquivo do MuseScore. ' +
              'Se ele foi salvo no MuseScore 4, exporte como MusicXML (.mxl) ' +
              `e envie de novo. Detalhe: ${ultimoErro.slice(-300)}`,
          );
        }
        if (!fsSync.existsSync(mxlConvertido)) {
          throw new Error('Falha ao converter a partitura do MuseScore para MusicXML.');
        }
        inputFilePath = mxlConvertido;
      }
    } else {
      inputFilePath = path.join(tempDir, `${cleanName}.xml`);
      await fs.writeFile(inputFilePath, xmlContent, 'utf-8');
    }

    console.log(`[Processamento] ${cleanName} — modo ${instrument}`);
    const pythonBin = fsSync.existsSync('/opt/venv/bin/python')
      ? '/opt/venv/bin/python'
      : 'python3';
    const { stdout } = await rodar(
      pythonBin,
      [caminhoScriptPython(), inputFilePath, instrument, tempDir, nomeOriginal],
      240_000,
    );

    const campo = (nome: string) =>
      stdout.match(new RegExp(`^${nome}:(.*)$`, 'm'))?.[1]?.trim() ?? '';
    const previewPath = campo('OUT');
    const zipPath = campo('ZIP');
    if (!previewPath || !zipPath || !fsSync.existsSync(zipPath)) {
      throw new Error('O processamento terminou sem gerar o pacote completo.');
    }

    const processedXml = await fs.readFile(previewPath, 'utf-8');
    const zipBuffer = await fs.readFile(zipPath);
    const report = campo('REPORT')
      .split(' | ')
      .map((s) => s.trim())
      .filter(Boolean);

    res.json({
      success: true,
      title: campo('TITLE'),
      detectedKey: campo('KEY'),
      report,
      processedXml,
      zipBase64: zipBuffer.toString('base64'),
      zipFileName: `${cleanName}_pacote_completo.zip`,
    });
  } catch (err) {
    const mensagem = err instanceof Error ? err.message : String(err);
    console.error(`[Erro] ${mensagem}`);
    // Erros do pipeline já vêm em português e acionáveis (ERRO: ...).
    const limpa = mensagem.replace(/^ERRO:\s*/m, '').trim();
    res.status(500).json({ error: 'Falha ao processar a partitura.', details: limpa });
  } finally {
    await fs.rm(tempDir, { recursive: true, force: true }).catch(() => {});
  }
});

async function startServer() {
  const isProd = process.env.NODE_ENV === 'production';
  if (!isProd) {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const dist = path.resolve(__dirname, 'dist');
    app.use(
      express.static(dist, {
        setHeaders: (res, filePath) => {
          if (filePath.endsWith('index.html')) {
            res.setHeader('Cache-Control', 'no-cache');
          } else if (filePath.includes(`${path.sep}assets${path.sep}`)) {
            res.setHeader('Cache-Control', 'public, max-age=31536000, immutable');
          }
        },
      }),
    );
    app.get('*', (_req, res) => {
      res.sendFile(path.join(dist, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`PartiturasWeb rodando na porta ${PORT} (prod: ${isProd})`);
  });
}

startServer().catch((err) => {
  console.error('[Fatal Startup Error]:', err);
  process.exit(1);
});
