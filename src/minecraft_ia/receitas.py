"""Interpreta receitas de qualquer mod: o que entra, o que sai e em que quantidade."""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

_CHAVE_DE_SAIDA = re.compile(r"result|output|product(?!ive)|^drops$", re.IGNORECASE)
_CHAVE_DE_ITEM = re.compile(
    r"item|ingredient|input|reagent|base|addition|template|cast|catalyst|material|result|output",
    re.IGNORECASE,
)
_IDENTIFICADOR = re.compile(r"#?[a-z0-9_.\-]+:[a-z0-9_./\-]+")
_CHAVES_DE_FLUIDO = ("fluid", "fluid_tag", "chemical", "gas")
_IGNORADAS = {
    "type",
    "category",
    "group",
    "conditions",
    "neoforge:conditions",
    "fabric:load_conditions",
    "bookshelf:load_conditions",
    "components",
    "nbt",
    "show_notification",
    "pattern",
}


@dataclass(frozen=True)
class Parte:
    """Um ingrediente ou resultado: qualquer uma das opções, em certa quantidade.

    As opções são identificadores de itens; tags começam com "#" e fluidos com "fluido:".
    """

    opcoes: tuple[str, ...]
    quantidade: int = 1


@dataclass(frozen=True)
class Receita:
    """Uma receita já interpretada."""

    ident: str
    tipo: str
    entradas: tuple[Parte, ...]
    saidas: tuple[Parte, ...]
    dados: dict[str, Any]


def _quantidade(dados: dict[str, Any]) -> int:
    for chave in ("count", "amount"):
        valor = dados.get(chave)
        if isinstance(valor, int | float) and valor >= 1:
            return int(valor)
    return 1


def _opcao(dados: dict[str, Any]) -> str | None:
    """Identificador citado diretamente em um objeto, se houver."""
    for chave in _CHAVES_DE_FLUIDO:
        if isinstance(dados.get(chave), str):
            return f"fluido:{dados[chave]}"
    if isinstance(dados.get("tag"), str):
        return f"#{dados['tag']}"
    for chave in ("item", "id"):
        valor = dados.get(chave)
        if isinstance(valor, str) and _IDENTIFICADOR.fullmatch(valor):
            return valor
    return None


def _partes(valor: Any, chave: str, fator: int = 1) -> Iterator[Parte]:
    """Percorre um trecho da receita e devolve cada ingrediente ou resultado."""
    if isinstance(valor, str):
        if _CHAVE_DE_ITEM.search(chave) and _IDENTIFICADOR.fullmatch(valor):
            yield Parte((valor,), fator)
    elif isinstance(valor, list):
        filhos = [list(_partes(filho, chave)) for filho in valor]
        # Em "ingredient", uma lista traz alternativas; nas demais chaves, itens somados.
        if chave == "ingredient" and all(len(f) == 1 and f[0].quantidade == 1 for f in filhos):
            opcoes = tuple(opcao for filho in filhos for opcao in filho[0].opcoes)
            if opcoes:
                yield Parte(opcoes, fator)
        else:
            for filho in filhos:
                for parte in filho:
                    yield Parte(parte.opcoes, parte.quantidade * fator)
    elif isinstance(valor, dict):
        opcao = _opcao(valor)
        if opcao is not None:
            yield Parte((opcao,), _quantidade(valor) * fator)
            return
        interno = next(
            (c for c in ("ingredient", "item", "stack") if isinstance(valor.get(c), dict | list)),
            None,
        )
        if interno is not None:
            yield from _partes(valor[interno], "ingredient", _quantidade(valor) * fator)
            return
        for nome, filho in valor.items():
            if nome not in _IGNORADAS:
                yield from _partes(filho, nome, fator)


def _juntar(partes: Iterator[Parte]) -> tuple[Parte, ...]:
    """Soma as partes repetidas."""
    total: Counter[tuple[str, ...]] = Counter()
    for parte in partes:
        total[parte.opcoes] += parte.quantidade
    return tuple(Parte(opcoes, quantidade) for opcoes, quantidade in total.items())


def _do_padrao(dados: dict[str, Any]) -> Iterator[Parte]:
    """Conta os ingredientes de uma receita com desenho na bancada."""
    simbolos = Counter("".join(str(linha) for linha in dados["pattern"]))
    for simbolo, ingrediente in dados["key"].items():
        if simbolos[simbolo]:
            yield from _partes(ingrediente, "ingredient", simbolos[simbolo])


def interpretar_receita(ident: str, dados: dict[str, Any]) -> Receita:
    """Separa ingredientes e resultados de uma receita em JSON."""
    entradas: list[Parte] = []
    saidas: list[Parte] = []
    com_padrao = isinstance(dados.get("pattern"), list) and isinstance(dados.get("key"), dict)
    if com_padrao:
        entradas.extend(_do_padrao(dados))
    for chave, valor in dados.items():
        if chave in _IGNORADAS or (com_padrao and chave == "key"):
            continue
        destino = saidas if _CHAVE_DE_SAIDA.search(chave) else entradas
        destino.extend(_partes(valor, chave))
    tipo = str(dados.get("type", ""))
    return Receita(
        ident=ident,
        tipo=tipo if ":" in tipo else f"minecraft:{tipo}",
        entradas=_juntar(iter(entradas)),
        saidas=_juntar(iter(saidas)),
        dados=dados,
    )


def condicoes_atendidas(dados: dict[str, Any], mods: set[str]) -> bool:
    """Avalia as condições de carregamento de uma receita lida direto de um mod.

    Condições desconhecidas são consideradas atendidas.
    """
    condicoes = dados.get("neoforge:conditions", dados.get("conditions", []))
    if not isinstance(condicoes, list):
        return True
    return all(_condicao(c, mods) is not False for c in condicoes if isinstance(c, dict))


def _condicao(condicao: dict[str, Any], mods: set[str]) -> bool | None:
    tipo = str(condicao.get("type", "")).rsplit(":", 1)[-1]
    if tipo == "mod_loaded":
        return str(condicao.get("modid", "")) in mods
    if tipo == "false":
        return False
    if tipo == "not" and isinstance(condicao.get("value"), dict):
        valor = _condicao(condicao["value"], mods)
        return None if valor is None else not valor
    if tipo in ("and", "or"):
        valores = [_condicao(c, mods) for c in condicao.get("values", []) if isinstance(c, dict)]
        decisivo = tipo == "or"
        if decisivo in valores:
            return decisivo
        return None if None in valores else not decisivo
    return None
