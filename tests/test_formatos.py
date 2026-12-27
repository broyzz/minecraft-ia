"""Testa os leitores de texto e as diferenças entre versões."""

from pathlib import Path

import pytest

from minecraft_ia.missoes import ler_progresso
from minecraft_ia.snbt import interpretar


def test_snbt() -> None:
    """Lê SNBT sem vírgulas, com sufixos numéricos e vetores tipados."""
    texto = '{ a: 1b\n b: [ "x" "y\\"z" ]\n c: [I; 1, 2]\n d: 2.5d\n e.f: true\n g: { } }'
    assert interpretar(texto) == {
        "a": 1,
        "b": ["x", 'y"z'],
        "c": [1, 2],
        "d": 2.5,
        "e.f": True,
        "g": {},
    }


def test_json5() -> None:
    """Lê JSON5 com comentários e vírgula no final."""
    assert interpretar("{ // nota\n a: 'b', \"c\": [1,], }") == {"a": "b", "c": [1]}


@pytest.mark.parametrize("texto", ["{ a: ", "{ a 1 }", "]", '"aberto'])
def test_texto_invalido(texto: str) -> None:
    """Textos incompletos geram um erro claro."""
    with pytest.raises(ValueError, match=r".+"):
        interpretar(texto)


def test_progresso_com_identificador_decimal(tmp_path: Path) -> None:
    """Versões novas do FTB Quests gravam os identificadores em decimal."""
    (tmp_path / "ftbquests").mkdir()
    (tmp_path / "ftbquests/eu.json5").write_text('{ completed: { "255": 1, "-1": 1 } }')
    assert ler_progresso(tmp_path, "eu").concluidos == {"00000000000000FF", "F" * 16}
