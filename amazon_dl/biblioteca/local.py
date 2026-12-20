"""Manutenção local que não depende da conta: scan/stats/duplicates."""

from __future__ import annotations

import hashlib
import os
from collections import defaultdict

EXTENSOES = (".flac", ".m4a", ".mp3", ".ogg", ".opus")


def listar_audio(raiz: str) -> list[str]:
    achados: list[str] = []
    for pasta, _sub, arquivos in os.walk(raiz):
        for nome in sorted(arquivos):
            if nome.lower().endswith(EXTENSOES):
                achados.append(os.path.join(pasta, nome))
    return sorted(achados)


def stats(raiz: str) -> dict[str, object]:
    arquivos = listar_audio(raiz)
    total = sum(os.path.getsize(c) for c in arquivos)
    return {"arquivos": len(arquivos), "bytes": total, "pasta": raiz}


def duplicatas(raiz: str) -> dict[str, list[str]]:
    """Duplicata por conteúdo (MD5), sem apagar nada."""
    por_hash: dict[str, list[str]] = defaultdict(list)
    for caminho in listar_audio(raiz):
        h = hashlib.md5()
        with open(caminho, "rb") as fh:
            for bloco in iter(lambda: fh.read(1 << 20), b""):
                h.update(bloco)
        por_hash[h.hexdigest()].append(caminho)
    return {h: cs for h, cs in por_hash.items() if len(cs) > 1}
