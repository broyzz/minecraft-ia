"""Lê as missões do FTB Quests e o progresso do jogador."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .snbt import interpretar

_EXTENSOES = {".snbt", ".json5", ".json"}
_FORMATACAO = re.compile(r"(?<!\\)[&§](?:#[0-9a-fA-F]{6}|[0-9a-fk-orA-FK-OR])")
_CHAVE_TRADUCAO = re.compile(r"\{([\w.\-]+)\}")
_ITEM_NO_FILTRO = re.compile(r"\bitem\(([^()]+)\)")
# Filtros com outras condições, como "deste mod", não são só uma lista de itens aceitos.
_FILTRO_SIMPLES = re.compile(r"(?:or\(|item(?:_tag)?\([^()]+\)|\)|\s)*")
_TAG_NO_FILTRO = re.compile(r"\bitem_tag\(([^()]+)\)")


@dataclass
class Tarefa:
    """Uma exigência de uma missão."""

    ident: str
    tipo: str
    quantidade: int
    itens: list[str]
    tags: list[str]
    detalhe: str
    opcional: bool
    filtro: str = ""


@dataclass
class Missao:
    """Uma missão do livro de missões."""

    ident: str
    capitulo: str
    titulo: str
    subtitulo: str
    descricao: str
    dependencias: list[str]
    minimo_dependencias: int
    tarefas: list[Tarefa]
    opcional: bool
    oculta: bool


@dataclass
class Livro:
    """Todas as missões do modpack."""

    missoes: dict[str, Missao] = field(default_factory=dict)
    capitulos: dict[str, str] = field(default_factory=dict)
    falhas: list[str] = field(default_factory=list)


@dataclass
class Progresso:
    """Missões, tarefas e capítulos concluídos pelo jogador ou pelo time."""

    concluidos: set[str] = field(default_factory=set)
    parciais: dict[str, int] = field(default_factory=dict)


def nome_legivel(ident: str) -> str:
    """Transforma 'mod:nome_do_item' em 'Nome Do Item'."""
    return ident.rsplit(":", 1)[-1].rsplit("/", 1)[-1].replace("_", " ").title()


def _limpar(texto: str) -> str:
    """Remove cores e outros códigos de formatação do Minecraft."""
    sem_cor = _FORMATACAO.sub("", texto.replace("\\n", "\n"))
    return sem_cor.replace("\\&", "&").replace("\\", "").strip()


class _Textos:
    """Títulos e descrições no idioma do jogador, com o inglês como reserva."""

    def __init__(self, instancia: Path, quests: Path, falhas: list[str]) -> None:
        self._traducoes: dict[str, Any] = {}
        for idioma in dict.fromkeys(["en_us", idioma_do_jogo(instancia)]):
            arquivos = sorted((quests / "lang" / idioma).rglob("*"))
            arquivos += sorted((quests / "lang").glob(f"{idioma}.*"))
            arquivos += sorted(instancia.glob(f"kubejs/assets/*/lang/{idioma}.json"))
            for arquivo in arquivos:
                if arquivo.is_file() and arquivo.suffix in _EXTENSOES:
                    dados = _ler(arquivo, falhas)
                    self._traducoes.update({k: v for k, v in dados.items() if v})

    def _texto(self, valor: Any) -> str:
        if isinstance(valor, list):
            return "\n".join(self._texto(parte) for parte in valor)
        if isinstance(valor, dict):
            return str(valor.get("text", ""))
        if not isinstance(valor, str):
            return ""
        if valor.startswith(("{", "[")) and '"text"' in valor:
            try:
                return self._texto(json.loads(valor))
            except ValueError:
                return valor
        return _CHAVE_TRADUCAO.sub(
            lambda achado: str(self._traducoes.get(achado[1], achado[0])), valor
        )

    def obter(self, tipo: str, ident: str, campo: str, embutido: Any) -> str:
        """Busca um texto no arquivo de idioma ou, em versões antigas, na própria missão."""
        valor = self._traducoes.get(f"{tipo}.{ident}.{campo}", embutido)
        return _limpar(self._texto(valor))


def idioma_do_jogo(instancia: Path) -> str:
    """Idioma escolhido nas opções do jogo; inglês se não houver."""
    try:
        achado = re.search(
            r"^lang:(\w+)", (instancia / "options.txt").read_text("utf-8"), re.MULTILINE
        )
    except OSError:
        return "en_us"
    return achado[1].lower() if achado else "en_us"


def _ler(arquivo: Path, falhas: list[str]) -> dict[str, Any]:
    try:
        dados = interpretar(arquivo.read_text("utf-8", errors="replace"))
    except (OSError, ValueError, RecursionError):
        falhas.append(arquivo.name)
        return {}
    return dados if isinstance(dados, dict) else {}


def _tarefa(dados: dict[str, Any]) -> Tarefa:
    item = dados.get("item")
    itens: list[str] = []
    tags: list[str] = []
    filtro = ""
    if isinstance(item, str):
        itens = [item]
    elif isinstance(item, dict):
        filtro = str((item.get("components") or {}).get("ftbfiltersystem:filter", ""))
        if _FILTRO_SIMPLES.fullmatch(filtro):
            itens = _ITEM_NO_FILTRO.findall(filtro)
            tags = _TAG_NO_FILTRO.findall(filtro)
            filtro = ""
        if not itens and not tags and not filtro:
            itens = [str(item.get("id", ""))]
    detalhe = next(
        (
            str(dados[campo])
            for campo in (
                "entity",
                "dimension",
                "structure",
                "biome",
                "advancement",
                "fluid",
            )
            if dados.get(campo)
        ),
        "",
    )
    quantidade = dados.get("count", dados.get("value", 1))
    return Tarefa(
        ident=str(dados.get("id", "")).upper(),
        tipo=str(dados.get("type", "")),
        quantidade=quantidade if isinstance(quantidade, int) else 1,
        itens=itens,
        tags=tags,
        detalhe=detalhe,
        opcional=bool(dados.get("optional_task")),
        filtro=filtro,
    )


def _missao(dados: dict[str, Any], capitulo: str, textos: _Textos) -> Missao:
    ident = str(dados.get("id", "")).upper()
    tarefas = [_tarefa(t) for t in dados.get("tasks", []) if isinstance(t, dict)]
    titulo = textos.obter("quest", ident, "title", dados.get("title"))
    if not titulo and tarefas:
        primeira = tarefas[0]
        titulo = textos.obter("task", primeira.ident, "title", None)
        alvo = (primeira.itens + primeira.tags + [primeira.detalhe])[0]
        titulo = titulo or nome_legivel(alvo)
    dependencias = [str(d).upper() for d in dados.get("dependencies", [])]
    minimo = dados.get("min_required_dependencies") or 0
    if not minimo:
        uma_basta = str(dados.get("dependency_requirement", "")).startswith("one_")
        minimo = min(1, len(dependencias)) if uma_basta else len(dependencias)
    return Missao(
        ident=ident,
        capitulo=capitulo,
        titulo=titulo or "Sem título",
        subtitulo=textos.obter("quest", ident, "quest_subtitle", dados.get("subtitle")),
        descricao=textos.obter("quest", ident, "quest_desc", dados.get("description")),
        dependencias=dependencias,
        minimo_dependencias=minimo,
        tarefas=tarefas,
        opcional=bool(dados.get("optional")),
        oculta=bool(dados.get("invisible")),
    )


def ler_livro(instancia: Path) -> Livro:
    """Lê o livro de missões do modpack; fica vazio se ele não usa o FTB Quests."""
    livro = Livro()
    quests = instancia / "config/ftbquests/quests"
    if not quests.is_dir():
        return livro
    textos = _Textos(instancia, quests, livro.falhas)
    for arquivo in sorted((quests / "chapters").glob("*")):
        if arquivo.suffix not in _EXTENSOES:
            continue
        dados = _ler(arquivo, livro.falhas)
        ident = str(dados.get("id", "")).upper()
        nome = textos.obter("chapter", ident, "title", dados.get("title"))
        nome = nome or nome_legivel(arquivo.stem)
        livro.capitulos[ident] = nome
        for bruta in dados.get("quests", []):
            missao = _missao(bruta, nome, textos)
            livro.missoes[missao.ident] = missao
    return livro


def _arquivo_do_time(save: Path, uuid: str) -> Path | None:
    """Encontra o progresso do time do jogador ou, sem time, o dele próprio."""
    dono = uuid
    for time in (save / "ftbteams/party").glob("*"):
        if time.suffix in _EXTENSOES and uuid in time.read_text("utf-8", errors="replace"):
            dono = time.stem
    return next(
        (a for a in (save / "ftbquests").glob(f"{dono}.*") if a.suffix in _EXTENSOES),
        None,
    )


def ler_progresso(save: Path, uuid: str) -> Progresso:
    """Lê as missões concluídas e as tarefas em andamento."""
    arquivo = _arquivo_do_time(save, uuid)
    if arquivo is None:
        return Progresso()
    dados = interpretar(arquivo.read_text("utf-8"))
    # O JSON5 das versões novas grava os identificadores em decimal, e não em hexadecimal.
    decimal = arquivo.suffix != ".snbt"

    def ident(chave: str) -> str:
        return f"{int(chave) & 0xFFFFFFFFFFFFFFFF:016X}" if decimal else chave.upper()

    return Progresso(
        concluidos={ident(chave) for chave in dados.get("completed", {})},
        parciais={ident(chave): int(v) for chave, v in dados.get("task_progress", {}).items()},
    )


def disponivel(missao: Missao, progresso: Progresso) -> bool:
    """Diz se a missão pode ser feita agora."""
    if missao.ident in progresso.concluidos or missao.oculta:
        return False
    feitas = sum(dep in progresso.concluidos for dep in missao.dependencias)
    return feitas >= missao.minimo_dependencias


def tarefas_pendentes(missao: Missao, progresso: Progresso) -> list[Tarefa]:
    """Tarefas obrigatórias que ainda faltam na missão."""
    return [t for t in missao.tarefas if t.ident not in progresso.concluidos and not t.opcional]
