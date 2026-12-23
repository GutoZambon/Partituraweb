import JSZip from 'jszip';

/**
 * Extrai o MusicXML de um .mxl (zip) no navegador, para não mandar o
 * arquivo binário inteiro ao servidor. Lança erro claro se o .mxl não
 * tiver um XML de partitura dentro.
 */
export async function extractMusicXml(buffer: ArrayBuffer): Promise<string> {
  let zip: JSZip;
  try {
    zip = await JSZip.loadAsync(buffer);
  } catch {
    throw new Error('O arquivo .mxl não é um zip válido.');
  }

  const container = zip.file('META-INF/container.xml');
  if (container) {
    const containerText = await container.async('text');
    const match = containerText.match(/full-path="([^"]+)"/);
    if (match?.[1] && zip.file(match[1])) {
      return zip.file(match[1])!.async('text');
    }
  }

  for (const [name, file] of Object.entries(zip.files)) {
    if (!file.dir && /\.(xml|musicxml)$/i.test(name) && !name.includes('META-INF')) {
      return file.async('text');
    }
  }
  throw new Error('Não encontrei o MusicXML dentro do arquivo .mxl.');
}
