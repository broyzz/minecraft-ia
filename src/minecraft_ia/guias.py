"""Extrai o texto dos guias que vêm dentro dos mods."""

import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

_PATCHOULI = re.compile(
    r"(?:(?:assets|data)/(?P<mod>[^/]+)/)?patchouli_books/(?P<livro>[^/]+)/"
    r"(?P<idioma>[a-z]{2}_[a-z]{2})/entries/(?P<pagina>.+)\.json"
)
_MODONOMICON = re.compile(
    r"data/(?P<mod>[^/]+)/modonomicon/books/(?P<livro>[^/]+)/entries/(?P<pagina>.+)\.json"
)
_MARKDOWN = re.compile(
    r"assets/(?P<mod>[^/]+)/(?P<livro>ae2guide|guides|mi_guidebook|oracle_index/books)/"
    r"(?P<pagina>.+)\.mdx?"
)
_MANUAL_IE = re.compile(
    r"assets/(?P<mod>[^/]+)/manual/(?P<idioma>[a-z]{2}_[a-z]{2})/(?P<pagina>.+)\.txt"
)
_IDIOMA_NA_PASTA = re.compile(r"(?:^|/)[_.]([a-z]{2}_[a-z]{2})/")
_PONDER = re.compile(r"(?P<cena>[\w]+\.ponder\.[\w/]+)\.(?P<parte>header|text_(?P<ordem>\d+))")
_PAGINA_SOLTA = re.compile(r"[\w]+\.page(?P<ordem>\d*)\.(?P<assunto>[\w.]+)")
_CABECALHO_MD = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_TITULO_MD = re.compile(r"^\s*(?:title:|#)\s*[\"']?(.+?)[\"']?\s*$", re.MULTILINE)
_CODIGO_PATCHOULI = re.compile(r"\$\([^)]*\)|/\$")
_MARCACAO = re.compile(r"<[^<>\n]{1,200}>|!\[[^\]]*\]\([^)]*\)|[§&][0-9a-fk-or]")
_LINK_MD = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_LINHAS_VAZIAS = re.compile(r"\n{3,}")

_TAMANHO_MINIMO_TEXTO = 80


@dataclass(frozen=True)
class Pagina:
    """Uma página de guia, já em texto simples."""

    ident: str
    mod: str
    titulo: str
    texto: str


def _limpar(texto: str) -> str:
    quebras = texto.replace("$(br2)", "\n\n").replace("$(br)", "\n").replace("$(p)", "\n\n")
    quebras = (
        quebras.replace("$(li)", "\n- ")
        .replace("\\n", "\n")
        .replace("\r", "")
        .replace("\\\n", "\n")
    )
    limpo = _MARCACAO.sub("", _CODIGO_PATCHOULI.sub("", quebras))
    return _LINHAS_VAZIAS.sub("\n\n", _LINK_MD.sub(r"\1", limpo)).strip()


def _textos_do_livro(valor: Any, traduzir: Callable[[str], str]) -> Iterator[str]:
    """Percorre as páginas de um livro e devolve títulos, textos e itens citados."""
    if isinstance(valor, list):
        for filho in valor:
            yield from _textos_do_livro(filho, traduzir)
    elif isinstance(valor, dict):
        for chave, filho in valor.items():
            if isinstance(filho, str):
                if chave in ("title", "text", "heading", "name") or chave.startswith("text"):
                    yield traduzir(filho)
                elif chave in ("item", "recipe", "recipe2", "recipe_id", "recipe_id_1"):
                    yield f"[{filho}]"
            else:
                yield from _textos_do_livro(filho, traduzir)


class ExtratorDeGuias:
    """Reúne as páginas de um mod, no idioma do jogador ou em inglês."""

    def __init__(self, idioma: str) -> None:
        self._idiomas = tuple(dict.fromkeys((idioma, "en_us")))
        # Traduções já aproveitadas em alguma página, para não repeti-las soltas.
        self.usadas: set[str] = set()

    @staticmethod
    def interessa(nome: str) -> bool:
        """Diz se um arquivo do mod pode ter conteúdo de guia ou tradução."""
        return nome.endswith((".json", ".md", ".mdx", ".txt")) and any(
            parte in nome
            for parte in (
                "/lang/en_us.json",
                "patchouli_books/",
                "/modonomicon/books/",
                "/ae2guide/",
                "/guides/",
                "/mi_guidebook/",
                "/oracle_index/books/",
                "/manual/",
            )
        )

    def extrair(
        self, nomes: Iterable[str], ler: Callable[[str], str], traducoes: dict[str, str]
    ) -> list[Pagina]:
        """Extrai todas as páginas de um mod.

        Args:
            nomes: arquivos existentes no mod.
            ler: função que devolve o texto de um arquivo.
            traducoes: textos traduzidos do mod.
        """
        escolhidas: dict[str, tuple[int, Pagina]] = {}
        for nome in nomes:
            achado = self._classificar(nome)
            if achado is None:
                continue
            mod, ident, prioridade, eh_json = achado
            if ident in escolhidas and escolhidas[ident][0] <= prioridade:
                continue
            try:
                bruto = ler(nome)
                titulo, texto = (
                    self._de_json(bruto, traducoes) if eh_json else self._de_texto(bruto)
                )
            except (ValueError, KeyError):
                continue
            if texto:
                titulo = titulo or ident.rsplit("/", 1)[-1].replace("_", " ").title()
                escolhidas[ident] = (prioridade, Pagina(ident, mod, titulo, texto))
        return [pagina for _, pagina in escolhidas.values()]

    def _classificar(self, nome: str) -> tuple[str, str, int, bool] | None:
        """Devolve mod, identificador, prioridade do idioma e se o arquivo é JSON."""
        for padrao in (_PATCHOULI, _MANUAL_IE):
            if achado := padrao.fullmatch(nome):
                idioma = achado["idioma"]
                if idioma not in self._idiomas:
                    return None
                livro = achado.groupdict().get("livro") or "manual"
                mod = achado["mod"] or livro
                ident = f"{mod}/{livro}/{achado['pagina']}"
                return mod, ident, self._idiomas.index(idioma), padrao is _PATCHOULI
        if achado := _MODONOMICON.fullmatch(nome):
            return achado["mod"], f"{achado['mod']}/{achado['livro']}/{achado['pagina']}", 0, True
        if achado := _MARKDOWN.fullmatch(nome):
            pagina = achado["pagina"]
            prioridade = self._idiomas.index("en_us")
            if traduzida := _IDIOMA_NA_PASTA.search(pagina):
                if traduzida[1] not in self._idiomas:
                    return None
                prioridade = self._idiomas.index(traduzida[1])
                pagina = pagina.replace(traduzida[0].strip("/") + "/", "", 1)
            return achado["mod"], f"{achado['mod']}/{pagina}", prioridade, False
        return None

    def _de_json(self, bruto: str, traducoes: dict[str, str]) -> tuple[str, str]:
        dados = json.loads(bruto, strict=False)

        def traduzir(texto: str) -> str:
            if texto in traducoes:
                self.usadas.add(texto)
            return traducoes.get(texto, texto)

        partes = _textos_do_livro(dados.get("pages", []), traduzir)
        texto = "\n\n".join(parte for parte in map(_limpar, partes) if parte)
        return _limpar(traduzir(str(dados.get("name", "")))), texto

    @staticmethod
    def _de_texto(bruto: str) -> tuple[str, str]:
        bruto = bruto.replace("\r\n", "\n")
        titulo = _TITULO_MD.search(bruto)
        primeira = bruto.strip().split("\n", 1)[0]
        texto = _limpar(_CABECALHO_MD.sub("", bruto))
        return _limpar(titulo[1] if titulo else primeira), texto


def paginas_das_traducoes(mod: str, traducoes: dict[str, str], usadas: set[str]) -> list[Pagina]:
    """Aproveita explicações que só existem nos textos do mod.

    Cobre as cenas "Ponder" do Create, os guias escritos em código e as descrições longas de
    mods sem guia em arquivo, como Ars Nouveau e Mekanism. As traduções já usadas em
    outras páginas ficam de fora.
    """
    cenas: dict[str, dict[int, str]] = defaultdict(dict)
    paginas = []
    for chave, texto in traducoes.items():
        if chave in usadas:
            continue
        if achado := _PONDER.fullmatch(chave):
            cenas[achado["cena"]][int(achado["ordem"] or 0)] = _limpar(texto)
        elif achado := _PAGINA_SOLTA.fullmatch(chave):
            assunto = achado["assunto"]
            cenas[f"pagina.{assunto}"].setdefault(-1, assunto.replace("_", " ").title())
            cenas[f"pagina.{assunto}"][int(achado["ordem"] or 0)] = _limpar(texto)
        elif len(texto) >= _TAMANHO_MINIMO_TEXTO:
            titulo = chave.replace(f"{mod}.", "").replace(".", " ").replace("_", " ")
            paginas.append(Pagina(f"{mod}/texto/{chave}", mod, titulo, _limpar(texto)))
    for cena, partes in cenas.items():
        linhas = [partes[ordem] for ordem in sorted(partes)]
        paginas.append(Pagina(f"{mod}/{cena}", mod, linhas[0], "\n".join(linhas)))
    return paginas
