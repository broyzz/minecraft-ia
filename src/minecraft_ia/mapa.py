"""Procura recipientes com itens nos arquivos de região (.mca) do mundo."""

import gzip
import math
import struct
import zlib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .itens import contar_itens
from .nbt import LeitorNbt

_SETOR = 4096
_CABECALHO = 2 * _SETOR
# Etiquetas procuradas direto nos bytes: evita interpretar os blocos do mapa inteiro.
_MARCA_BLOCOS = b"\x09\x00\x0eblock_entities"
_MARCA_TEMPO = b"\x04\x00\x0dInhabitedTime"
_LISTA = 9

# Blocos que guardam saque de estruturas ou criaturas, e não itens do jogador.
_BLOCOS_IGNORADOS = {
    "minecraft:decorated_pot",
    "minecraft:mob_spawner",
    "minecraft:trial_spawner",
    "minecraft:vault",
    "apotheosis:boss_spawner",
}

RAIO_BASE = 48
RAIO_GRUPO = 16
MINIMO_GRUPO = 4
# Dez minutos de presença por perto; abaixo disso o jogador só passou pelo lugar.
TEMPO_MINIMO = 12_000


@dataclass(frozen=True)
class Recipiente:
    """Um bloco que guarda itens."""

    bloco: str
    dimensao: str
    x: int
    y: int
    z: int
    tempo_perto: int
    itens: Counter[str]

    def distancia(self, x: float, z: float) -> float:
        """Distância horizontal até um ponto, em blocos."""
        return math.dist((self.x, self.z), (x, z))


@dataclass
class ResultadoMapa:
    """Recipientes encontrados e pedaços do mapa que não puderam ser lidos."""

    recipientes: list[Recipiente]
    falhas: int


def pastas_de_regiao(save: Path) -> Iterator[tuple[str, Path]]:
    """Lista cada dimensão do mundo e a pasta das suas regiões."""
    antigas = {
        "minecraft:overworld": save / "region",
        "minecraft:the_nether": save / "DIM-1/region",
        "minecraft:the_end": save / "DIM1/region",
    }
    for dimensao, pasta in antigas.items():
        if pasta.is_dir():
            yield dimensao, pasta
    raiz = save / "dimensions"
    for pasta in raiz.glob("*/**/region"):
        espaco, *caminho = pasta.parent.relative_to(raiz).parts
        yield f"{espaco}:{'/'.join(caminho)}", pasta


def _descompactar(tipo: int, dados: bytes) -> bytes:
    if tipo == 1:
        return gzip.decompress(dados)
    if tipo == 2:
        return zlib.decompress(dados)
    if tipo == 3:
        return dados
    raise ValueError(f"Compressão não suportada: {tipo}")


def _ler_chunk(dados: bytes, indice: int, arquivo: Path) -> bytes | None:
    setor = int.from_bytes(dados[indice * 4 : indice * 4 + 3], "big") * _SETOR
    if not setor:
        return None
    tamanho, tipo = struct.unpack_from(">IB", dados, setor)
    if tipo & 0x80:
        # Chunks grandes demais ficam em um arquivo separado.
        _, rx, rz, _ = arquivo.name.split(".")
        x, z = int(rx) * 32 + indice % 32, int(rz) * 32 + indice // 32
        externo = arquivo.with_name(f"c.{x}.{z}.mcc")
        return _descompactar(tipo & 0x7F, externo.read_bytes())
    return _descompactar(tipo, dados[setor + 5 : setor + 4 + tamanho])


def _blocos(chunk: bytes) -> tuple[int, list[dict[str, Any]]]:
    inicio = chunk.find(_MARCA_BLOCOS)
    if inicio < 0:
        return 0, []
    blocos = LeitorNbt(chunk, inicio + len(_MARCA_BLOCOS)).valor(_LISTA)
    marca = chunk.find(_MARCA_TEMPO)
    tempo = 0
    if marca >= 0:
        tempo = struct.unpack_from(">q", chunk, marca + len(_MARCA_TEMPO))[0]
    return tempo, blocos


def ler_regiao(arquivo: Path, dimensao: str) -> ResultadoMapa:
    """Lê todos os recipientes com itens de um arquivo de região."""
    resultado = ResultadoMapa([], 0)
    dados = arquivo.read_bytes()
    if len(dados) < _CABECALHO:
        return resultado
    for indice in range(1024):
        try:
            chunk = _ler_chunk(dados, indice, arquivo)
            tempo, blocos = _blocos(chunk) if chunk else (0, [])
        except (ValueError, OSError, struct.error, zlib.error, EOFError):
            resultado.falhas += 1
            continue
        for bloco in blocos:
            nome = str(bloco.get("id", ""))
            if (
                nome in _BLOCOS_IGNORADOS
                or nome.startswith("lootr:")
                or not {"x", "y", "z"} <= bloco.keys()
            ):
                continue
            itens = contar_itens({k: v for k, v in bloco.items() if k != "id"})
            if itens:
                resultado.recipientes.append(
                    Recipiente(nome, dimensao, bloco["x"], bloco["y"], bloco["z"], tempo, itens)
                )
    return resultado


class LeitorMapa:
    """Lê o mapa e relê somente as regiões que mudaram desde a última consulta."""

    def __init__(self) -> None:
        self._cache: dict[Path, tuple[tuple[int, int], ResultadoMapa]] = {}

    def ler(self, save: Path) -> ResultadoMapa:
        """Lista os recipientes com itens de todas as dimensões do mundo."""
        total = ResultadoMapa([], 0)
        for dimensao, pasta in pastas_de_regiao(save):
            for arquivo in pasta.glob("*.mca"):
                try:
                    estado = arquivo.stat()
                    versao = (estado.st_mtime_ns, estado.st_size)
                    guardado = self._cache.get(arquivo)
                    if guardado is None or guardado[0] != versao:
                        guardado = (versao, ler_regiao(arquivo, dimensao))
                        self._cache[arquivo] = guardado
                except OSError:
                    total.falhas += 1
                    continue
                total.recipientes.extend(guardado[1].recipientes)
                total.falhas += guardado[1].falhas
        return total


def separar_por_dono(
    recipientes: list[Recipiente], renascimento: tuple[str, float, float] | None
) -> tuple[list[Recipiente], list[Recipiente]]:
    """Separa os recipientes em "da base" e "talvez do jogador".

    O jogo não registra quem colocou um baú. A base é deduzida pela cama do jogador e
    por grupos de recipientes onde ele passou bastante tempo. Os demais lugares
    frequentados ficam como "talvez", e os outros são tratados como estruturas.
    """
    base: list[Recipiente] = []
    talvez: list[Recipiente] = []
    for atual in recipientes:
        if atual.tempo_perto < TEMPO_MINIMO:
            continue
        perto_da_cama = (
            renascimento is not None
            and atual.dimensao == renascimento[0]
            and atual.distancia(renascimento[1], renascimento[2]) <= RAIO_BASE
        )
        vizinhos = sum(
            outro.dimensao == atual.dimensao
            and outro.tempo_perto >= TEMPO_MINIMO
            and outro.distancia(atual.x, atual.z) <= RAIO_GRUPO
            for outro in recipientes
        )
        (base if perto_da_cama or vizinhos >= MINIMO_GRUPO else talvez).append(atual)
    return base, talvez
