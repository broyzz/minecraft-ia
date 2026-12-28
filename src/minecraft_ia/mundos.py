"""Localiza os mundos salvos em todos os launchers instalados."""

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Mundo:
    """Um mundo salvo e a instância de Minecraft à qual ele pertence."""

    save: Path
    instancia: Path
    salvo_em: float

    @property
    def nome(self) -> str:
        """Nome da pasta do mundo."""
        return self.save.name

    @property
    def modpack(self) -> str:
        """Nome do modpack, tirado do manifesto ou da pasta da instância."""
        try:
            manifesto = json.loads((self.instancia / "manifest.json").read_text("utf-8"))
            nome = f"{manifesto['name']} {manifesto.get('version', '')}".strip()
            if nome:
                return nome
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if self.instancia.name in ("minecraft", ".minecraft", "instance"):
            pai = self.instancia.parent.name
            return "Minecraft" if pai == "Roaming" else pai
        return self.instancia.name


def _pastas_padrao() -> list[Path]:
    """Pastas em que os launchers conhecidos guardam as instâncias."""
    casa = Path.home()
    roaming = Path(os.environ.get("APPDATA", casa / "AppData/Roaming"))
    local = Path(os.environ.get("LOCALAPPDATA", casa / "AppData/Local"))
    return [
        roaming / ".minecraft",
        roaming / ".sklauncher/instances",
        roaming / "PrismLauncher/instances",
        roaming / "ModrinthApp/profiles",
        roaming / "com.modrinth.theseus/profiles",
        roaming / "ATLauncher/instances",
        roaming / "gdlauncher_carbon/data/instances",
        local / ".ftba/instances",
        casa / ".ftba/instances",
        casa / "curseforge/minecraft/Instances",
        casa / "Documents/curseforge/minecraft/Instances",
    ]


def listar_mundos(pastas: list[Path] | None = None) -> list[Mundo]:
    """Lista os mundos encontrados, do salvo mais recentemente ao mais antigo."""
    encontrados: dict[Path, Mundo] = {}
    for raiz in pastas if pastas is not None else _pastas_padrao():
        for padrao in ("saves/*", "*/saves/*", "*/*/saves/*"):
            for save in raiz.glob(padrao):
                try:
                    salvo_em = (save / "level.dat").stat().st_mtime
                except OSError:
                    continue
                encontrados[save.resolve()] = Mundo(save, save.parent.parent, salvo_em)
    return sorted(encontrados.values(), key=lambda mundo: mundo.salvo_em, reverse=True)


def escolher_mundo(filtro: str, mundos: list[Mundo]) -> Mundo:
    """Escolhe o mundo mais recente que combina com o filtro.

    O filtro aceita parte do nome do mundo, do modpack ou do caminho do save.
    """
    termo = filtro.casefold().strip()
    exatos = [m for m in mundos if m.nome.casefold() == termo]
    parecidos = [m for m in mundos if termo in f"{m.nome} {m.modpack} {m.save}".casefold()]
    achados = exatos or parecidos
    if not achados:
        raise LookupError(f"Nenhum mundo encontrado com '{filtro}'.")
    return max(achados, key=lambda mundo: mundo.salvo_em)
