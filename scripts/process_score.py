#!/usr/bin/env python3
"""Processa uma partitura (MusicXML/MXL) e gera o pacote A4 + Kindle.

Uso:
    process_score.py <entrada.xml|.mxl> <modo> <pasta_saida> [nome_original]

Modos: Trompete, Trombone, Tuba, Bombardino, Apenas Notas,
       Apenas Formatação, Criar Baixos.

Saída (stdout, uma por linha, consumida pelo server.ts):
    TITLE:<título final>
    KEY:<tom/armadura detectada>
    REPORT:<avisos separados por " | ">   (pode vir vazio)
    OUT:<xml de pré-visualização (A4, movement-title, sem credits)>
    ZIP:<pacote .zip com A4 e Kindle em PDF/MSCZ/MXL + estilos .mss>

Regras de título/formatação (o bug antigo era título duplicado ou ausente):
  * O título é resolvido uma única vez, a partir do XML original
    (movement-title > work-title > credit maior da página 1 > nome do
    arquivo humanizado). Nunca vira "nome_do_arquivo.xml".
  * Nos arquivos de impressão (PDF/MSCZ/MXL) o título vai só como
    <credit> — sem work/movement-title concorrendo —, uma vez por página:
    "Título" se for 1 página, "Título (1/3)", "(2/3)"... se forem várias.
    A contagem de páginas é feita renderizando uma vez, contando as
    páginas do PDF e renderizando de novo com a paginação no título.
  * No XML de pré-visualização o título vai só como <movement-title>
    (é o que o OpenSheetMusicDisplay desenha), sem credits duplicando.
  * A4 e Kindle têm page-layout próprio e normalizado; quebras de
    sistema/página herdadas do arquivo de origem são removidas, porque
    elas foram pensadas para outro formato e bagunçavam a paginação.
  * Se o MuseScore falhar ou não gerar algum arquivo, o processo falha
    com erro claro em vez de entregar um ZIP incompleto como sucesso.
"""

import copy
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import music21
from music21 import clef as m21clef
from music21 import expressions, harmony
from music21 import key as m21key
from music21 import meter as m21meter
from music21 import note as m21note
from music21 import pitch as m21pitch
from music21 import stream as m21stream
from music21 import tempo as m21tempo

# ---------------------------------------------------------------------------
# Mapas de dedilhado (chave = MIDI da nota - 18, como nos apps originais)
# ---------------------------------------------------------------------------

MAPA_TROMPETE = {
    34: "1-2-3", 35: "1-3", 36: "2-3", 37: "1-2", 38: "1", 39: "2", 40: "0",
    41: "1-2-3", 42: "1-3", 43: "2-3", 44: "1-2", 45: "1", 46: "2", 47: "0",
    48: "2-3", 49: "1-2", 50: "1", 51: "2", 52: "0", 53: "1-2", 54: "1",
    55: "2", 56: "0", 57: "1", 58: "2", 59: "0", 60: "2-3", 61: "1-2",
    62: "1", 63: "2", 64: "0", 65: "2", 66: "1",
}

MAPA_TROMBONE = {
    23: "6", 24: "5", 25: "4", 26: "3", 27: "2", 28: "1", 29: "7", 30: "6",
    31: "5", 32: "4", 33: "3", 34: "2", 35: "1", 36: "5", 37: "4", 38: "3",
    39: "2", 40: "1", 41: "4", 42: "3", 43: "2", 44: "1", 45: "3", 46: "2",
    47: "1", 48: "3", 49: "2", 50: "3", 51: "1",
}

MAPA_TUBA = {
    10: "1-2-3", 11: "1-3", 12: "2-3", 13: "1-2", 14: "1", 15: "2", 16: "0",
    17: "1-2-3", 18: "1-3", 19: "2-3", 20: "1-2", 21: "1", 22: "2", 23: "0",
    24: "2-3", 25: "1-2", 26: "1", 27: "2", 28: "0", 29: "1-2", 30: "1",
    31: "2", 32: "0", 33: "1", 34: "2", 35: "0", 36: "2-3", 37: "1-2",
    38: "1", 39: "2", 40: "0", 41: "2", 42: "1",
}

MAPA_BOMBARDINO = {
    17: "1-2-3-4", 18: "1-3-4", 19: "2-3-4", 20: "1-2-4", 21: "1-4",
    22: "1-2-3", 23: "1-3", 24: "2-3", 25: "1-2", 26: "1", 27: "2",
    28: "0", 29: "1-2-3", 30: "1-3", 31: "2-3", 32: "1-2", 33: "1",
    34: "2", 35: "0", 36: "2-3", 37: "1-2", 38: "1", 39: "2", 40: "0",
    41: "1-2", 42: "1", 43: "2", 44: "0", 45: "1", 46: "2", 47: "0",
    48: "2-3", 49: "1-2", 50: "1", 51: "2", 52: "0", 53: "2", 54: "1",
}

MAPEAMENTOS = {
    "Trompete": MAPA_TROMPETE,
    "Trombone": MAPA_TROMBONE,
    "Tuba": MAPA_TUBA,
    "Bombardino": MAPA_BOMBARDINO,
}

MODOS_VALIDOS = [
    "Trompete", "Trombone", "Tuba", "Bombardino",
    "Apenas Notas", "Apenas Formatação", "Criar Baixos",
]

NOTAS_PT = {"C": "Dó", "D": "Ré", "E": "Mi", "F": "Fá", "G": "Sol", "A": "Lá", "B": "Si"}

FIFTHS_MAJOR = {
    0: "Dó maior", 1: "Sol maior", 2: "Ré maior", 3: "Lá maior",
    4: "Mi maior", 5: "Si maior", 6: "Fá# maior", 7: "Dó# maior",
    -1: "Fá maior", -2: "Si♭ maior", -3: "Mi♭ maior", -4: "Lá♭ maior",
    -5: "Ré♭ maior", -6: "Sol♭ maior", -7: "Dó♭ maior",
}
FIFTHS_MINOR = {
    0: "Lá menor", 1: "Mi menor", 2: "Si menor", 3: "Fá# menor",
    4: "Dó# menor", 5: "Sol# menor", 6: "Ré# menor", 7: "Lá# menor",
    -1: "Ré menor", -2: "Sol menor", -3: "Dó menor", -4: "Fá menor",
    -5: "Si♭ menor", -6: "Mi♭ menor", -7: "Lá♭ menor",
}

NOMES_NAO_TITULO = {
    "tuba", "trombone", "trompete", "bombardino", "sousafone", "melodia",
    "music21", "audiveris", "musescore", "untitled", "sem titulo",
    "sem título", "partitura", "score", "fanfarra xamego",
    # Títulos padrão que MuseScore/Audiveris gravam quando não há título.
    "partitura sem titulo", "partitura sem título", "untitled score",
    "sem titulo", "no title", "title",
}
COMPOSITORES_PLACEHOLDER = {
    "compositor / arranjador", "compositor/arranjador", "composer / arranger",
    "composer", "compositor", "arranjador", "music21", "audiveris",
}


def debug(msg):
    print(f"[PYTHON] {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Título
# ---------------------------------------------------------------------------

def _limpar_texto(txt):
    return re.sub(r"\s+", " ", (txt or "")).strip()


def humanizar_nome_arquivo(nome):
    """'Beija_Flor-Tuba_A4.xml' -> 'Beija Flor'. Último recurso de título."""
    base = Path(nome or "Partitura").name
    base = re.sub(r"\.(xml|mxl|musicxml|mscz|mscx|pdf)$", "", base, flags=re.I)
    base = re.sub(
        r"([_\-\s]+(pistos|notas|linha[_\- ]baixo|A4|KINDLE|CADERNINHO(_A5)?|FINAL|pacote[_\- ]completo))+$",
        "", base, flags=re.I,
    )
    base = re.sub(
        r"([_\-\s]+(tuba|trombone|trompete|bombardino|sousafone))+$",
        "", base, flags=re.I,
    )
    base = _limpar_texto(base.replace("_", " ").replace("-", " "))
    if not base:
        return "Partitura"
    if base == base.lower() or base == base.upper():
        base = base.title()
    return base[:120]


def _titulo_valido(txt):
    txt = _limpar_texto(txt)
    if not txt or len(txt) > 120 or re.fullmatch(r"\d+", txt):
        return ""
    if re.search(r"\.(xml|mxl|musicxml|mscz|pdf)$", txt, flags=re.I):
        return ""  # music21 inventa "<arquivo>.xml" quando não há título
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", txt.lower())
        if unicodedata.category(c) != "Mn"
    )
    if sem_acento in NOMES_NAO_TITULO or txt.lower() in NOMES_NAO_TITULO:
        return ""
    return txt


def ler_xml_original(caminho):
    """Lê o MusicXML de origem (.xml ou .mxl) como ElementTree, ou None."""
    caminho = Path(caminho)
    try:
        if caminho.suffix.lower() == ".mxl" or zipfile.is_zipfile(caminho):
            with zipfile.ZipFile(caminho) as zf:
                nome_xml = None
                if "META-INF/container.xml" in zf.namelist():
                    container = ET.fromstring(zf.read("META-INF/container.xml"))
                    for el in container.iter():
                        if el.tag.endswith("rootfile") and el.get("full-path"):
                            nome_xml = el.get("full-path")
                            break
                if not nome_xml or nome_xml not in zf.namelist():
                    candidatos = [
                        n for n in zf.namelist()
                        if n.lower().endswith((".xml", ".musicxml"))
                        and "META-INF" not in n
                    ]
                    if not candidatos:
                        return None
                    nome_xml = candidatos[0]
                return ET.fromstring(zf.read(nome_xml))
        return ET.parse(str(caminho)).getroot()
    except Exception as exc:
        debug(f"Não consegui ler o XML original p/ título: {exc}")
        return None


def extrair_titulo_e_compositor(root, nome_original):
    titulo = ""
    compositor = ""
    if root is not None:
        for tag in ("movement-title", "work-title"):
            for el in root.iter(tag):
                titulo = _titulo_valido(el.text)
                if titulo:
                    break
            if titulo:
                break
        if not titulo:
            candidatos = []
            for credit in root.iter("credit"):
                if credit.get("page") not in (None, "1"):
                    continue
                for words in credit.iter("credit-words"):
                    txt = _titulo_valido(words.text)
                    if not txt:
                        continue
                    try:
                        fonte = float(words.get("font-size") or 0)
                    except ValueError:
                        fonte = 0
                    candidatos.append((fonte, words.get("justify") or "", txt))
            candidatos.sort(key=lambda c: -c[0])
            for _fonte, justify, txt in candidatos:
                if justify != "right":
                    titulo = txt
                    break
            if not titulo and candidatos:
                titulo = candidatos[0][2]
        for creator in root.iter("creator"):
            if (creator.get("type") or "composer") == "composer":
                txt = _limpar_texto(creator.text)
                if txt and txt.lower() not in COMPOSITORES_PLACEHOLDER:
                    compositor = txt[:80]
                    break
    if not titulo:
        titulo = humanizar_nome_arquivo(nome_original)
    if compositor and compositor.lower() == titulo.lower():
        compositor = ""
    return titulo, compositor


# ---------------------------------------------------------------------------
# Layouts de página (A4 e Kindle)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Layout:
    nome: str
    largura: int
    altura: int
    scaling_mm: float
    margem_lateral: int
    margem_topo: int
    margem_base: int
    fonte_titulo: int
    fonte_subtitulo: int
    estilo_mss: str
    header_offset_y: float = 0.0


def _estilo_mss(largura_pol, altura_pol, margem_pol, topo_pol, base_pol):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<museScore version="3.01">
  <Style>
    <pageWidth>{largura_pol}</pageWidth>
    <pageHeight>{altura_pol}</pageHeight>
    <pagePrintableWidth>{largura_pol - 2 * margem_pol:.5f}</pagePrintableWidth>
    <pageEvenLeftMargin>{margem_pol}</pageEvenLeftMargin>
    <pageOddLeftMargin>{margem_pol}</pageOddLeftMargin>
    <pageEvenTopMargin>{topo_pol}</pageEvenTopMargin>
    <pageEvenBottomMargin>{base_pol}</pageEvenBottomMargin>
    <pageOddTopMargin>{topo_pol}</pageOddTopMargin>
    <pageOddBottomMargin>{base_pol}</pageOddBottomMargin>
    <staffUpperBorder>3.0</staffUpperBorder>
    <staffLowerBorder>2.0</staffLowerBorder>
    <staffDistance>4.0</staffDistance>
    <minSystemDistance>4.5</minSystemDistance>
    <maxSystemDistance>7.5</maxSystemDistance>
    <lyricsPosBelow x="0" y="2.5"/>
    <lyricsOddFontSize>9</lyricsOddFontSize>
    <lyricsEvenFontSize>9</lyricsEvenFontSize>
    <enableIndentationOnFirstSystem>0</enableIndentationOnFirstSystem>
    __CABECALHO__
    <showFooter>0</showFooter>
    <spatium>1.778</spatium>
  </Style>
</museScore>"""


def estilo_com_cabecalho(layout, titulo, paginas):
    """Estilo .mss final; com >1 página, título paginado no cabeçalho
    das páginas 2+ (a 1ª já tem o título como credit, sem duplicar)."""
    if not paginas or paginas < 2:
        cabecalho = "<showHeader>0</showHeader>"
    else:
        from xml.sax.saxutils import escape
        texto = escape(f"{titulo} ($p/{paginas})")
        cabecalho = f"""<showHeader>1</showHeader>
    <headerFirstPage>0</headerFirstPage>
    <headerOddEven>0</headerOddEven>
    <evenHeaderC>{texto}</evenHeaderC>
    <oddHeaderC>{texto}</oddHeaderC>
    <headerFontSize>{layout.fonte_titulo - 3}</headerFontSize>
    <headerFontStyle>1</headerFontStyle>
    <headerOffset x="0" y="{layout.header_offset_y}"/>"""
    return layout.estilo_mss.replace("__CABECALHO__", cabecalho)


LAYOUT_A4 = Layout(
    nome="A4", largura=1200, altura=1697, scaling_mm=7.0,
    margem_lateral=57, margem_topo=105, margem_base=57,
    fonte_titulo=20, fonte_subtitulo=11,
    estilo_mss=_estilo_mss(8.26772, 11.6929, 0.3937, 0.7283, 0.3937),
    header_offset_y=-12.0,
)
LAYOUT_KINDLE = Layout(
    nome="KINDLE", largura=1670, altura=956, scaling_mm=7.112,
    margem_lateral=28, margem_topo=78, margem_base=16,
    fonte_titulo=16, fonte_subtitulo=10,
    estilo_mss=_estilo_mss(11.6902, 6.69291, 0.19685, 0.5472, 0.1122),
)


def _credit(pagina, texto, x, y, fonte, justify, negrito=False):
    credit = ET.Element("credit", {"page": str(pagina)})
    attrs = {
        "default-x": str(int(round(x))),
        "default-y": str(int(round(y))),
        "font-size": str(fonte),
        "justify": justify,
        "valign": "top",
    }
    if negrito:
        attrs["font-weight"] = "bold"
    words = ET.SubElement(credit, "credit-words", attrs)
    words.text = texto
    return credit


def canonizar_xml(xml_base, layout, titulo, compositor, rotulo_parte,
                  paginas=None, preview=False):
    """Layout normalizado + título único (ver docstring do módulo)."""
    tree = ET.parse(str(xml_base))
    root = tree.getroot()
    if root.tag != "score-partwise":
        raise ValueError(
            f"MusicXML inesperado: raiz <{root.tag}>, esperado <score-partwise>."
        )

    for tag in ("work", "movement-number", "movement-title", "credit"):
        for el in root.findall(tag):
            root.remove(el)
    identification = root.find("identification")
    if identification is not None:
        for tag in ("creator", "rights"):
            for el in identification.findall(tag):
                identification.remove(el)

    defaults = root.find("defaults")
    if defaults is None:
        defaults = ET.Element("defaults")
        root.insert(0, defaults)
    preservados = [
        copy.deepcopy(el) for el in defaults
        if el.tag in ("appearance", "music-font", "word-font", "lyric-font")
    ]
    for el in list(defaults):
        defaults.remove(el)
    scaling = ET.SubElement(defaults, "scaling")
    ET.SubElement(scaling, "millimeters").text = str(layout.scaling_mm)
    ET.SubElement(scaling, "tenths").text = "40"
    page_layout = ET.SubElement(defaults, "page-layout")
    ET.SubElement(page_layout, "page-width").text = str(layout.largura)
    ET.SubElement(page_layout, "page-height").text = str(layout.altura)
    for tipo in ("odd", "even"):
        margins = ET.SubElement(page_layout, "page-margins", {"type": tipo})
        ET.SubElement(margins, "left-margin").text = str(layout.margem_lateral)
        ET.SubElement(margins, "right-margin").text = str(layout.margem_lateral)
        ET.SubElement(margins, "top-margin").text = str(layout.margem_topo)
        ET.SubElement(margins, "bottom-margin").text = str(layout.margem_base)
    for el in preservados:
        defaults.append(el)

    part_list = root.find("part-list")
    if part_list is not None:
        score_parts = part_list.findall("score-part")
        if len(score_parts) == 1 and rotulo_parte:
            for score_part in score_parts:
                for tag in ("part-abbreviation", "part-name-display",
                            "part-abbreviation-display"):
                    for el in score_part.findall(tag):
                        score_part.remove(el)
                part_name = score_part.find("part-name")
                if part_name is None:
                    part_name = ET.Element("part-name")
                    score_part.insert(0, part_name)
                part_name.text = rotulo_parte
                for inst_name in score_part.iter("instrument-name"):
                    inst_name.text = rotulo_parte

    titulo_norm = titulo.lower()
    for part in root.findall("part"):
        for measure in part.findall("measure"):
            for print_el in measure.findall("print"):
                for attr in ("new-page", "new-system"):
                    print_el.attrib.pop(attr, None)
                for tag in ("page-layout", "system-layout", "staff-layout"):
                    for el in print_el.findall(tag):
                        print_el.remove(el)
                if len(print_el) == 0 and not print_el.attrib:
                    measure.remove(print_el)
            for direction in measure.findall("direction"):
                textos = [_limpar_texto(w.text).lower() for w in direction.iter("words")]
                if textos and all(t == titulo_norm for t in textos):
                    measure.remove(direction)

    indice_defaults = list(root).index(defaults)
    if preview:
        movement = ET.Element("movement-title")
        movement.text = titulo
        root.insert(indice_defaults, movement)
    else:
        total = paginas or 1
        y_titulo = layout.altura - 34
        credits = []
        for pagina in range(1, total + 1):
            texto = titulo if total == 1 else f"{titulo} ({pagina}/{total})"
            fonte = layout.fonte_titulo if pagina == 1 else layout.fonte_titulo - 3
            credits.append(_credit(
                pagina, texto, layout.largura / 2, y_titulo, fonte,
                "center", negrito=True,
            ))
        y_sub = y_titulo - layout.fonte_titulo - 14
        if rotulo_parte and rotulo_parte.lower() != titulo_norm:
            credits.append(_credit(
                1, rotulo_parte, layout.margem_lateral, y_sub,
                layout.fonte_subtitulo, "left",
            ))
        if compositor:
            credits.append(_credit(
                1, compositor, layout.largura - layout.margem_lateral, y_sub,
                layout.fonte_subtitulo, "right",
            ))
        for i, credit in enumerate(credits):
            root.insert(indice_defaults + 1 + i, credit)
    return tree


def escrever_xml(tree, caminho):
    tree.write(str(caminho), encoding="utf-8", xml_declaration=True)
    return Path(caminho)


# ---------------------------------------------------------------------------
# Anotações (nome da nota + dedilhado)
# ---------------------------------------------------------------------------

def obter_nome_pt(pitch):
    nome = NOTAS_PT.get(pitch.step, pitch.step)
    acc = pitch.accidental
    if acc is not None:
        nome += {1: "#", -1: "b", 2: "##", -2: "bb"}.get(int(acc.alter), "")
    return nome


def detectar_tom(score):
    for el in score.recurse().getElementsByClass(m21key.KeySignature):
        fifths = el.sharps
        mode = getattr(el, "mode", None)
        if mode == "major":
            return FIFTHS_MAJOR.get(fifths, f"{fifths} acidentes")
        if mode == "minor":
            return FIFTHS_MINOR.get(fifths, f"{fifths} acidentes")
        maior, menor = FIFTHS_MAJOR.get(fifths), FIFTHS_MINOR.get(fifths)
        if maior and menor:
            return f"{maior} / {menor} (modo não identificado)"
        return f"{fifths} acidentes"
    return "Sem armadura identificada"


def aplicar_anotacoes(score, modo):
    if modo == "Apenas Formatação":
        return
    mapa = MAPEAMENTOS.get("Tuba" if modo == "Criar Baixos" else modo)
    for nota in score.recurse().notes:
        if getattr(nota.duration, "isGrace", False):
            continue
        if nota.isChord:
            if not nota.pitches:
                continue
            pitch = min(nota.pitches, key=lambda p: p.midi)
        else:
            pitch = nota.pitch
        nota.lyrics = []
        nota.addLyric(obter_nome_pt(pitch), lyricNumber=1)
        if mapa:
            dedilhado = mapa.get(pitch.midi - 18)
            if dedilhado:
                nota.addLyric(dedilhado, lyricNumber=2)


def transpor_sol_para_fa_se_preciso(score, modo):
    """Bombardino/Trombone em clave de Sol (Si♭): -M9 p/ clave de Fá.

    Só parte única com todas as claves de Sol — numa grade com piano,
    transpor a partitura inteira seria um desastre.
    """
    if modo not in ("Bombardino", "Trombone") or len(score.parts) != 1:
        return False
    claves = list(score.recurse().getElementsByClass(m21clef.Clef))
    if not claves or not all(c.sign == "G" for c in claves):
        return False
    score.transpose("-M9", inPlace=True)
    for clave in claves:
        if clave.activeSite is not None:
            clave.activeSite.replace(clave, m21clef.BassClef())
    return True


# ---------------------------------------------------------------------------
# Criar Baixos
# ---------------------------------------------------------------------------
# O gerar_baixo antigo (partiturasV2) nunca funcionou direito porque:
#   * lia só a 1ª parte e só a 1ª cifra de cada compasso;
#   * gerava UMA nota longa por compasso, sem condução tônica/quinta;
#   * ignorava o baixo da cifra invertida (F/A virava F);
#   * cifras como texto (comum no Audiveris) não eram lidas, e o
#     fallback era a 1ª nota da melodia segurada o compasso inteiro;
#   * repetições, seções, mudanças de fórmula/armadura e anacruse
#     eram perdidas; a oitava era fixa ("2") para qualquer raiz.

@dataclass
class EventoAcorde:
    compasso: int
    offset: float
    raiz: str
    baixo: str = ""
    kind: str = "major"
    sufixo: str = ""
    fonte: str = "cifra"
    transposicao: object = None

    @property
    def figura(self):
        disp = lambda nome: nome.replace("-", "b")
        fig = disp(self.raiz) + self.sufixo
        if self.baixo and self.baixo != self.raiz:
            fig += "/" + disp(self.baixo)
        return fig

    @property
    def raiz_do_baixo(self):
        return self.baixo or self.raiz


_RE_CIFRA = re.compile(
    r"^([A-G])(#|b|♯|♭)?"
    r"((?:maj|min|dim|aug|sus[24]?|add\d+|m(?!aj)|ø|°|\+|\d+|b5|#5|b9|#9|#11|b13|\([^)]*\))*)"
    r"(?:/([A-G])(#|b|♯|♭)?)?$"
)


def _nome_music21(letra, acidente):
    return letra + {"#": "#", "♯": "#", "b": "-", "♭": "-"}.get(acidente or "", "")


def _kind_do_sufixo(sufixo):
    s = sufixo.lower()
    if "ø" in s or "m7b5" in s:
        return "half-diminished"
    if s.startswith("dim") or s.startswith("°"):
        return "diminished-seventh" if "7" in s else "diminished"
    if s.startswith("aug") or s.startswith("+"):
        return "augmented"
    if s.startswith("maj"):
        return "major-seventh" if "7" in s else "major"
    if s.startswith("m") or s.startswith("min"):
        return "minor-seventh" if "7" in s else "minor"
    if re.search(r"(^|\D)(7|9|11|13)(\D|$)", s):
        return "dominant"
    if s.startswith("sus"):
        return "suspended-fourth" if "4" in s or s == "sus" else "suspended-second"
    return "major"


def parse_cifra_texto(texto):
    texto = _limpar_texto(texto).replace(" ", "")
    m = _RE_CIFRA.match(texto)
    if not m:
        return None
    letra, acidente, sufixo, baixo_letra, baixo_acidente = m.groups()
    sufixo = (sufixo or "").replace("♭", "b").replace("♯", "#")
    return EventoAcorde(
        compasso=0, offset=0.0,
        raiz=_nome_music21(letra, acidente),
        baixo=_nome_music21(baixo_letra, baixo_acidente) if baixo_letra else "",
        kind=_kind_do_sufixo(sufixo), sufixo=sufixo, fonte="texto",
    )


def _transposicao_da_parte(parte):
    try:
        instrumento = parte.getInstrument(returnDefault=False)
    except Exception:
        instrumento = None
    if instrumento is not None and getattr(instrumento, "transposition", None):
        return instrumento.transposition
    return None


def _coletar_eventos(score):
    eventos, textos_fracos = [], []
    for parte in score.parts:
        transposicao = _transposicao_da_parte(parte)
        compassos = list(parte.getElementsByClass(m21stream.Measure))
        for indice, compasso in enumerate(compassos):
            for el in compasso.recurse():
                if isinstance(el, harmony.ChordSymbol):
                    try:
                        raiz = el.root().name
                        baixo = el.bass().name if el.bass() else ""
                    except Exception:
                        continue
                    kind = getattr(el, "chordKind", "") or "major"
                    kind = {
                        "dominant-seventh": "dominant",
                        "half-diminished-seventh": "half-diminished",
                    }.get(kind, kind)
                    sufixo = getattr(el, "chordKindStr", "") or ""
                    sufixo = sufixo.replace(" add b7", "7").replace(" ", "")
                    if kind == "major" and sufixo == "maj":
                        sufixo = ""
                    eventos.append(EventoAcorde(
                        compasso=indice, offset=float(el.offset),
                        raiz=raiz, baixo=baixo, kind=kind, sufixo=sufixo,
                        fonte="cifra", transposicao=transposicao,
                    ))
                elif isinstance(el, expressions.TextExpression):
                    evento = parse_cifra_texto(el.content or "")
                    if evento is None:
                        continue
                    evento.compasso = indice
                    evento.offset = float(el.offset)
                    evento.transposicao = transposicao
                    forte = bool(evento.sufixo or evento.baixo
                                 or "-" in evento.raiz or "#" in evento.raiz)
                    (eventos if forte else textos_fracos).append(evento)
    if not eventos and len(textos_fracos) >= 6:
        eventos = textos_fracos

    for evento in eventos:
        if evento.transposicao is not None:
            for campo in ("raiz", "baixo"):
                nome = getattr(evento, campo)
                if nome:
                    transposto = m21pitch.Pitch(
                        nome + "3"
                    ).transpose(evento.transposicao)
                    setattr(evento, campo, transposto.name)
    eventos.sort(key=lambda e: (
        e.compasso, e.offset,
        0 if e.fonte == "cifra" else 1,
        1 if e.transposicao is not None else 0,
    ))
    unicos, conflitos, vistos = [], 0, {}
    for evento in eventos:
        chave = (evento.compasso, round(evento.offset, 3))
        if chave in vistos:
            if vistos[chave].raiz != evento.raiz:
                conflitos += 1
            continue
        vistos[chave] = evento
        unicos.append(evento)
    return unicos, conflitos


def _parte_estrutura_e_melodia(score):
    melhor_estrutura = melhor_melodia = None
    max_compassos = max_notas = -1
    for parte in score.parts:
        compassos = list(parte.getElementsByClass(m21stream.Measure))
        notas = sum(1 for n in parte.recurse().notes if not n.isChord or n.pitches)
        nome = (parte.partName or "").lower()
        bonus = 1 if any(k in nome for k in ("tuba", "sousafone", "baixo")) else 0
        if len(compassos) * 2 + bonus > max_compassos:
            max_compassos, melhor_estrutura = len(compassos) * 2 + bonus, parte
        if notas * 2 + bonus > max_notas:
            max_notas, melhor_melodia = notas * 2 + bonus, parte
    return melhor_estrutura, melhor_melodia


def _duracao_compasso(compasso):
    bar = float(compasso.barDuration.quarterLength)
    padding = float(getattr(compasso, "paddingLeft", 0) or 0)
    if padding > 0:
        return max(bar - padding, 0.25)
    fim = compasso.highestTime
    if fim and fim < bar and compasso.number in (0, 1):
        return max(float(fim), 0.25)
    return bar


_LETRAS = "CDEFGAB"
_PC_LETRA = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _pitch_grave(nome):
    pitch = m21pitch.Pitch(nome + "2")
    while pitch.midi < 33:
        pitch.octave += 1
    while pitch.midi > 44:
        pitch.octave -= 1
    return pitch


def _quinta(raiz_pitch, kind):
    semis = 7
    if kind.startswith(("diminished", "half-diminished")):
        semis = 6
    elif kind.startswith("augmented"):
        semis = 8
    idx = _LETRAS.index(raiz_pitch.step)
    letra = _LETRAS[(idx + 4) % 7]
    oitava = raiz_pitch.octave + (1 if idx + 4 >= 7 else 0)
    alter = (raiz_pitch.midi + semis) - (12 * (oitava + 1) + _PC_LETRA[letra])
    quinta = m21pitch.Pitch(step=letra, octave=oitava)
    if alter:
        quinta.accidental = m21pitch.Accidental(alter)
    return quinta


def _notas_conducao(evento, duracao, formula, posicao_no_compasso):
    raiz = _pitch_grave(evento.raiz_do_baixo)
    quinta = _quinta(raiz, evento.kind)
    raiz8 = copy.deepcopy(raiz)
    raiz8.octave += 1
    numerador, denominador = formula
    unidade = (Fraction(1, 2)
               if (numerador, denominador) in ((2, 4), (6, 8), (3, 8))
               else Fraction(1, 1))
    restante = Fraction(duracao).limit_denominator(32)
    notas, passo = [], 0
    while restante > 0:
        dur = min(unidade, restante)
        if restante - dur and restante - dur < unidade / 2:
            dur = restante
        if (numerador, denominador) in ((4, 4), (2, 2)) and unidade == 1 and passo:
            indice = int(posicao_no_compasso + passo) % 4
            pitch = [raiz, quinta, raiz8, quinta][indice]
        else:
            pitch = raiz if passo % 2 == 0 else quinta
        notas.append(m21note.Note(copy.deepcopy(pitch), quarterLength=float(dur)))
        restante -= dur
        passo += 1
    return notas


def _inferir_acorde(compasso_melodia, fifths, transposicao):
    pesos, primeira, ultima = {}, None, None
    if compasso_melodia is not None:
        for nota in compasso_melodia.recurse().notes:
            pitches = nota.pitches if nota.isChord else [nota.pitch]
            dur = float(nota.quarterLength) or 0.25
            for pitch in pitches:
                p = pitch.transpose(transposicao) if transposicao else pitch
                pesos[p.pitchClass] = pesos.get(p.pitchClass, 0) + dur
                if primeira is None:
                    primeira = p.pitchClass
                ultima = p.pitchClass
    if not pesos:
        return None
    melhor, melhor_pontos = None, -1
    for raiz_pc in range(12):
        for menor in (False, True):
            triade = {raiz_pc, (raiz_pc + (3 if menor else 4)) % 12, (raiz_pc + 7) % 12}
            pontos = sum(pesos.get(pc, 0) for pc in triade)
            pontos -= 0.5 * sum(p for pc, p in pesos.items() if pc not in triade)
            if primeira == raiz_pc:
                pontos += 0.5
            if ultima == raiz_pc:
                pontos += 0.25
            if pontos > melhor_pontos:
                melhor, melhor_pontos = (raiz_pc, menor), pontos
    raiz_pc, menor = melhor
    nomes_bemol = ["C", "D-", "D", "E-", "E", "F", "G-", "G", "A-", "A", "B-", "B"]
    nomes_sust = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    nome = (nomes_bemol if fifths < 0 else nomes_sust)[raiz_pc]
    return EventoAcorde(
        compasso=0, offset=0.0, raiz=nome,
        kind="minor" if menor else "major",
        sufixo="m" if menor else "", fonte="melodia",
    )


def criar_baixos(score):
    """Parte de tuba (baixo de condução). Retorna (score, relatorio)."""
    if not score.parts:
        raise ValueError("A partitura não tem nenhuma parte para gerar o baixo.")
    parte_estrutura, parte_melodia = _parte_estrutura_e_melodia(score)
    compassos_estrutura = list(parte_estrutura.getElementsByClass(m21stream.Measure))
    if not compassos_estrutura:
        raise ValueError("Não encontrei compassos na partitura para gerar o baixo.")
    compassos_melodia = (
        list(parte_melodia.getElementsByClass(m21stream.Measure))
        if parte_melodia is not None else []
    )
    transposicao_melodia = _transposicao_da_parte(parte_melodia) if parte_melodia else None

    eventos, conflitos = _coletar_eventos(score)
    eventos_por_compasso = {}
    for evento in eventos:
        eventos_por_compasso.setdefault(evento.compasso, []).append(evento)

    relatorio = []
    if conflitos:
        relatorio.append(f"{conflitos} cifra(s) conflitante(s) na mesma posição foram ignoradas")
    if not eventos:
        relatorio.append(
            "nenhuma cifra encontrada: harmonia estimada pela melodia, conferir no ensaio"
        )

    novo = m21stream.Score()
    if score.metadata is not None:
        novo.metadata = copy.deepcopy(score.metadata)
    parte = m21stream.Part()
    parte.partName = "Tuba"
    parte.partAbbreviation = "Tba."
    try:
        from music21 import instrument as m21instrument
        parte.insert(0, m21instrument.Tuba())
    except Exception:
        pass

    acorde_atual = None
    formula = (2, 4)
    fifths_atual = 0
    modo_atual = None
    armadura_aplicada = formula_aplicada = None
    compassos_inferidos = compassos_pausa = 0
    ultima_figura = None

    for indice, compasso_orig in enumerate(compassos_estrutura):
        compasso = m21stream.Measure(number=compasso_orig.number)
        duracao = _duracao_compasso(compasso_orig)

        for el in compasso_orig.recurse():
            if isinstance(el, m21meter.TimeSignature):
                formula = (el.numerator, el.denominator)
            elif isinstance(el, m21key.KeySignature):
                fifths_atual = el.sharps
                modo_atual = getattr(el, "mode", None)
        if indice == 0:
            compasso.append(m21clef.BassClef())
        if formula != formula_aplicada:
            compasso.append(m21meter.TimeSignature(f"{formula[0]}/{formula[1]}"))
            formula_aplicada = formula
        if (fifths_atual, modo_atual) != armadura_aplicada:
            if modo_atual in ("major", "minor"):
                tonica = m21key.KeySignature(fifths_atual).asKey(modo_atual).tonic
                compasso.append(m21key.Key(tonica, modo_atual))
            else:
                compasso.append(m21key.KeySignature(fifths_atual))
            armadura_aplicada = (fifths_atual, modo_atual)

        for el in compasso_orig.recurse():
            if isinstance(el, (expressions.RehearsalMark, m21tempo.MetronomeMark)):
                compasso.insert(float(el.offset), copy.deepcopy(el))
            elif isinstance(el, expressions.TextExpression):
                if parse_cifra_texto(el.content or "") is None:
                    compasso.insert(float(el.offset), copy.deepcopy(el))
        if compasso_orig.leftBarline is not None:
            compasso.leftBarline = copy.deepcopy(compasso_orig.leftBarline)
        if compasso_orig.rightBarline is not None:
            compasso.rightBarline = copy.deepcopy(compasso_orig.rightBarline)

        eventos_compasso = sorted(
            eventos_por_compasso.get(indice, []), key=lambda e: e.offset
        )
        cortes = sorted({0.0, duracao} | {
            e.offset for e in eventos_compasso if 0 < e.offset < duracao
        })

        tem_nota = False
        for inicio, fim in zip(cortes, cortes[1:]):
            for evento in eventos_compasso:
                if abs(evento.offset - inicio) < 1e-6 or (inicio == 0 and evento.offset <= 0):
                    acorde_atual = evento
            trecho = fim - inicio
            if trecho <= 0:
                continue
            if acorde_atual is None:
                melodia = compassos_melodia[indice] if indice < len(compassos_melodia) else None
                inferido = _inferir_acorde(melodia, fifths_atual, transposicao_melodia)
                if inferido is None:
                    compasso.insert(inicio, m21note.Rest(quarterLength=trecho))
                    compassos_pausa += 1
                    continue
                acorde_atual = inferido
                compassos_inferidos += 1

            if acorde_atual.figura != ultima_figura:
                simbolo = harmony.ChordSymbol(
                    root=m21pitch.Pitch(acorde_atual.raiz + "3"),
                    bass=(m21pitch.Pitch(acorde_atual.baixo + "3")
                          if acorde_atual.baixo else None),
                    kind=acorde_atual.kind, kindStr=acorde_atual.sufixo,
                )
                compasso.insert(inicio, simbolo)
                ultima_figura = acorde_atual.figura

            posicao = inicio
            for nota in _notas_conducao(acorde_atual, trecho, formula, inicio):
                compasso.insert(posicao, nota)
                posicao += float(nota.quarterLength)
                tem_nota = True

        if not tem_nota and not list(compasso.notesAndRests):
            compasso.append(m21note.Rest(quarterLength=duracao))
        parte.append(compasso)

    if compassos_inferidos and eventos:
        relatorio.append(
            f"{compassos_inferidos} compasso(s) sem cifra tiveram a harmonia "
            "estimada pela melodia"
        )
    if compassos_pausa:
        relatorio.append(f"{compassos_pausa} compasso(s) de pausa (sem cifra nem melodia)")

    novo.insert(0, parte)
    return novo, relatorio


# ---------------------------------------------------------------------------
# Renderização (MuseScore) com paginação no título
# ---------------------------------------------------------------------------

def _musescore_bin():
    for nome in ("musescore3", "mscore3", "musescore", "mscore"):
        caminho = shutil.which(nome)
        if caminho:
            return caminho
    return None


def _rodar_musescore(cmd, timeout=180):
    if shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a"] + cmd
    return subprocess.run(
        cmd, capture_output=True, text=True, errors="replace", timeout=timeout,
    )


def contar_paginas_pdf(caminho):
    try:
        from pypdf import PdfReader
        return len(PdfReader(str(caminho)).pages)
    except ImportError:
        dados = Path(caminho).read_bytes()
        return max(len(re.findall(rb"/Type\s*/Page[^s]", dados)), 1)


def renderizar_formato(xml_base, layout, pasta_saida, base_name,
                       titulo, compositor, rotulo_parte, musescore_bin):
    estilo = pasta_saida / f"{base_name}_{layout.nome}.mss"
    estilo.write_text(estilo_com_cabecalho(layout, titulo, None), encoding="utf-8")
    xml_final = pasta_saida / f"{base_name}_{layout.nome}.xml"
    pdf = pasta_saida / f"{base_name}_{layout.nome}.pdf"
    mscz = pasta_saida / f"{base_name}_{layout.nome}.mscz"
    mxl = pasta_saida / f"{base_name}_{layout.nome}.mxl"

    def renderizar(xml, destino):
        resultado = _rodar_musescore(
            [musescore_bin, str(xml), "-S", str(estilo), "-o", str(destino)]
        )
        if (resultado.returncode != 0 or not destino.exists()
                or destino.stat().st_size == 0):
            detalhe = (resultado.stderr or resultado.stdout or "").strip()[-800:]
            raise RuntimeError(
                f"MuseScore falhou ao gerar {destino.name}: {detalhe or 'sem saída'}"
            )

    paginas = None
    for _tentativa in range(3):
        estilo.write_text(
            estilo_com_cabecalho(layout, titulo, paginas), encoding="utf-8",
        )
        escrever_xml(
            canonizar_xml(xml_base, layout, titulo, compositor,
                          rotulo_parte, paginas=paginas),
            xml_final,
        )
        renderizar(xml_final, pdf)
        contadas = contar_paginas_pdf(pdf)
        if paginas is None and contadas == 1:
            break
        if paginas == contadas:
            break
        paginas = contadas
    else:
        debug(f"{layout.nome}: paginação não estabilizou, usando última renderização")

    renderizar(xml_final, mscz)
    renderizar(xml_final, mxl)
    total_paginas = contar_paginas_pdf(pdf)
    if total_paginas > 1:
        _injetar_titulo_paginas_seguintes(mxl, layout, titulo, total_paginas)
    return {"pdf": pdf, "mscz": mscz, "mxl": mxl, "mss": estilo,
            "xml": xml_final, "paginas": contar_paginas_pdf(pdf)}


def _injetar_titulo_paginas_seguintes(mxl_path, layout, titulo, paginas):
    """O MuseScore 3 não exporta o cabeçalho para o MXL; sem isto, o
    MXL aberto em outro programa fica sem título da página 2 em diante.
    Injeta os <credit page="i"> que faltam no XML dentro do .mxl."""
    with zipfile.ZipFile(mxl_path) as zf:
        entradas = {nome: zf.read(nome) for nome in zf.namelist()}
    nome_xml = next(
        (n for n in entradas if n.lower().endswith((".xml", ".musicxml"))
         and "META-INF" not in n),
        None,
    )
    if not nome_xml:
        return
    root = ET.fromstring(entradas[nome_xml])
    part_list = root.find("part-list")
    if part_list is None:
        return
    indice = list(root).index(part_list)
    y_titulo = layout.altura - 34
    for pagina in range(2, paginas + 1):
        root.insert(indice, _credit(
            pagina, f"{titulo} ({pagina}/{paginas})",
            layout.largura / 2, y_titulo, layout.fonte_titulo - 3,
            "center", negrito=True,
        ))
        indice += 1
    entradas[nome_xml] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(mxl_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, dados in entradas.items():
            zf.writestr(nome, dados)


# ---------------------------------------------------------------------------
# Pipeline principal
# ---------------------------------------------------------------------------

def processar(xml_input, modo, pasta_saida, nome_original=""):
    if modo not in MODOS_VALIDOS:
        raise ValueError(f"Modo inválido: {modo!r}. Opções: {', '.join(MODOS_VALIDOS)}")
    xml_input = Path(xml_input)
    pasta_saida = Path(pasta_saida)
    pasta_saida.mkdir(parents=True, exist_ok=True)
    base_name = re.sub(r"\.(xml|mxl|musicxml)$", "", xml_input.name, flags=re.I)

    titulo, compositor = extrair_titulo_e_compositor(
        ler_xml_original(xml_input), nome_original or xml_input.name,
    )

    score = music21.converter.parse(str(xml_input))
    relatorio = []
    if modo == "Criar Baixos":
        score, relatorio = criar_baixos(score)
        rotulo_parte = "Tuba"
    else:
        transpor_sol_para_fa_se_preciso(score, modo)
        if modo in MAPEAMENTOS:
            rotulo_parte = modo
        elif len(score.parts) == 1 and score.parts[0].partName:
            rotulo_parte = _limpar_texto(score.parts[0].partName)
            if rotulo_parte.lower() == titulo.lower():
                rotulo_parte = ""
        else:
            rotulo_parte = ""

    aplicar_anotacoes(score, modo)
    tom = detectar_tom(score)

    xml_base = pasta_saida / f"{base_name}_base.xml"
    score.write("musicxml", fp=str(xml_base))

    musescore_bin = _musescore_bin()
    if not musescore_bin:
        raise RuntimeError(
            "MuseScore não encontrado no servidor (musescore3). "
            "Verifique a instalação da imagem Docker."
        )

    resultados = {}
    for layout in (LAYOUT_A4, LAYOUT_KINDLE):
        resultados[layout.nome] = renderizar_formato(
            xml_base, layout, pasta_saida, base_name,
            titulo, compositor, rotulo_parte, musescore_bin,
        )
        debug(f"{layout.nome}: {resultados[layout.nome]['paginas']} página(s)")

    xml_preview = pasta_saida / f"{base_name}_preview.xml"
    escrever_xml(
        canonizar_xml(xml_base, LAYOUT_A4, titulo, compositor,
                      rotulo_parte, preview=True),
        xml_preview,
    )

    zip_path = pasta_saida / f"{base_name}_pacote_completo.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        for layout in (LAYOUT_A4, LAYOUT_KINDLE):
            for chave in ("pdf", "mscz", "mxl", "mss"):
                arquivo = resultados[layout.nome][chave]
                zipf.write(arquivo, arcname=arquivo.name)

    for intermediario in [xml_base] + [r["xml"] for r in resultados.values()]:
        intermediario.unlink(missing_ok=True)

    return {
        "titulo": titulo, "tom": tom, "relatorio": relatorio,
        "preview_xml": xml_preview, "zip": zip_path,
        "paginas": {k: v["paginas"] for k, v in resultados.items()},
    }


def main(argv):
    if len(argv) < 4:
        debug("Uso: process_score.py <entrada.xml|.mxl> <modo> <pasta_saida> [nome_original]")
        return 2
    try:
        resultado = processar(argv[1], argv[2], argv[3],
                              argv[4] if len(argv) > 4 else "")
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    print(f"TITLE:{resultado['titulo']}")
    print(f"KEY:{resultado['tom']}")
    print(f"REPORT:{' | '.join(resultado['relatorio'])}")
    print(f"OUT:{resultado['preview_xml']}")
    print(f"ZIP:{resultado['zip']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
