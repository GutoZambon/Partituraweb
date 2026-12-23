#!/usr/bin/env python3
"""Testes do process_score.py. Rodar: python3 -m unittest discover -s scripts -v

Os testes de renderização só rodam se houver MuseScore instalado;
os demais cobrem título, layout e o Criar Baixos sem depender dele.
"""

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import process_score as ps  # noqa: E402
import music21  # noqa: E402


def xml_partitura(head="", corpo=None, parte="Tuba"):
    corpo = corpo or """
    <measure number="1">
      <attributes><divisions>1</divisions>
        <key><fifths>-1</fifths><mode>major</mode></key>
        <time><beats>2</beats><beat-type>4</beat-type></time>
        <clef><sign>F</sign><line>4</line></clef></attributes>
      <note><pitch><step>F</step><octave>2</octave></pitch>
        <duration>1</duration><type>quarter</type></note>
      <note><pitch><step>C</step><octave>3</octave></pitch>
        <duration>1</duration><type>quarter</type></note>
    </measure>"""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">{head}
<part-list><score-part id="P1"><part-name>{parte}</part-name></score-part></part-list>
<part id="P1">{corpo}</part></score-partwise>"""


class TestTitulo(unittest.TestCase):
    def titulo(self, head, nome="arquivo.xml"):
        root = ET.fromstring(xml_partitura(head))
        return ps.extrair_titulo_e_compositor(root, nome)

    def test_duplicado_vira_um_so(self):
        head = """<work><work-title>Beija Flor</work-title></work>
        <movement-title>Beija Flor</movement-title>
        <credit page="1"><credit-words font-size="24" justify="center">Beija Flor</credit-words></credit>
        <credit page="1"><credit-words>Tuba</credit-words></credit>"""
        self.assertEqual(self.titulo(head)[0], "Beija Flor")

    def test_sem_titulo_usa_nome_humanizado(self):
        titulo, _ = self.titulo("", "Beija_Flor-Tuba.xml")
        self.assertEqual(titulo, "Beija Flor")

    def test_so_credit(self):
        head = """<credit page="1"><credit-words font-size="20" justify="center">Maracatu Aroeira</credit-words></credit>"""
        self.assertEqual(self.titulo(head, "x.xml")[0], "Maracatu Aroeira")

    def test_credit_instrumento_nao_e_titulo(self):
        head = """<credit page="1"><credit-words font-size="20">Tuba</credit-words></credit>"""
        self.assertEqual(self.titulo(head, "Flor_do_Reggae.pdf")[0], "Flor do Reggae")

    def test_titulo_padrao_musescore4_ignorado(self):
        head = '<work><work-title>Partitura sem título</work-title></work>'
        titulo, _ = self.titulo(head, "Bixinho Xamego.mscz")
        self.assertEqual(titulo, "Bixinho Xamego")

    def test_compositor_music21_ignorado(self):
        head = """<identification><creator type="composer">Music21</creator></identification>"""
        self.assertEqual(self.titulo(head)[1], "")


class TestCanonizar(unittest.TestCase):
    def canonizar(self, head="", paginas=None, preview=False, layout=ps.LAYOUT_A4):
        with tempfile.TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "in.xml"
            entrada.write_text(xml_partitura(head))
            score = music21.converter.parse(str(entrada))
            base = Path(tmp) / "base.xml"
            score.write("musicxml", fp=str(base))
            tree = ps.canonizar_xml(
                base, layout, "Beija Flor", "", "Tuba",
                paginas=paginas, preview=preview,
            )
            return tree.getroot()

    def test_impressao_titulo_unico_sem_movement(self):
        head = """<work><work-title>Beija Flor</work-title></work>
        <movement-title>Beija Flor</movement-title>
        <credit page="1"><credit-words>Beija Flor</credit-words></credit>"""
        root = self.canonizar(head)
        self.assertEqual(root.findall("movement-title"), [])
        self.assertEqual(root.findall("work"), [])
        credits = [c.find("credit-words").text for c in root.findall("credit")]
        self.assertEqual(credits.count("Beija Flor"), 1)

    def test_paginacao_no_titulo(self):
        root = self.canonizar(paginas=3)
        titulos = [
            c.find("credit-words").text for c in root.findall("credit")
            if "Beija Flor" in (c.find("credit-words").text or "")
        ]
        self.assertEqual(
            titulos,
            ["Beija Flor (1/3)", "Beija Flor (2/3)", "Beija Flor (3/3)"],
        )
        paginas = [c.get("page") for c in root.findall("credit")
                   if "Beija Flor" in (c.find("credit-words").text or "")]
        self.assertEqual(paginas, ["1", "2", "3"])

    def test_preview_so_movement_title(self):
        root = self.canonizar(preview=True)
        self.assertEqual(root.find("movement-title").text, "Beija Flor")
        self.assertEqual(root.findall("credit"), [])

    def test_layout_a4_e_kindle(self):
        for layout, largura, altura in ((ps.LAYOUT_A4, "1200", "1697"),
                                        (ps.LAYOUT_KINDLE, "1670", "956")):
            root = self.canonizar(layout=layout)
            page_layout = root.find("defaults/page-layout")
            self.assertEqual(page_layout.find("page-width").text, largura)
            self.assertEqual(page_layout.find("page-height").text, altura)

    def test_quebras_herdadas_removidas(self):
        corpo = """
        <measure number="1">
          <print new-page="yes" new-system="yes">
            <system-layout><system-margins>
              <left-margin>0</left-margin><right-margin>0</right-margin>
            </system-margins></system-layout>
          </print>
          <attributes><divisions>1</divisions>
            <time><beats>2</beats><beat-type>4</beat-type></time>
            <clef><sign>F</sign><line>4</line></clef></attributes>
          <note><pitch><step>F</step><octave>2</octave></pitch>
            <duration>2</duration><type>half</type></note>
        </measure>"""
        with tempfile.TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "in.xml"
            entrada.write_text(xml_partitura(corpo=corpo))
            score = music21.converter.parse(str(entrada))
            base = Path(tmp) / "base.xml"
            score.write("musicxml", fp=str(base))
            root = ps.canonizar_xml(base, ps.LAYOUT_KINDLE, "X", "", "Tuba").getroot()
            for print_el in root.iter("print"):
                self.assertNotIn("new-page", print_el.attrib)
                self.assertNotIn("new-system", print_el.attrib)


# Melodia 2/4 com cifras: mudança no meio do compasso, inversão,
# meio-diminuto, repetição e seção.
XML_BAIXOS = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
<work><work-title>Teste Baixo</work-title></work>
<part-list><score-part id="P1"><part-name>Melodia</part-name></score-part></part-list>
<part id="P1">
<measure number="1">
  <attributes><divisions>1</divisions>
    <key><fifths>-1</fifths><mode>major</mode></key>
    <time><beats>2</beats><beat-type>4</beat-type></time>
    <clef><sign>G</sign><line>2</line></clef></attributes>
  <direction placement="above"><direction-type><words>Intro</words></direction-type></direction>
  <barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>
  <harmony><root><root-step>F</root-step></root><kind text="7">dominant</kind></harmony>
  <note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
  <harmony><root><root-step>B</root-step><root-alter>-1</root-alter></root>
    <kind>major</kind><bass><bass-step>D</bass-step></bass></harmony>
  <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
</measure>
<measure number="2">
  <harmony><root><root-step>G</root-step></root><kind>half-diminished</kind></harmony>
  <note><pitch><step>B</step><alter>-1</alter><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
  <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
  <barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>
</measure>
</part></score-partwise>"""


def notas_do_compasso(compasso):
    return [n for n in compasso.notes if type(n).__name__ == "Note"]


class TestCriarBaixos(unittest.TestCase):
    def gerar(self, xml=XML_BAIXOS):
        with tempfile.TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "in.xml"
            entrada.write_text(xml)
            score = music21.converter.parse(str(entrada))
            novo, relatorio = ps.criar_baixos(score)
            return novo, relatorio

    def test_conducao_e_mudanca_no_meio_do_compasso(self):
        novo, _ = self.gerar()
        compassos = list(novo.parts[0].getElementsByClass("Measure"))
        self.assertEqual(len(compassos), 2)
        notas1 = [n.nameWithOctave for n in notas_do_compasso(compassos[0])]
        # F7 na 1ª metade (F-C), Bb/D na 2ª: o baixo é o Ré da inversão.
        self.assertEqual(notas1, ["F2", "C3", "D2", "A2"])
        duracoes = [float(n.quarterLength) for n in notas_do_compasso(compassos[0])]
        self.assertEqual(duracoes, [0.5, 0.5, 0.5, 0.5])

    def test_meio_diminuto_quinta_diminuta(self):
        novo, _ = self.gerar()
        compassos = list(novo.parts[0].getElementsByClass("Measure"))
        notas2 = [n.nameWithOctave for n in notas_do_compasso(compassos[1])]
        self.assertEqual(notas2, ["G2", "D-3", "G2", "D-3"])

    def test_estrutura_preservada(self):
        novo, _ = self.gerar()
        compassos = list(novo.parts[0].getElementsByClass("Measure"))
        self.assertIsNotNone(compassos[0].leftBarline)
        self.assertIsNotNone(compassos[1].rightBarline)
        textos = [e.content for e in novo.recurse().getElementsByClass("TextExpression")]
        self.assertIn("Intro", textos)
        cifras = [c.figure for c in novo.recurse().getElementsByClass("ChordSymbol")]
        self.assertEqual(cifras, ["F7", "B-/D", "Gø7"])

    def test_cifras_como_texto(self):
        corpo = ""
        for i, cifra in enumerate(["F7", "Bb", "C7", "F", "Gm7", "C7"], start=1):
            corpo += f"""
            <measure number="{i}">
              {'<attributes><divisions>1</divisions><key><fifths>-1</fifths></key><time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>' if i == 1 else ''}
              <direction placement="above"><direction-type><words>{cifra}</words></direction-type></direction>
              <note><pitch><step>F</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
            </measure>"""
        novo, relatorio = self.gerar(xml_partitura(corpo=corpo, parte="Melodia"))
        compassos = list(novo.parts[0].getElementsByClass("Measure"))
        self.assertEqual([n.nameWithOctave for n in notas_do_compasso(compassos[1])][:1], ["B-1"])
        self.assertEqual(relatorio, [])

    def test_sem_cifra_infere_da_melodia_e_avisa(self):
        corpo = """
        <measure number="1">
          <attributes><divisions>1</divisions><key><fifths>-1</fifths></key>
            <time><beats>2</beats><beat-type>4</beat-type></time>
            <clef><sign>G</sign><line>2</line></clef></attributes>
          <note><pitch><step>F</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
          <note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
        </measure>"""
        novo, relatorio = self.gerar(xml_partitura(corpo=corpo, parte="Melodia"))
        compassos = list(novo.parts[0].getElementsByClass("Measure"))
        self.assertEqual(notas_do_compasso(compassos[0])[0].name, "F")
        self.assertTrue(any("estimada pela melodia" in r for r in relatorio))

    def test_parse_cifra_texto(self):
        for texto, raiz, kind in [
            ("Bbmaj7", "B-", "major-seventh"),
            ("Dm7b5", "D", "half-diminished"),
            ("F#dim", "F#", "diminished"),
            ("Gsus4", "G", "suspended-fourth"),
        ]:
            evento = ps.parse_cifra_texto(texto)
            self.assertEqual((evento.raiz, evento.kind), (raiz, kind), texto)
        self.assertIsNone(ps.parse_cifra_texto("Intro"))
        self.assertIsNone(ps.parse_cifra_texto("Refrão"))


@unittest.skipUnless(ps._musescore_bin(), "MuseScore não instalado")
class TestRenderizacao(unittest.TestCase):
    def test_pacote_completo_titulo_uma_vez_por_pagina(self):
        # Música longa o bastante para passar de 1 página no Kindle.
        compassos = ""
        for i in range(1, 201):
            atributos = ""
            if i == 1:
                atributos = """<attributes><divisions>1</divisions>
                  <key><fifths>-1</fifths><mode>major</mode></key>
                  <time><beats>2</beats><beat-type>4</beat-type></time>
                  <clef><sign>F</sign><line>4</line></clef></attributes>"""
            compassos += f"""<measure number="{i}">{atributos}
              <note><pitch><step>F</step><octave>2</octave></pitch>
                <duration>1</duration><type>quarter</type></note>
              <note><pitch><step>C</step><octave>3</octave></pitch>
                <duration>1</duration><type>quarter</type></note></measure>"""
        head = """<work><work-title>Beija Flor</work-title></work>
        <movement-title>Beija Flor</movement-title>
        <credit page="1"><credit-words font-size="24">Beija Flor</credit-words></credit>"""
        with tempfile.TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "beija.xml"
            entrada.write_text(xml_partitura(head, compassos))
            resultado = ps.processar(entrada, "Tuba", Path(tmp) / "saida",
                                     "Beija Flor.xml")
            self.assertEqual(resultado["titulo"], "Beija Flor")
            import zipfile
            with zipfile.ZipFile(resultado["zip"]) as zf:
                nomes = sorted(zf.namelist())
            self.assertEqual(len(nomes), 8)  # A4 e Kindle: pdf/mscz/mxl/mss
            self.assertGreater(resultado["paginas"]["KINDLE"], 1)
            # Título exatamente uma vez em cada página dos dois PDFs
            # (o MuseScore 3 ignora credit de página > 1; quem cobre
            # as páginas seguintes é o cabeçalho do estilo).
            try:
                from pypdf import PdfReader
            except ImportError:
                return
            for formato in ("A4", "KINDLE"):
                pdf = Path(tmp) / "saida" / f"beija_{formato}.pdf"
                leitor = PdfReader(str(pdf))
                total = len(leitor.pages)
                for i, pagina in enumerate(leitor.pages, start=1):
                    texto = (pagina.extract_text() or "").replace("\t", " ")
                    self.assertEqual(
                        texto.count(f"Beija Flor ({i}/{total})"), 1,
                        f"{formato} página {i}: título ausente ou duplicado",
                    )


if __name__ == "__main__":
    unittest.main()
