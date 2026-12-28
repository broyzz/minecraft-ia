"""Base local de receitas, tags e guias do modpack, montada a partir dos arquivos do jogo."""

import contextlib
import hashlib
import io
import json
import re
import sqlite3
import threading
import time
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .guias import ExtratorDeGuias, Pagina, paginas_das_traducoes
from .missoes import idioma_do_jogo
from .receitas import Parte, Receita, condicoes_atendidas, interpretar_receita

# Mude quando o conteúdo da base mudar, para que ela seja refeita.
_VERSAO = 3
_RECEITA = re.compile(r"data/([^/]+)/recipes?/(.+)\.json")
_TAG = re.compile(r"data/([^/]+)/tags/items?/(.+)\.json")
_IDIOMA = re.compile(r"assets/([^/]+)/lang/([a-z]{2}_[a-z]{2})\.json")
_MOD_ID = re.compile(r"^\s*modId\s*=\s*[\"']([\w.\-]+)[\"']", re.MULTILINE)
_TAGS_EXPORTADAS = "tags/minecraft:item/"
_LEITORES = 16
# O KubeJS grava milhares de arquivos; antes disso a exportação pode estar pela metade.
_SEGUNDOS_DE_ESPERA_DA_EXPORTACAO = 15

_TABELAS = """
CREATE TABLE info (chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE receita (n INTEGER PRIMARY KEY, ident TEXT, tipo TEXT, dados TEXT);
CREATE TABLE saida (item TEXT, n INTEGER);
CREATE TABLE entrada (item TEXT, n INTEGER);
CREATE TABLE tag (tag TEXT, item TEXT);
CREATE TABLE troca (item TEXT PRIMARY KEY, preferido TEXT);
CREATE TABLE nome (item TEXT PRIMARY KEY, nome TEXT);
CREATE VIRTUAL TABLE guia USING fts5(
    ident UNINDEXED, mod UNINDEXED, titulo, texto, tokenize = 'porter unicode61');
"""
_INDICES = """
CREATE INDEX i_saida ON saida (item);
CREATE INDEX i_entrada ON entrada (item);
CREATE INDEX i_tag ON tag (tag);
CREATE INDEX i_tag_item ON tag (item);
"""


class CatalogoEmPreparo(LookupError):
    """A base ainda está sendo montada."""


@dataclass
class _Dados:
    receitas: dict[str, dict[str, Any]] = field(default_factory=dict)
    tags: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    guias: dict[str, Pagina] = field(default_factory=dict)
    nomes: dict[str, str] = field(default_factory=dict)
    mods: set[str] = field(default_factory=set)
    falhas: int = 0


def _json(bruto: bytes) -> Any:
    return json.loads(bruto.decode("utf-8-sig", "replace"), strict=False)


def pasta_da_exportacao(instancia: Path) -> Path:
    """Pasta em que o comando /kubejs export debug grava os dados finais do jogo."""
    return instancia / "local/kubejs/export"


def _arquivos_do_jogo(instancia: Path) -> list[Path]:
    """Encontra o Minecraft e o NeoForge, que trazem receitas e tags básicas."""
    try:
        opcoes = (instancia / "manifest.json").read_text("utf-8")
        versao = str(json.loads(opcoes)["minecraft"]["version"])
    except (OSError, ValueError, KeyError, TypeError):
        versao = "1.21.1"
    neoforge = versao.removeprefix("1.")
    encontrados: list[Path] = []
    for raiz in list(instancia.parents)[:3]:
        bibliotecas = raiz / "libraries"
        jogo = sorted(bibliotecas.glob(f"net/minecraft/client/{versao}-*/client-*-extra.jar"))
        jogo = jogo or sorted(raiz.glob(f"versions/{versao}/{versao}.jar"))
        carregador = sorted(
            bibliotecas.glob(f"net/neoforged/neoforge/{neoforge}.*/neoforge-*-universal.jar"),
            key=lambda arquivo: arquivo.stat().st_mtime,
        )
        encontrados = encontrados or jogo[-1:]
        encontrados += carregador[-1:]
    return encontrados


class _Leitor:
    """Lê mods e pacotes de dados na mesma ordem de prioridade do jogo."""

    def __init__(self, idioma: str, com_receitas: bool) -> None:
        self.dados = _Dados()
        self._extrator = ExtratorDeGuias(idioma)
        self._idioma = idioma
        self._com_receitas = com_receitas

    def pacote(self, arquivo: zipfile.ZipFile, com_guias: bool = True) -> None:
        """Lê um mod, incluindo os mods embutidos nele."""
        nomes = arquivo.namelist()
        for nome in nomes:
            if nome in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                texto = arquivo.read(nome).decode("utf-8", "replace")
                self.dados.mods.update(_MOD_ID.findall(texto.split("[[dependencies")[0]))
            elif nome.startswith("META-INF/jarjar/") and nome.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(arquivo.read(nome))) as interno:
                        self.pacote(interno)
                except zipfile.BadZipFile:
                    self.dados.falhas += 1
            elif nome.startswith("data/") and nome.endswith(".json"):
                self.dado(nome, arquivo.read)
        self._textos(
            nomes, com_guias, lambda nome: arquivo.read(nome).decode("utf-8-sig", "replace")
        )

    def pasta(self, raiz: Path) -> None:
        """Lê uma pasta com a mesma estrutura de um mod, como a do KubeJS."""
        nomes = [a.relative_to(raiz).as_posix() for a in raiz.glob("data/**/*.json")]
        for nome in nomes:
            self.dado(nome, lambda n: (raiz / n).read_bytes())

    def dado(self, nome: str, ler: Any) -> None:
        """Lê uma receita ou tag; os demais dados são ignorados."""
        receita = _RECEITA.fullmatch(nome) if self._com_receitas else None
        tag = None if receita else _TAG.fullmatch(nome)
        if not receita and not tag:
            return
        try:
            conteudo = _json(ler(nome))
        except (ValueError, OSError):
            self.dados.falhas += 1
            return
        if not isinstance(conteudo, dict):
            return
        if receita:
            self.dados.receitas[f"{receita[1]}:{receita[2]}"] = conteudo
        elif tag:
            self._tag(f"{tag[1]}:{tag[2]}", conteudo)

    def _tag(self, nome: str, conteudo: dict[str, Any]) -> None:
        if conteudo.get("replace"):
            self.dados.tags[nome].clear()
        for chave, adicionar in (("values", True), ("remove", False)):
            for valor in conteudo.get(chave, []):
                item = str(valor.get("id", "") if isinstance(valor, dict) else valor)
                (self.dados.tags[nome].add if adicionar else self.dados.tags[nome].discard)(item)

    def _textos(self, nomes: list[str], com_guias: bool, ler: Any) -> None:
        """Lê os nomes dos itens e, se pedido, as páginas dos guias."""
        traducoes: dict[str, dict[str, str]] = defaultdict(dict)
        # O inglês entra primeiro; o idioma do jogador substitui o que houver traduzido.
        for idioma in dict.fromkeys(("en_us", self._idioma)):
            for nome in nomes:
                achado = _IDIOMA.fullmatch(nome)
                if achado and achado[2] == idioma:
                    try:
                        textos = json.loads(ler(nome), strict=False)
                    except ValueError:
                        self.dados.falhas += 1
                        continue
                    traducoes[achado[1]].update(
                        {k: v for k, v in textos.items() if isinstance(v, str)}
                    )
        todas = {chave: texto for textos in traducoes.values() for chave, texto in textos.items()}
        for chave, texto in todas.items():
            partes = chave.split(".", 2)
            if len(partes) == 3 and partes[0] in ("item", "block") and "." not in partes[2]:
                self.dados.nomes[f"{partes[1]}:{partes[2]}"] = texto
        if not com_guias:
            return
        paginas = self._extrator.extrair(filter(ExtratorDeGuias.interessa, nomes), ler, todas)
        for mod, textos in traducoes.items():
            paginas += paginas_das_traducoes(mod, textos, self._extrator.usadas)
        self.dados.guias.update({pagina.ident: pagina for pagina in paginas})


def _ler_exportacao(pasta: Path, dados: _Dados) -> None:
    """Substitui receitas e tags pelas finais, já com as mudanças feitas pelo modpack."""
    indice = json.loads((pasta / "index.json").read_text("utf-8"))
    nomes = [c for c in indice if isinstance(c, str)]
    receitas = [c for c in nomes if c.startswith("recipes/")]
    tags = [c for c in nomes if c.startswith(_TAGS_EXPORTADAS)]

    def ler(caminho: str) -> Any:
        try:
            return _json((pasta / caminho.replace(":", "/")).read_bytes())
        except (OSError, ValueError):
            return None

    dados.receitas = {}
    with ThreadPoolExecutor(_LEITORES) as leitores:
        for caminho, conteudo in zip(receitas, leitores.map(ler, receitas), strict=True):
            _, mod, resto = caminho.split("/", 2)
            if isinstance(conteudo, dict):
                dados.receitas[f"{mod}:{resto.removesuffix('.json')}"] = conteudo
            else:
                dados.falhas += 1
        if tags:
            dados.tags = defaultdict(set)
        for caminho, conteudo in zip(tags, leitores.map(ler, tags), strict=True):
            nome = caminho.removeprefix(_TAGS_EXPORTADAS).removesuffix(".json")
            if isinstance(conteudo, list):
                # O "?" no fim marca um valor opcional.
                dados.tags[nome] = {str(valor).removesuffix("?") for valor in conteudo}
            else:
                dados.falhas += 1


def _resolver_tags(tags: dict[str, set[str]]) -> dict[str, set[str]]:
    """Troca as referências a outras tags pelos itens que elas contêm."""
    prontas: dict[str, set[str]] = {}

    def resolver(tag: str, caminho: frozenset[str]) -> set[str]:
        if tag in prontas:
            return prontas[tag]
        itens: set[str] = set()
        for valor in tags.get(tag, ()):
            if not valor.startswith("#"):
                itens.add(valor)
            elif valor[1:] not in caminho:
                itens |= resolver(valor[1:], caminho | {valor[1:]})
        if not caminho - {tag}:
            prontas[tag] = itens
        return itens

    return {tag: resolver(tag, frozenset({tag})) for tag in list(tags)}


def _unificacao(instancia: Path, tags: dict[str, set[str]]) -> dict[str, str]:
    """Mapeia cada material repetido entre mods para o item preferido pelo Almost Unified."""
    trocas: dict[str, str] = {}
    pasta = instancia / "config/almostunified"
    try:
        materiais = json.loads((pasta / "placeholders.json").read_text("utf-8"))["material"]
    except (OSError, ValueError, KeyError):
        return trocas
    for arquivo in sorted((pasta / "unification").glob("*.json")):
        try:
            config = json.loads(arquivo.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        ordem = {mod: n for n, mod in enumerate(config.get("mod_priorities", []))}
        ignorados = set(config.get("ignored_items", []))
        unificadas = {
            padrao.replace("{material}", material)
            for padrao in config.get("tags", [])
            for material in materiais
        } - set(config.get("ignored_tags", []))
        for tag, itens in tags.items():
            if tag not in unificadas:
                continue
            candidatos = sorted(
                (i for i in itens - ignorados if i.split(":")[0] in ordem),
                key=lambda item: (ordem[item.split(":")[0]], len(item)),
            )
            if candidatos:
                trocas.update({i: candidatos[0] for i in itens - ignorados if i != candidatos[0]})
    return trocas


def _gravar(destino: Path, dados: _Dados, instancia: Path, info: dict[str, str]) -> None:
    tags = _resolver_tags(dados.tags)
    trocas = _unificacao(instancia, tags)
    temporario = destino.with_suffix(f".{threading.get_ident()}.tmp")
    temporario.unlink(missing_ok=True)
    with closing(sqlite3.connect(temporario)) as banco, banco:
        banco.executescript(_TABELAS)
        receitas: list[tuple[int, str, str, str]] = []
        saidas: list[tuple[str, int]] = []
        entradas: list[tuple[str, int]] = []
        for n, (ident, bruta) in enumerate(sorted(dados.receitas.items())):
            receita = interpretar_receita(ident, bruta)
            texto = json.dumps(bruta, ensure_ascii=False, separators=(",", ":"))
            receitas.append((n, ident, receita.tipo, texto))
            produzidos = {o for parte in receita.saidas for o in parte.opcoes}
            produzidos |= {trocas[o] for o in produzidos if o in trocas}
            saidas.extend((item, n) for item in produzidos)
            entradas.extend((o, n) for o in {o for p in receita.entradas for o in p.opcoes})
        banco.executemany("INSERT INTO receita VALUES (?, ?, ?, ?)", receitas)
        banco.executemany("INSERT INTO saida VALUES (?, ?)", saidas)
        banco.executemany("INSERT INTO entrada VALUES (?, ?)", entradas)
        banco.executemany("INSERT INTO tag VALUES (?, ?)", ((t, i) for t in tags for i in tags[t]))
        banco.executemany("INSERT INTO troca VALUES (?, ?)", trocas.items())
        banco.executemany("INSERT INTO nome VALUES (?, ?)", dados.nomes.items())
        banco.executemany(
            "INSERT INTO guia VALUES (?, ?, ?, ?)",
            ((p.ident, p.mod, p.titulo, p.texto) for p in dados.guias.values()),
        )
        banco.executemany("INSERT INTO info VALUES (?, ?)", info.items())
        banco.executescript(_INDICES)
    # No Windows, a troca falha enquanto alguém consulta a base antiga.
    for tentativa in range(20):
        try:
            temporario.replace(destino)
            return
        except PermissionError:
            if tentativa == 19:
                raise
            time.sleep(0.25)


def _scripts(instancia: Path) -> Iterator[Path]:
    for pasta in ("kubejs/server_scripts", "kubejs/startup_scripts", "kubejs/data"):
        yield from (a for a in (instancia / pasta).rglob("*") if a.is_file())


class Catalogo:
    """Receitas, tags e guias de um modpack, com a base refeita quando ele muda."""

    def __init__(self, instancia: Path, pasta: Path | None = None) -> None:
        self._instancia = instancia
        self._pasta = pasta or Path.home() / ".minecraft-ia"
        codigo = hashlib.sha256(str(instancia).casefold().encode()).hexdigest()[:16]
        self._codigo = codigo
        self._banco = self._pasta / f"{codigo}-v{_VERSAO}.sqlite"
        self._trava = threading.Lock()
        self._tarefa: threading.Thread | None = None
        self._erro: Exception | None = None

    # Preparo

    def _exportacao(self) -> Path | None:
        """Índice da exportação do KubeJS, se existir e já tiver sido gravada por inteiro."""
        indice = pasta_da_exportacao(self._instancia) / "index.json"
        try:
            idade = time.time() - indice.stat().st_mtime
        except OSError:
            return None
        return indice if idade >= _SEGUNDOS_DE_ESPERA_DA_EXPORTACAO else None

    def _assinatura(self) -> str:
        """Resumo dos arquivos de origem; muda quando o modpack muda."""
        resumo = hashlib.sha256(str(_VERSAO).encode())
        arquivos = sorted((self._instancia / "mods").glob("*.jar"))
        arquivos += sorted(_scripts(self._instancia))
        arquivos += [a for a in (self._exportacao(), self._instancia / "options.txt") if a]
        for arquivo in arquivos:
            try:
                estado = arquivo.stat()
            except OSError:
                continue
            # O jogo regrava as opções sempre; delas só interessa o idioma.
            marca = (
                idioma_do_jogo(self._instancia)
                if arquivo.name == "options.txt"
                else f"{estado.st_size}:{estado.st_mtime_ns}"
            )
            resumo.update(f"{arquivo.name}|{marca}\n".encode())
        return resumo.hexdigest()

    def _info(self) -> dict[str, str]:
        if not self._banco.is_file():
            return {}
        try:
            with closing(sqlite3.connect(self._banco)) as banco:
                return dict(banco.execute("SELECT chave, valor FROM info"))
        except sqlite3.Error:
            return {}

    def montar(self) -> None:
        """Lê o modpack inteiro e grava a base."""
        assinatura = self._assinatura()
        exportacao = self._exportacao()
        leitor = _Leitor(idioma_do_jogo(self._instancia), com_receitas=exportacao is None)
        for arquivo in _arquivos_do_jogo(self._instancia):
            with zipfile.ZipFile(arquivo) as pacote:
                leitor.pacote(pacote, com_guias=False)
        for arquivo in sorted((self._instancia / "mods").glob("*.jar")):
            try:
                with zipfile.ZipFile(arquivo) as pacote:
                    leitor.pacote(pacote)
            except (OSError, zipfile.BadZipFile):
                leitor.dados.falhas += 1
        leitor.pasta(self._instancia / "kubejs")
        dados = leitor.dados
        if exportacao is not None:
            _ler_exportacao(exportacao.parent, dados)
        else:
            mods = dados.mods | {"minecraft", "neoforge"}
            dados.receitas = {
                ident: receita
                for ident, receita in dados.receitas.items()
                if condicoes_atendidas(receita, mods)
            }
        self._pasta.mkdir(parents=True, exist_ok=True)
        info = {
            "assinatura": assinatura,
            "origem": "exportacao" if exportacao else "mods",
            "falhas": str(dados.falhas),
        }
        _gravar(self._banco, dados, self._instancia, info)
        for antiga in self._pasta.glob(f"{self._codigo}-v*.sqlite"):
            if antiga != self._banco:
                # Outra sessão ainda pode estar usando a base antiga.
                with contextlib.suppress(OSError):
                    antiga.unlink()

    def _montar_em_segundo_plano(self) -> None:
        try:
            self.montar()
        except Exception as erro:  # A falha é repassada a quem consultar a base.
            self._erro = erro

    def pronto(self) -> bool:
        """Diz se já existe uma base utilizável, sem esperar por atualização."""
        return "assinatura" in self._info()

    def preparar(self, espera: float = 0) -> None:
        """Garante que a base esteja atual, montando-a em segundo plano se for preciso.

        Raises:
            CatalogoEmPreparo: se a base não ficar pronta dentro da espera, em segundos.
        """
        with self._trava:
            if self._tarefa is None or not self._tarefa.is_alive():
                if self._erro is not None:
                    erro, self._erro = self._erro, None
                    raise LookupError(f"Não consegui ler as receitas e guias: {erro}")
                if self._info().get("assinatura") == self._assinatura():
                    return
                self._tarefa = threading.Thread(target=self._montar_em_segundo_plano, daemon=True)
                self._tarefa.start()
            tarefa = self._tarefa
        tarefa.join(espera)
        if tarefa.is_alive():
            raise CatalogoEmPreparo(
                "Ainda estou lendo as receitas e os guias do modpack. "
                "Isso só acontece quando ele muda. Tente de novo em um ou dois minutos."
            )
        if self._erro is not None:
            erro, self._erro = self._erro, None
            raise LookupError(f"Não consegui ler as receitas e guias: {erro}")

    def situacao(self) -> dict[str, Any]:
        """Diz de onde vieram as receitas e se dá para confiar nelas."""
        info = self._info()
        if info.get("origem") != "exportacao":
            return {
                "receitas_confirmadas": False,
                "aviso": (
                    "As receitas vêm dos arquivos dos mods e o modpack altera milhares delas. "
                    "Confira no JEI. Para usar as receitas reais, rode "
                    "/kubejs export debug no jogo uma vez, com o mundo aberto."
                ),
            }
        indice = pasta_da_exportacao(self._instancia) / "index.json"
        exportado_em = indice.stat().st_mtime if indice.is_file() else 0
        fontes = [*(self._instancia / "mods").glob("*.jar"), *_scripts(self._instancia)]
        if any(max(e.st_mtime, e.st_ctime) > exportado_em for e in (f.stat() for f in fontes)):
            return {
                "receitas_confirmadas": False,
                "aviso": (
                    "O modpack mudou depois da última exportação. Rode "
                    "/kubejs export debug de novo no jogo para atualizar as receitas."
                ),
            }
        return {"receitas_confirmadas": True}

    # Consultas

    def _consultar(self, sql: str, valores: Iterable[Any] = ()) -> list[tuple[Any, ...]]:
        with closing(sqlite3.connect(self._banco)) as banco:
            return banco.execute(sql, tuple(valores)).fetchall()

    def achar_itens(self, busca: str, limite: int = 30) -> list[str]:
        """Encontra itens pelo identificador ou pelo nome, do mais ao menos parecido."""
        termo = busca.strip().casefold()
        if not termo:
            return []
        conhecidos = (
            "SELECT item FROM saida UNION SELECT item FROM entrada "
            "UNION SELECT item FROM tag UNION SELECT item FROM nome"
        )
        if ":" in termo and self._consultar(
            f"SELECT 1 FROM ({conhecidos}) WHERE item = ?", [termo]
        ):
            return [termo]
        trecho = f"%{termo.replace(' ', '_')}%"
        achados = self._consultar(
            f"SELECT c.item, COALESCE(n.nome, '') FROM ({conhecidos}) c "
            "LEFT JOIN nome n ON n.item = c.item "
            "WHERE c.item NOT LIKE '#%' AND c.item NOT LIKE 'fluido:%' "
            "AND (c.item LIKE ? OR n.nome LIKE ?)",
            [trecho, f"%{termo}%"],
        )

        def diferenca(par: tuple[Any, ...]) -> tuple[bool, int, str]:
            item, nome = str(par[0]), str(par[1])
            caminho = item.split(":")[-1]
            exato = termo.replace(" ", "_") == caminho or termo == nome.casefold()
            return not exato, len(caminho), item

        return [str(par[0]) for par in sorted(achados, key=diferenca)[:limite]]

    def nome(self, item: str) -> str:
        """Nome do item no jogo; vazio se não houver."""
        linhas = self._consultar("SELECT nome FROM nome WHERE item = ?", [item])
        return str(linhas[0][0]) if linhas else ""

    def preferido(self, item: str) -> str:
        """Item que o modpack entrega no lugar deste, quando vários mods têm o mesmo material."""
        linhas = self._consultar("SELECT preferido FROM troca WHERE item = ?", [item])
        return str(linhas[0][0]) if linhas else item

    def tags_do_item(self, item: str) -> list[str]:
        """Tags às quais um item pertence."""
        return [str(t[0]) for t in self._consultar("SELECT tag FROM tag WHERE item = ?", [item])]

    def itens_da_tag(self, tag: str) -> list[str]:
        """Itens aceitos por uma tag."""
        return [str(i[0]) for i in self._consultar("SELECT item FROM tag WHERE tag = ?", [tag])]

    def _receitas(self, tabela: str, chaves: list[str]) -> list[Receita]:
        marcas = ",".join("?" * len(chaves))
        linhas = self._consultar(
            f"SELECT ident, dados FROM receita WHERE n IN "
            f"(SELECT n FROM {tabela} WHERE item IN ({marcas})) ORDER BY ident",
            chaves,
        )
        return [interpretar_receita(ident, json.loads(dados)) for ident, dados in linhas]

    def que_produzem(self, item: str) -> list[Receita]:
        """Receitas que produzem o item."""
        return self._receitas("saida", [item])

    def que_usam(self, item: str) -> list[Receita]:
        """Receitas que usam o item, diretamente ou por uma tag."""
        return self._receitas("entrada", [item, *(f"#{t}" for t in self.tags_do_item(item))])

    def opcoes_reais(self, parte: Parte) -> list[str]:
        """Itens aceitos por um ingrediente, com as tags abertas."""
        itens: list[str] = []
        for opcao in parte.opcoes:
            itens += self.itens_da_tag(opcao[1:]) if opcao.startswith("#") else [opcao]
        return list(dict.fromkeys(itens))

    def buscar_guias(self, busca: str, mod: str = "", limite: int = 8) -> list[dict[str, str]]:
        """Busca páginas de guia pelas palavras, com um trecho de cada uma."""
        palavras = re.findall(r"\w+", busca)
        if not palavras:
            return []
        for ligacao in (" ", " OR "):
            consulta = ligacao.join(f'"{p}"' for p in palavras)
            linhas = self._consultar(
                "SELECT ident, mod, titulo, snippet(guia, 3, '', '', '…', 40) FROM guia "
                "WHERE guia MATCH ? AND mod LIKE ? "
                # Páginas de guia valem mais do que textos soltos do mod.
                "ORDER BY bm25(guia, 0, 0, 8, 1) * "
                "(CASE WHEN ident LIKE '%/texto/%' THEN 0.4 ELSE 1 END) "
                "LIMIT ?",
                [consulta, f"%{mod.strip().casefold().replace(' ', '')}%", limite],
            )
            if linhas:
                return [
                    {"id": i, "mod": m, "titulo": t, "trecho": trecho} for i, m, t, trecho in linhas
                ]
        return []

    def pagina(self, ident: str) -> dict[str, str] | None:
        """Texto completo de uma página de guia."""
        linhas = self._consultar(
            "SELECT ident, mod, titulo, texto FROM guia WHERE ident = ?", [ident.strip()]
        )
        if not linhas:
            return None
        ident, mod, titulo, texto = linhas[0]
        return {"id": ident, "mod": mod, "titulo": titulo, "texto": texto}

    def totais(self) -> dict[str, int]:
        """Quantidade de receitas, tags e páginas na base."""
        return {
            nome: int(self._consultar(f"SELECT COUNT(*) FROM {tabela}")[0][0])
            for nome, tabela in (("receitas", "receita"), ("tags", "tag"), ("guias", "guia"))
        } | {"arquivos_nao_lidos": int(self._info().get("falhas", 0))}
