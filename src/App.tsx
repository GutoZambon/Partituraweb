import React, { Suspense, lazy, useRef, useState } from 'react';
import { INSTRUMENTOS, InstrumentType, ScoreItem } from './types/music';
import { extractMusicXml } from './utils/musicLogic';
import {
  Music2,
  FileUp,
  Loader2,
  Download,
  RotateCcw,
  AlertCircle,
  CheckCircle2,
  Info,
} from 'lucide-react';

// OSMD é pesado: só carrega quando há partitura para pré-visualizar.
const ScoreViewer = lazy(() =>
  import('./components/ScoreViewer').then((m) => ({ default: m.ScoreViewer })),
);

const EXTENSOES_ACEITAS = ['pdf', 'xml', 'mxl', 'musicxml', 'mscz', 'mscx'];
const TAMANHO_MAX_MB = 25;
const MAX_TENTATIVAS = 3;

const DESCRICOES: Partial<Record<InstrumentType, string>> = {
  'Criar Baixos':
    'Gera a parte de tuba (baixo de condução tônica/quinta) a partir das cifras da partitura, já com nome da nota e posição dos pistos.',
  'Apenas Notas': 'Só o nome das notas em português, sem dedilhado.',
  'Apenas Formatação': 'Só reformata para A4 e Kindle, sem anotações.',
};

function baixarZip(base64Data: string, fileName: string) {
  const bytes = Uint8Array.from(atob(base64Data), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function lerBase64(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  let binario = '';
  const bytes = new Uint8Array(buffer);
  const bloco = 0x8000;
  for (let i = 0; i < bytes.length; i += bloco) {
    binario += String.fromCharCode(...bytes.subarray(i, i + bloco));
  }
  return btoa(binario);
}

export default function App() {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [instrument, setInstrument] = useState<InstrumentType>('Trompete');
  const [isProcessing, setIsProcessing] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [processedScore, setProcessedScore] = useState<ScoreItem | null>(null);

  const limparInput = () => {
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const handleFileSelect = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErrorMessage(null);

    if (files.length > 1) {
      setErrorMessage('Envie apenas 1 arquivo por vez.');
      limparInput();
      return;
    }
    const file = files[0];
    const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
    if (!EXTENSOES_ACEITAS.includes(ext)) {
      setErrorMessage(
        `Formato não aceito: .${ext}. Envie PDF, MusicXML (.xml/.mxl) ou MuseScore (.mscz).`,
      );
      limparInput();
      return;
    }
    if (file.size > TAMANHO_MAX_MB * 1024 * 1024) {
      setErrorMessage(`Arquivo muito grande (máx. ${TAMANHO_MAX_MB} MB).`);
      limparInput();
      return;
    }
    if (ext === 'pdf') {
      try {
        const { PDFDocument } = await import('pdf-lib');
        const pdfDoc = await PDFDocument.load(await file.arrayBuffer(), {
          ignoreEncryption: true,
        });
        const totalPages = pdfDoc.getPageCount();
        if (totalPages > 2) {
          setErrorMessage(
            `O PDF possui ${totalPages} páginas. O limite é de 2 páginas por arquivo.`,
          );
          limparInput();
          return;
        }
      } catch {
        setErrorMessage('Não consegui ler esse PDF. Confira se o arquivo não está corrompido.');
        limparInput();
        return;
      }
    }
    setSelectedFile(file);
  };

  const handleProcess = async () => {
    if (!selectedFile || isProcessing) return;
    setIsProcessing(true);
    setErrorMessage(null);

    const ext = selectedFile.name.split('.').pop()?.toLowerCase() ?? '';
    const payload: Record<string, string> = {
      fileName: selectedFile.name,
      instrument,
    };
    try {
      if (ext === 'pdf' || ext === 'mscz' || ext === 'mscx') {
        payload.fileBase64 = await lerBase64(selectedFile);
      } else if (ext === 'mxl') {
        payload.xmlContent = await extractMusicXml(await selectedFile.arrayBuffer());
      } else {
        payload.xmlContent = await selectedFile.text();
      }
    } catch (e) {
      setErrorMessage(`Erro ao preparar o arquivo: ${e instanceof Error ? e.message : e}`);
      setIsProcessing(false);
      return;
    }

    // Só repete em falha transitória (rede, 502/503/504 — ex.: cold start
    // do Cloud Run). Erro de processamento é determinístico: repetir o
    // mesmo arquivo 5 vezes só gastava minutos de Audiveris à toa.
    let ultimoErro = '';
    for (let tentativa = 1; tentativa <= MAX_TENTATIVAS; tentativa++) {
      setStatusMessage(
        tentativa === 1
          ? 'Processando partitura...'
          : `Tentativa ${tentativa} de ${MAX_TENTATIVAS}...`,
      );
      try {
        const res = await fetch('/api/process-all', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const transitorio = [502, 503, 504].includes(res.status);
          ultimoErro = data.details || data.error || `HTTP ${res.status}`;
          if (transitorio && tentativa < MAX_TENTATIVAS) {
            await new Promise((r) => setTimeout(r, 2000 * tentativa));
            continue;
          }
          throw new Error(ultimoErro);
        }
        if (!data.zipBase64 || !data.processedXml) {
          throw new Error('O servidor respondeu sem o pacote gerado. Tente de novo.');
        }

        baixarZip(data.zipBase64, data.zipFileName);
        setProcessedScore({
          id: crypto.randomUUID(),
          fileName: selectedFile.name,
          instrument,
          xmlContent: data.processedXml,
          title: data.title,
          detectedKey: data.detectedKey,
          report: Array.isArray(data.report) ? data.report : [],
          zipBase64: data.zipBase64,
          zipFileName: data.zipFileName,
        });
        setIsProcessing(false);
        setStatusMessage(null);
        return;
      } catch (err) {
        ultimoErro = err instanceof Error ? err.message : 'Falha de processamento';
        const erroDeRede = err instanceof TypeError;
        if (erroDeRede && tentativa < MAX_TENTATIVAS) {
          await new Promise((r) => setTimeout(r, 2000 * tentativa));
          continue;
        }
        break;
      }
    }

    setErrorMessage(ultimoErro || 'Falha de processamento.');
    setIsProcessing(false);
    setStatusMessage(null);
  };

  const handleReset = () => {
    setSelectedFile(null);
    setProcessedScore(null);
    setErrorMessage(null);
    limparInput();
  };

  return (
    <div className="min-h-screen bg-[#FAF9F6] text-stone-900 flex flex-col font-['Plus_Jakarta_Sans',sans-serif]">
      <header className="border-b border-stone-200 bg-white/95 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-4xl mx-auto px-4 h-14 sm:h-16 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center text-white shadow-xs">
              <Music2 className="w-4 h-4" />
            </div>
            <span className="text-base sm:text-lg font-bold tracking-tight text-stone-900">
              PartiturasWeb
            </span>
          </div>
          {processedScore?.zipBase64 && (
            <button
              onClick={() => baixarZip(processedScore.zipBase64!, processedScore.zipFileName!)}
              className="px-3 py-1.5 text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg shadow-xs flex items-center gap-1.5"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Baixar ZIP</span>
            </button>
          )}
        </div>
      </header>

      <main className="flex-1 max-w-4xl w-full mx-auto px-4 py-6 space-y-6">
        {!processedScore ? (
          <div className="bg-white border border-stone-200 rounded-2xl p-5 sm:p-8 shadow-xs space-y-6">
            <div className="space-y-1">
              <h1 className="text-lg sm:text-xl font-bold text-stone-900">
                Processador de Partituras
              </h1>
              <p className="text-xs sm:text-sm text-stone-500">
                Gere os pacotes completos de A4, Kindle e arquivos editáveis para a sua banda.
              </p>
            </div>

            <div className="space-y-2">
              <label className="text-xs font-bold uppercase tracking-wider text-stone-500 block">
                1. Selecione a partitura (PDF máx. 2 pág., XML ou MuseScore):
              </label>
              <div
                onClick={() => !isProcessing && fileInputRef.current?.click()}
                className="border-2 border-dashed border-stone-300 hover:border-indigo-500 rounded-xl p-6 text-center cursor-pointer transition-colors bg-stone-50/50 hover:bg-indigo-50/30"
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.xml,.mxl,.musicxml,.mscz,.mscx"
                  className="hidden"
                  onChange={(e) => handleFileSelect(e.target.files)}
                />
                <FileUp className="w-8 h-8 mx-auto text-stone-400 mb-2" />
                <span className="text-sm font-semibold text-stone-800 block">
                  {selectedFile ? selectedFile.name : 'Toque para escolher o arquivo'}
                </span>
                <span className="text-xs text-stone-500 block mt-0.5">
                  {selectedFile
                    ? `${(selectedFile.size / 1024).toFixed(1)} KB`
                    : 'PDF (até 2 pág.), XML, MXL ou MSCZ'}
                </span>
              </div>
            </div>

            <div className="space-y-2">
              <label className="text-xs font-bold uppercase tracking-wider text-stone-500 block">
                2. Escolha o instrumento ou modo:
              </label>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {INSTRUMENTOS.map((inst) => (
                  <button
                    key={inst}
                    type="button"
                    disabled={isProcessing}
                    onClick={() => setInstrument(inst)}
                    className={`py-2.5 px-3 text-xs font-semibold rounded-lg transition-all text-center truncate ${
                      instrument === inst
                        ? 'bg-indigo-600 text-white shadow-xs'
                        : 'bg-stone-100 text-stone-700 hover:bg-stone-200'
                    }`}
                  >
                    {inst}
                  </button>
                ))}
              </div>
              {DESCRICOES[instrument] && (
                <p className="text-xs text-stone-500 flex items-start gap-1.5 pt-1">
                  <Info className="w-3.5 h-3.5 mt-0.5 shrink-0 text-indigo-500" />
                  <span>{DESCRICOES[instrument]}</span>
                </p>
              )}
            </div>

            <button
              type="button"
              onClick={handleProcess}
              disabled={!selectedFile || isProcessing}
              className="w-full py-3.5 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white font-semibold text-sm rounded-xl transition-all shadow-sm flex items-center justify-center gap-2"
            >
              {isProcessing ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>{statusMessage ?? 'Processando...'}</span>
                </>
              ) : (
                <span>Processar e gerar pacote</span>
              )}
            </button>

            {errorMessage && (
              <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-900 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-semibold flex items-center gap-1.5">
                    <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
                    Erro no processamento
                  </span>
                  <button
                    onClick={() => setErrorMessage(null)}
                    className="text-stone-400 hover:text-stone-700"
                    aria-label="Fechar erro"
                  >
                    ✕
                  </button>
                </div>
                <p className="text-[11px] text-red-800 whitespace-pre-wrap">{errorMessage}</p>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="bg-white border border-stone-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 shadow-xs">
              <div className="flex items-center gap-2 text-emerald-800 text-xs font-semibold">
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                <span>
                  {processedScore.title
                    ? `“${processedScore.title}” processada com sucesso!`
                    : 'Partitura processada com sucesso!'}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => baixarZip(processedScore.zipBase64!, processedScore.zipFileName!)}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg shadow-xs flex items-center gap-1.5"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Baixar pacote completo (.ZIP)</span>
                </button>
                <button
                  type="button"
                  onClick={handleReset}
                  className="px-3 py-2 bg-stone-100 hover:bg-stone-200 text-stone-700 text-xs font-semibold rounded-lg flex items-center gap-1.5 transition-colors"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Nova partitura</span>
                </button>
              </div>
            </div>

            {processedScore.report && processedScore.report.length > 0 && (
              <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 text-xs text-amber-900 space-y-1">
                <p className="font-semibold flex items-center gap-1.5">
                  <Info className="w-4 h-4 text-amber-600" />
                  Avisos do processamento
                </p>
                <ul className="list-disc list-inside space-y-0.5">
                  {processedScore.report.map((aviso) => (
                    <li key={aviso}>{aviso}</li>
                  ))}
                </ul>
              </div>
            )}

            <Suspense
              fallback={
                <div className="bg-white border border-stone-200 rounded-xl p-12 text-center text-xs text-stone-500">
                  Carregando pré-visualização...
                </div>
              }
            >
              <ScoreViewer score={processedScore} />
            </Suspense>
          </div>
        )}
      </main>
    </div>
  );
}
