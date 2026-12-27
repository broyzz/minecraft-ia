"""Extrai pilhas de itens de estruturas NBT de qualquer mod."""

from collections import Counter
from typing import Any

# Chaves com itens que não estão guardados ali: trocas de aldeões, saques futuros,
# melhorias instaladas, cópias usadas só para desenhar o bloco e configurações.
_IGNORADAS = {
    "components",
    "config",
    "crop",
    "offers",
    "recipesused",
    "renderinfo",
    "server_data",
    "settings",
    "shared_data",
    "spawndata",
    "spawnpotentials",
    "tag",
    "upgradeinventory",
    "villager",
    "workstation",
}


def _ignorar(chave: str) -> bool:
    minuscula = chave.lower()
    return minuscula in _IGNORADAS or "filter" in minuscula or "ghost" in minuscula


def _quantidade(objeto: dict[str, Any]) -> int | None:
    quantidade = objeto.get("count", objeto.get("Count"))
    return quantidade if isinstance(quantidade, int) else None


def _conteudo_interno(item: dict[str, Any]) -> list[Any]:
    """Itens guardados dentro de outro item, como em uma shulker box."""
    componentes = item.get("components") or {}
    etiqueta = item.get("tag") or {}
    return [
        componentes.get("minecraft:container"),
        componentes.get("minecraft:bundle_contents"),
        (etiqueta.get("BlockEntityTag") or {}).get("Items"),
    ]


def contar_itens(objeto: Any) -> Counter[str]:
    """Soma, por identificador, todos os itens guardados em uma estrutura NBT."""
    total: Counter[str] = Counter()
    pendentes = [objeto]
    while pendentes:
        atual = pendentes.pop()
        if isinstance(atual, list):
            pendentes.extend(atual)
        elif isinstance(atual, dict):
            ident, quantidade = atual.get("id"), _quantidade(atual)
            if isinstance(ident, str) and ":" in ident and quantidade is not None:
                if quantidade > 0 and ident != "minecraft:air":
                    total[ident] += quantidade
                    pendentes.extend(_conteudo_interno(atual))
            else:
                pendentes.extend(v for k, v in atual.items() if not _ignorar(k))
    return total
