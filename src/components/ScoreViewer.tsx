import React, { useEffect, useRef, useState } from 'react';
import { OpenSheetMusicDisplay } from 'opensheetmusicdisplay';
import { ScoreItem } from '../types/music';
import { ZoomIn, ZoomOut, RotateCcw, AlertTriangle, CheckCircle, Loader2 } from 'lucide-react';

interface ScoreViewerProps {
  score: ScoreItem;
}

/**
 * Pré-visualização A4 do XML já processado pelo servidor.
 *
 * Antes, este componente chamava /api/process-xml (rota que não existe)
 * para reprocessar a partitura já pronta — a pré-visualização quebrava
 * e, se a rota existisse, anotaria nome/dedilhado pela segunda vez.
 * Agora ele só desenha o XML que veio na resposta, cujo título já vem
 * único como movement-title (drawTitle) e sem credits duplicando.
 */
export const ScoreViewer: React.FC<ScoreViewerProps> = ({ score }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const osmdRef = useRef<OpenSheetMusicDisplay | null>(null);
  const [zoom, setZoom] = useState(1.0);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [isRendering, setIsRendering] = useState(false);

  useEffect(() => {
    if (!containerRef.current || !score.xmlContent) return;
    let cancelled = false;
    setIsRendering(true);
    setRenderError(null);
    containerRef.current.innerHTML = '';

    const osmd = new OpenSheetMusicDisplay(containerRef.current, {
      autoResize: true,
      backend: 'svg',
      drawTitle: true,
      drawSubtitle: false,
      drawPartNames: false,
      drawFingerings: true,
      drawLyrics: true,
      drawingParameters: 'compact',
    });
    osmdRef.current = osmd;

    osmd
      .load(score.xmlContent)
      .then(() => {
        if (cancelled) return;
        osmd.zoom = zoom;
        osmd.render();
      })
      .catch((err: unknown) => {
        console.error('Erro ao renderizar partitura:', err);
        if (!cancelled) {
          setRenderError(
            err instanceof Error ? err.message : 'Falha ao renderizar a partitura na tela.',
          );
        }
      })
      .finally(() => {
        if (!cancelled) setIsRendering(false);
      });

    return () => {
      cancelled = true;
    };
    // zoom é aplicado no efeito abaixo, sem recarregar o XML.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [score]);

  useEffect(() => {
    const osmd = osmdRef.current;
    if (osmd && !isRendering && !renderError) {
      try {
        osmd.zoom = zoom;
        osmd.render();
      } catch {
        /* zoom antes do load terminar: o efeito principal aplica */
      }
    }
  }, [zoom, isRendering, renderError]);

  return (
    <div className="bg-white border border-stone-200 rounded-xl overflow-hidden shadow-xs flex flex-col">
      <div className="px-5 py-3 border-b border-stone-100 flex flex-wrap items-center justify-between gap-3 bg-stone-50/70">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-stone-900">
              {score.title || score.fileName}
            </span>
            <span className="text-xs font-medium px-2 py-0.5 rounded bg-indigo-50 text-indigo-700">
              {score.instrument}
            </span>
          </div>
          {score.detectedKey && (
            <p className="text-xs text-stone-500 font-mono">
              Tom: <span className="font-semibold text-stone-800">{score.detectedKey}</span>
            </p>
          )}
        </div>

        <div className="flex items-center gap-1.5 bg-white border border-stone-200 rounded-lg p-1">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(z - 0.15, 0.6))}
            title="Reduzir zoom"
            className="p-1 rounded hover:bg-stone-100 text-stone-600 transition-colors"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <span className="text-xs font-mono px-2 text-stone-700 tabular-nums">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(z + 0.15, 2.0))}
            title="Aumentar zoom"
            className="p-1 rounded hover:bg-stone-100 text-stone-600 transition-colors"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setZoom(1.0)}
            title="Voltar ao tamanho normal"
            className="p-1 rounded hover:bg-stone-100 text-stone-400 hover:text-stone-700 transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {renderError && (
        <div className="m-4 p-3 bg-red-50 border border-red-200 rounded-lg flex items-start gap-2.5 text-xs text-red-800">
          <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold">Erro ao renderizar a pré-visualização</p>
            <p className="text-red-700">{renderError}</p>
            <p className="text-red-700">O pacote ZIP já foi gerado e pode ser baixado normalmente.</p>
          </div>
        </div>
      )}

      <div className="p-6 bg-stone-100/50 min-h-[460px] flex items-center justify-center overflow-auto max-h-[720px] relative">
        {isRendering && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-stone-100/80 backdrop-blur-sm">
            <Loader2 className="w-8 h-8 animate-spin text-indigo-600 mb-3" />
            <p className="text-sm font-semibold text-stone-800">Desenhando a partitura...</p>
          </div>
        )}
        <div
          ref={containerRef}
          className="bg-white p-6 rounded-lg shadow-sm border border-stone-200/80 w-full max-w-4xl min-h-[400px] transition-opacity"
          style={{ opacity: isRendering ? 0.3 : 1 }}
        />
      </div>

      <div className="px-5 py-2.5 border-t border-stone-100 bg-white flex flex-wrap items-center justify-between text-xs text-stone-500 font-mono">
        <span>Pré-visualização A4 — o ZIP traz A4 e Kindle em PDF, MSCZ e MXL.</span>
        <div className="flex items-center gap-1.5 text-emerald-700">
          <CheckCircle className="w-3.5 h-3.5" />
          <span>Pronta para impressão</span>
        </div>
      </div>
    </div>
  );
};
