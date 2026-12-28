"""Testa o servidor pelo mesmo protocolo que o Claude usa."""

import asyncio
from pathlib import Path

import pytest
from mcp import Client

from minecraft_ia.servidor import criar_servidor


def test_ferramentas_pelo_protocolo(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """O cliente lista as ferramentas, recebe dados e vê mensagens de erro claras."""
    monkeypatch.setattr("minecraft_ia.mundos._pastas_padrao", lambda: [pasta])
    monkeypatch.setenv("MINECRAFT_IA_MUNDO", "")

    async def conversar() -> None:
        async with Client(criar_servidor()) as cliente:
            ferramentas = (await cliente.list_tools()).tools
            assert len(ferramentas) == 12
            assert all(f.annotations and f.annotations.read_only_hint for f in ferramentas)
            certo = await cliente.call_tool("situacao_atual", {})
            assert not certo.is_error
            assert certo.structured_content
            assert certo.structured_content["mundo"] == "Teste"
            errado = await cliente.call_tool("selecionar_mundo", {"nome": "inexistente"})
            assert errado.is_error
            assert "Nenhum mundo encontrado" in str(errado.content)

    asyncio.run(conversar())
