"""Linha de comando do projeto."""

import argparse
import io
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from .consultas import Consultas
from .instalador import desinstalar, instalar

_RAIZ = Path(__file__).resolve().parents[2]


def main() -> None:
    """Executa o servidor ou um dos comandos de apoio."""
    load_dotenv(_RAIZ / ".env")
    analisador = argparse.ArgumentParser(
        prog="minecraft-ia", description="Conecta o Claude ao seu mundo de Minecraft."
    )
    analisador.add_argument(
        "comando",
        nargs="?",
        default="servidor",
        choices=["servidor", "diagnostico", "instalar", "desinstalar"],
        help="servidor (padrão, usado pelo Claude), diagnostico, instalar ou desinstalar",
    )
    comando = analisador.parse_args().comando
    if comando == "servidor":
        # Importado aqui para que os outros comandos abram mais rápido.
        from .servidor import criar_servidor

        criar_servidor().run()
        return
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if comando == "diagnostico":
            consultas = Consultas(os.environ.get("MINECRAFT_IA_MUNDO", ""))
            print(json.dumps(consultas.situacao(), ensure_ascii=False, indent=2))
        elif comando == "instalar":
            for arquivo in instalar():
                print(f"Conectado ao Claude: {arquivo}")
        else:
            for arquivo in desinstalar():
                print(f"Removido do Claude: {arquivo}")
    except (LookupError, ValueError, OSError) as erro:
        sys.exit(f"Erro: {erro}")
