"""Leitor do formato binário NBT, usado pelo Minecraft em saves e mapas."""

import gzip
import struct
from pathlib import Path
from typing import Any

_ESCALARES = {1: ">b", 2: ">h", 3: ">i", 4: ">q", 5: ">f", 6: ">d"}
_VETORES = {7: ("b", 1), 11: ("i", 4), 12: ("q", 8)}
_TEXTO, _LISTA, _COMPOSTO = 8, 9, 10


class LeitorNbt:
    """Lê valores NBT em sequência a partir de um bloco de bytes."""

    def __init__(self, dados: bytes, posicao: int = 0) -> None:
        self._dados = dados
        self._pos = posicao

    def _escalar(self, formato: str) -> Any:
        valor = struct.unpack_from(formato, self._dados, self._pos)[0]
        self._pos += struct.calcsize(formato)
        return valor

    def _texto(self) -> str:
        tamanho = self._escalar(">H")
        bruto = self._dados[self._pos : self._pos + tamanho]
        self._pos += tamanho
        return bruto.decode("utf-8", "replace")

    def valor(self, tipo: int) -> Any:
        """Lê o próximo valor, do tipo NBT informado."""
        if tipo in _ESCALARES:
            return self._escalar(_ESCALARES[tipo])
        if tipo == _TEXTO:
            return self._texto()
        if tipo == _COMPOSTO:
            composto: dict[str, Any] = {}
            while filho := self._escalar(">b"):
                nome = self._texto()
                composto[nome] = self.valor(filho)
            return composto
        if tipo == _LISTA:
            filho = self._escalar(">b")
            quantidade = self._escalar(">i")
            return [self.valor(filho) for _ in range(quantidade)]
        if tipo in _VETORES:
            codigo, largura = _VETORES[tipo]
            quantidade = self._escalar(">i")
            vetor = struct.unpack_from(f">{quantidade}{codigo}", self._dados, self._pos)
            self._pos += quantidade * largura
            return vetor
        raise ValueError(f"Tipo NBT desconhecido: {tipo}")

    def raiz(self) -> dict[str, Any]:
        """Lê a etiqueta raiz de um arquivo NBT."""
        tipo = self._escalar(">b")
        if tipo != _COMPOSTO:
            raise ValueError("O arquivo não começa com um composto NBT")
        self._texto()
        resultado: dict[str, Any] = self.valor(tipo)
        return resultado


def ler_arquivo(caminho: Path) -> dict[str, Any]:
    """Lê um arquivo NBT, compactado com gzip ou não."""
    dados = caminho.read_bytes()
    if dados[:2] == b"\x1f\x8b":
        dados = gzip.decompress(dados)
    return LeitorNbt(dados).raiz()
