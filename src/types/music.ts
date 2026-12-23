export type InstrumentType =
  | 'Trompete'
  | 'Trombone'
  | 'Tuba'
  | 'Bombardino'
  | 'Apenas Notas'
  | 'Apenas Formatação'
  | 'Criar Baixos';

export const INSTRUMENTOS: InstrumentType[] = [
  'Trompete',
  'Trombone',
  'Tuba',
  'Bombardino',
  'Apenas Notas',
  'Apenas Formatação',
  'Criar Baixos',
];

export interface ScoreItem {
  id: string;
  fileName: string;
  instrument: InstrumentType;
  /** MusicXML de pré-visualização (título como movement-title, sem credits). */
  xmlContent: string;
  title?: string;
  detectedKey?: string;
  /** Avisos do processamento (ex.: harmonia estimada no Criar Baixos). */
  report?: string[];
  zipBase64?: string;
  zipFileName?: string;
}
