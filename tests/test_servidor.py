"""Testa o servidor pelo mesmo protocolo que o Claude usa."""

import asyncio
from pathlib import Path

import pytest
from mcp import Client

from minecraft_ia.servidor import criar_servidor


def test_ferramentas_pelo_protocolo(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """O cliente lista as ferramentas, recebe dados e vê mensagens de erro claras."""
    monkeypatch.setattr("minecraft_ia.mundos._pastas_padrao", lambda: [pasta])

    async def conversar() -> None:
        async with Client(criar_servidor()) as cliente:
            ferramentas = (await cliente.list_tools()).tools
            assert len(ferramentas) == 14
            escrevem = [
                f.name for f in ferramentas if not (f.annotations and f.annotations.read_only_hint)
            ]
            assert escrevem == ["configurar"]
            antes = await cliente.call_tool("situacao_atual", {})
            assert antes.is_error
            assert "qual é a pasta do modpack" in str(antes.content)
            pasta_do_modpack = str(pasta / "atm10")
            guardado = await cliente.call_tool("configurar", {"pasta_do_modpack": pasta_do_modpack})
            assert not guardado.is_error
            certo = await cliente.call_tool("situacao_atual", {})
            assert not certo.is_error
            assert certo.structured_content
            assert certo.structured_content["mundo"] == "Teste"
            errado = await cliente.call_tool("selecionar_mundo", {"nome": "inexistente"})
            assert errado.is_error
            assert "Nenhum mundo encontrado" in str(errado.content)

    asyncio.run(conversar())
