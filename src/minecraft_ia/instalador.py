"""Conecta o servidor ao aplicativo do Claude para computador."""

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

NOME = "minecraft-ia"
_ARQUIVO = "claude_desktop_config.json"


def arquivos_de_configuracao() -> list[Path]:
    """Encontra os arquivos de configuração do Claude já existentes."""
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    candidatos = [
        *local.glob(f"Claude-Data/*/{_ARQUIVO}"),
        *local.glob(f"Packages/*Claude*/LocalCache/Roaming/Claude/{_ARQUIVO}"),
        roaming / "Claude" / _ARQUIVO,
    ]
    return [arquivo for arquivo in candidatos if arquivo.is_file()]


def comando() -> dict[str, Any]:
    """Comando que o Claude executa para ligar o servidor."""
    return {"command": sys.executable, "args": ["-m", "minecraft_ia"]}


def _gravar(arquivo: Path, dados: dict[str, Any]) -> None:
    momento = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    shutil.copy2(arquivo, arquivo.with_name(f"{arquivo.name}.{momento}.bak"))
    temporario = arquivo.with_name(f"{arquivo.name}.minecraft-ia.tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), "utf-8")
    temporario.replace(arquivo)


def _ler(arquivo: Path) -> dict[str, Any]:
    dados = json.loads(arquivo.read_text("utf-8-sig") or "{}")
    if not isinstance(dados, dict) or not isinstance(dados.get("mcpServers", {}), dict):
        raise ValueError(f"Formato inesperado em {arquivo}; nada foi alterado.")
    return dados


def instalar(arquivos: list[Path] | None = None) -> list[Path]:
    """Adiciona o servidor à configuração, preservando o resto e guardando uma cópia."""
    alvos = arquivos if arquivos is not None else arquivos_de_configuracao()
    if not alvos:
        raise LookupError("Configuração do Claude não encontrada. Abra o aplicativo uma vez.")
    for arquivo in alvos:
        dados = _ler(arquivo)
        servidores = dados.setdefault("mcpServers", {})
        if servidores.get(NOME) != comando():
            servidores[NOME] = comando()
            _gravar(arquivo, dados)
    return alvos


def desinstalar(arquivos: list[Path] | None = None) -> list[Path]:
    """Remove só este servidor da configuração."""
    alterados = []
    for arquivo in arquivos if arquivos is not None else arquivos_de_configuracao():
        dados = _ler(arquivo)
        if dados.get("mcpServers", {}).pop(NOME, None) is not None:
            _gravar(arquivo, dados)
            alterados.append(arquivo)
    return alterados
