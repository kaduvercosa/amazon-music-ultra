"""Manutenção local que não depende da conta.

Scan/stats/duplicates/inspect/artists/cleanup/organize/tags/sync-db/retry
operam só sobre arquivos locais. Link quebrado nunca derruba a varredura:
candidato só entra se apontar para arquivo regular acessível.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from collections import Counter, defaultdict

EXTENSOES = (".flac", ".m4a", ".mp3", ".ogg", ".opus")
TEMPORARIOS = (".part", ".tmp", ".download", ".crdownload")
_CAMPOS_MULTI = ("ARTIST", "ALBUMARTIST", "COMPOSER", "GENRE")


def listar_audio(raiz: str) -> list[str]:
    """Áudios sob ``raiz`` (ou a própria ``raiz``, se for um arquivo)."""
    if os.path.isfile(raiz):
        return [raiz] if raiz.lower().endswith(EXTENSOES) else []
    achados: list[str] = []
    for pasta, _sub, arquivos in os.walk(raiz):
        for nome in sorted(arquivos):
            caminho = os.path.join(pasta, nome)
            if nome.lower().endswith(EXTENSOES) and os.path.isfile(caminho):
                achados.append(caminho)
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


def _tags(caminho: str) -> dict[str, list[str]]:
    """Tags em chaves minúsculas; {} se formato não reconhecido."""
    from mutagen import File

    audio = File(caminho, easy=True)
    if audio is None or audio.tags is None:
        return {}
    return {str(k).lower(): [str(v) for v in valores] for k, valores in audio.tags.items()}


def _primeira(tags: dict[str, list[str]], *chaves: str) -> str:
    for chave in chaves:
        valores = [v.strip() for v in tags.get(chave, []) if v.strip()]
        if valores:
            return valores[0]
    return ""


def inspecionar(caminho: str) -> dict[str, object]:
    """Propriedades reais de um arquivo; erro claro se ilegível."""
    from mutagen import File

    if not os.path.isfile(caminho):
        raise ValueError(f"arquivo não encontrado: {caminho}")
    audio = File(caminho, easy=False)
    if audio is None:
        raise ValueError(f"formato de áudio não reconhecido: {caminho}")
    tags = _tags(caminho)
    info = audio.info
    return {
        "caminho": caminho,
        "formato": os.path.splitext(caminho)[1].lower().lstrip("."),
        "artista": _primeira(tags, "artist", "albumartist"),
        "titulo": _primeira(tags, "title"),
        "album": _primeira(tags, "album"),
        "codec": str(getattr(info, "codec", "") or ""),
        "sample_rate": getattr(info, "sample_rate", None),
        "bit_depth": getattr(info, "bits_per_sample", None),
        "bitrate": getattr(info, "bitrate", None),
        "duracao": getattr(info, "length", None),
        "tem_letra": bool(_primeira(tags, "lyrics", "unsyncedlyrics")),
    }


def artistas(raiz: str) -> list[tuple[str, int]]:
    """Artistas da biblioteca pelas tags, com contagem de faixas."""
    contagem: Counter[str] = Counter()
    for caminho in listar_audio(raiz):
        artista = _primeira(_tags(caminho), "albumartist", "artist") or "(sem artista)"
        contagem[artista] += 1
    return sorted(contagem.items(), key=lambda item: (-item[1], item[0].lower()))


def limpeza(raiz: str, *, apagar: bool = False) -> dict[str, list[str]]:
    """Temporários de download e pastas vazias; só apaga com ``apagar``."""
    temporarios: list[str] = []
    for pasta, _sub, arquivos in os.walk(raiz):
        for nome in sorted(arquivos):
            caminho = os.path.join(pasta, nome)
            if nome.lower().endswith(TEMPORARIOS) and os.path.isfile(caminho):
                temporarios.append(caminho)
    vazias: list[str] = []
    for pasta, subpastas, arquivos in os.walk(raiz, topdown=False):
        if os.path.abspath(pasta) == os.path.abspath(raiz):
            continue
        restantes = [a for a in arquivos if os.path.join(pasta, a) not in temporarios]
        if not restantes and not [s for s in subpastas if os.path.join(pasta, s) not in vazias]:
            vazias.append(pasta)
    if apagar:
        for caminho in temporarios:
            os.remove(caminho)
        for pasta in vazias:
            os.rmdir(pasta)
    return {"temporarios": temporarios, "pastas_vazias": vazias}


def _nome_seguro(texto: str) -> str:
    return re.sub(r'[/\\:*?"<>|]', "／", texto).strip(" .")


def organizar(raiz: str, *, dry_run: bool = False) -> tuple[list[tuple[str, str]], list[str]]:
    """Move para ``Artista/Álbum/NN. Título`` pelas tags, sem sobrescrever."""
    movidos: list[tuple[str, str]] = []
    erros: list[str] = []
    for caminho in listar_audio(raiz):
        tags = _tags(caminho)
        artista = _nome_seguro(_primeira(tags, "albumartist", "artist"))
        album = _nome_seguro(_primeira(tags, "album"))
        titulo = _nome_seguro(_primeira(tags, "title"))
        if not (artista and album and titulo):
            erros.append(f"{caminho}: tags insuficientes (artista/álbum/título)")
            continue
        numero = _primeira(tags, "tracknumber").split("/")[0].strip()
        prefixo = f"{int(numero):02d}. " if numero.isdigit() else ""
        destino = os.path.join(
            raiz, artista, album, prefixo + titulo + os.path.splitext(caminho)[1].lower()
        )
        if os.path.abspath(destino) == os.path.abspath(caminho):
            continue
        if os.path.exists(destino):
            erros.append(f"{caminho}: destino já existe: {destino}")
            continue
        movidos.append((caminho, destino))
        if not dry_run:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.move(caminho, destino)
    return movidos, erros


def normalizar_tags(
    raiz: str, *, dry_run: bool = False, multi: bool = False
) -> tuple[int, list[str]]:
    """Retag local FLAC: multi-tags (se ligado) e valores vazios fora.

    Nunca apaga valor existente com vazio: só remove chave cujo valor já
    está vazio e só divide campo quando multi-tags está ligado.
    """
    alterados = 0
    erros: list[str] = []
    for caminho in listar_audio(raiz):
        if not caminho.lower().endswith(".flac"):
            continue
        from mutagen.flac import FLAC

        try:
            audio = FLAC(caminho)
        except Exception as exc:  # arquivo ilegível não derruba o lote
            erros.append(f"{caminho}: {exc}")
            continue
        mudou = False
        for chave in list(audio.keys()):
            valores = list(audio[chave])
            limpos = [v.strip() for v in valores if v and v.strip()]
            if multi and chave.upper() in _CAMPOS_MULTI:
                limpos = [p.strip() for v in limpos for p in v.split(";") if p.strip()]
            if limpos != valores:
                mudou = True
                if limpos:
                    audio[chave] = limpos
                else:
                    del audio[chave]
        if mudou:
            alterados += 1
            if not dry_run:
                audio.save()
    return alterados, erros


def indice_local(raiz: str) -> list[dict[str, object]]:
    """Índice da biblioteca para o sync-db (caminho, tamanho e tags)."""
    entradas: list[dict[str, object]] = []
    for caminho in listar_audio(raiz):
        tags = _tags(caminho)
        entradas.append(
            {
                "caminho": caminho,
                "bytes": os.path.getsize(caminho),
                "artista": _primeira(tags, "albumartist", "artist"),
                "titulo": _primeira(tags, "title"),
                "album": _primeira(tags, "album"),
                "isrc": _primeira(tags, "isrc"),
                "asin": _primeira(tags, "amazon_asin"),
            }
        )
    return entradas


def pendencias_retry(raiz: str) -> list[str]:
    """Linhas dos ``.missing.txt`` sob a pasta (incompletos conhecidos)."""
    pendencias: list[str] = []
    for pasta, _sub, arquivos in os.walk(raiz):
        for nome in sorted(arquivos):
            if nome.endswith(".missing.txt"):
                caminho = os.path.join(pasta, nome)
                with open(caminho, encoding="utf-8", errors="replace") as fh:
                    pendencias.extend(linha.strip() for linha in fh if linha.strip())
    return pendencias


def gravar_lrc_embutido(caminho: str) -> bool:
    """Grava ``.lrc`` ao lado a partir da letra embutida, se houver."""
    letra = _primeira(_tags(caminho), "lyrics", "unsyncedlyrics")
    if not letra:
        return False
    destino = os.path.splitext(caminho)[0] + ".lrc"
    if os.path.isfile(destino):
        return False
    with open(destino, "w", encoding="utf-8") as fh:
        fh.write(letra + "\n")
    return True
