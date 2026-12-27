"""Lê a situação do jogador: posição, tempo, itens carregados e conquistas."""

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .itens import contar_itens
from .nbt import ler_arquivo

_TICKS_POR_DIA = 24_000
_TICKS_POR_HORA = 72_000
_MODOS = {0: "sobrevivência", 1: "criativo", 2: "aventura", 3: "espectador"}


@dataclass
class Jogador:
    """Estado do jogador no último salvamento."""

    uuid: str
    dimensao: str
    posicao: tuple[int, int, int]
    renascimento: tuple[str, float, float] | None
    vida: float
    fome: int
    nivel: int
    modo: str
    carregados: dict[str, Counter[str]] = field(default_factory=dict)


@dataclass
class Tempo:
    """Tempo de jogo do mundo e do jogador."""

    versao: str
    dia: int | None
    horas_jogadas: float | None
    mortes: int


def _primeira_pasta(save: Path, *nomes: str) -> Path | None:
    return next((save / nome for nome in nomes if (save / nome).is_dir()), None)


def _nome_dimensao(valor: Any) -> str:
    return valor if isinstance(valor, str) else "minecraft:overworld"


def _renascimento(dados: dict[str, Any]) -> tuple[str, float, float] | None:
    novo = dados.get("respawn")
    if isinstance(novo, dict) and "pos" in novo:
        return _nome_dimensao(novo.get("dimension")), novo["pos"][0], novo["pos"][2]
    if "SpawnX" in dados:
        return (
            _nome_dimensao(dados.get("SpawnDimension")),
            dados["SpawnX"],
            dados["SpawnZ"],
        )
    return None


def _mochilas(save: Path) -> Counter[str]:
    """Conteúdo das mochilas do Sophisticated Backpacks, guardado fora do jogador."""
    total: Counter[str] = Counter()
    for arquivo in (save / "data").rglob("sophisticatedbackpacks*.dat"):
        total += contar_itens(ler_arquivo(arquivo))
    return total


def ler_jogador(save: Path) -> Jogador:
    """Lê o jogador que entrou no mundo por último."""
    pasta = _primeira_pasta(save, "players/data", "playerdata")
    arquivos = list(pasta.glob("*.dat")) if pasta else []
    if not arquivos:
        raise LookupError(f"O mundo {save.name} ainda não tem dados de jogador.")
    arquivo = max(arquivos, key=lambda a: a.stat().st_mtime)
    dados = ler_arquivo(arquivo)

    inventario = dados.get("Inventory", [])
    # Antes do Minecraft 1.21.5, armadura e mão secundária ficavam no inventário.
    vestidos = [i for i in inventario if not 0 <= i.get("Slot", 0) < 36]
    bolso = [i for i in inventario if 0 <= i.get("Slot", 0) < 36]
    vestidos += list(dados.get("equipment", {}).values())
    anexos = dados.get("neoforge:attachments") or dados.get("ForgeCaps") or {}
    acessorios = [
        anexos.get("curios:inventory"),
        anexos.get("accessories:inventory_holder"),
    ]
    carregados = {
        "inventário": contar_itens(bolso),
        "equipado": contar_itens(vestidos),
        "acessórios": contar_itens(acessorios),
        "mochilas": _mochilas(save),
        "baú do End": contar_itens(dados.get("EnderItems", [])),
    }
    x, y, z = (round(c) for c in dados["Pos"])
    return Jogador(
        uuid=arquivo.stem,
        dimensao=_nome_dimensao(dados.get("Dimension")),
        posicao=(x, y, z),
        renascimento=_renascimento(dados),
        vida=round(dados.get("Health", 0), 1),
        fome=dados.get("foodLevel", 0),
        nivel=dados.get("XpLevel", 0),
        modo=_MODOS.get(dados.get("playerGameType", 0), "desconhecido"),
        carregados={lugar: itens for lugar, itens in carregados.items() if itens},
    )


def _dia(save: Path, nivel: dict[str, Any]) -> int | None:
    if "DayTime" in nivel:
        return int(nivel["DayTime"]) // _TICKS_POR_DIA
    # A partir do Minecraft 26.1, cada dimensão tem o seu relógio em um arquivo separado.
    try:
        relogios = ler_arquivo(save / "data/minecraft/world_clocks.dat")["data"]
        return int(relogios["minecraft:overworld"]["total_ticks"]) // _TICKS_POR_DIA
    except (OSError, KeyError):
        return None


def ler_tempo(save: Path, uuid: str) -> Tempo:
    """Lê a versão do jogo, o dia do mundo e as horas jogadas."""
    nivel = ler_arquivo(save / "level.dat")["Data"]
    pasta = _primeira_pasta(save, "players/stats", "stats")
    gerais: dict[str, int] = {}
    if pasta and (pasta / f"{uuid}.json").is_file():
        estatisticas = json.loads((pasta / f"{uuid}.json").read_text("utf-8"))
        gerais = estatisticas.get("stats", {}).get("minecraft:custom", {})
    ticks = gerais.get("minecraft:play_time")
    return Tempo(
        versao=nivel.get("Version", {}).get("Name", "desconhecida"),
        dia=_dia(save, nivel),
        horas_jogadas=round(ticks / _TICKS_POR_HORA, 1) if ticks is not None else None,
        mortes=gerais.get("minecraft:deaths", 0),
    )


def ler_conquistas(save: Path, uuid: str) -> list[tuple[str, str]]:
    """Lista as conquistas completas como (data, identificador), da mais nova à mais antiga."""
    pasta = _primeira_pasta(save, "players/advancements", "advancements")
    arquivo = pasta / f"{uuid}.json" if pasta else None
    if arquivo is None or not arquivo.is_file():
        return []
    feitas = [
        (max(dados.get("criteria", {}).values(), default=""), ident)
        for ident, dados in json.loads(arquivo.read_text("utf-8")).items()
        if isinstance(dados, dict) and dados.get("done") and ":recipes/" not in ident
    ]
    return sorted(feitas, reverse=True)
