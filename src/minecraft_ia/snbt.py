"""Leitor tolerante de SNBT e JSON5, os formatos de texto usados pelo FTB Quests."""

import re
from typing import Any

_TOKENS = re.compile(
    r"""\s+|//[^\n]*|/\*.*?\*/"""
    r"""|(?P<texto>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
    r"""|(?P<sinal>[{}\[\]:,;])"""
    r"""|(?P<solto>[^\s{}\[\]:,;"']+)""",
    re.DOTALL,
)
_INTEIRO = re.compile(r"[-+]?\d+[bslBSL]?")
_DECIMAL = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?[fdFD]?")
_ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.DOTALL)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}


def _sem_escape(achado: re.Match[str]) -> str:
    codigo = achado[1]
    if len(codigo) == 5:
        return chr(int(codigo[1:], 16))
    return _ESCAPES.get(codigo, codigo)


def _converter_solto(texto: str) -> Any:
    if texto in ("true", "false"):
        return texto == "true"
    if texto == "null":
        return None
    if _INTEIRO.fullmatch(texto):
        return int(texto.rstrip("bslBSL"))
    if _DECIMAL.fullmatch(texto):
        return float(texto.rstrip("fdFD"))
    return texto


class _Analisador:
    def __init__(self, texto: str) -> None:
        self._tokens: list[tuple[str, str]] = []
        pos = 0
        while pos < len(texto):
            achado = _TOKENS.match(texto, pos)
            if achado is None:
                raise ValueError(f"Caractere inesperado na posição {pos}")
            if achado.lastgroup:
                self._tokens.append((achado.lastgroup, achado[0]))
            pos = achado.end()
        self._i = 0

    def _proximo(self) -> tuple[str, str]:
        if self._i >= len(self._tokens):
            raise ValueError("O texto terminou antes do esperado")
        self._i += 1
        return self._tokens[self._i - 1]

    def _espiar(self) -> str:
        return self._tokens[self._i][1] if self._i < len(self._tokens) else ""

    def _pular_separadores(self) -> None:
        while self._espiar() in (",", ";"):
            self._i += 1

    def valor(self) -> Any:
        grupo, bruto = self._proximo()
        if grupo == "texto":
            return _ESCAPE.sub(_sem_escape, bruto[1:-1])
        if grupo == "solto":
            return _converter_solto(bruto)
        if bruto == "{":
            return self._objeto()
        if bruto == "[":
            return self._lista()
        raise ValueError(f"Símbolo inesperado: {bruto}")

    def _objeto(self) -> dict[str, Any]:
        objeto: dict[str, Any] = {}
        self._pular_separadores()
        while self._espiar() != "}":
            grupo, bruto = self._proximo()
            chave = _ESCAPE.sub(_sem_escape, bruto[1:-1]) if grupo == "texto" else bruto
            if self._proximo()[1] != ":":
                raise ValueError(f"Faltou ':' depois de {chave}")
            objeto[chave] = self.valor()
            self._pular_separadores()
        self._proximo()
        return objeto

    def _lista(self) -> list[Any]:
        # Vetores tipados têm um prefixo, como em [I; 1, 2].
        if self._espiar() in ("B", "I", "L") and self._tokens[self._i + 1][1] == ";":
            self._i += 2
        lista: list[Any] = []
        self._pular_separadores()
        while self._espiar() != "]":
            lista.append(self.valor())
            self._pular_separadores()
        self._proximo()
        return lista


def interpretar(texto: str) -> Any:
    """Converte um texto SNBT, JSON ou JSON5 em objetos Python."""
    return _Analisador(texto.lstrip("\ufeff")).valor()
