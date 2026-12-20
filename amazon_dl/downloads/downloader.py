"""Orquestração de download sobre o pool do ultra-core.

Mesmo contrato dos irmãos: workers fixos + fila limitada
(backpressure), ordem preservada, exceção por item sem derrubar o
lote, fatal/Ctrl+C encerrando sem item novo começar, dry-run sem
gravar nem disparar hook, existente pulado sem regravar.

Fluxo por faixa (desenho amzdl): manifesto DASH -> representação do
nível pedido (qualidade real dela) -> BaseURL inteira -> chave
Widevine do .wvd do usuário -> descriptografia CENC em Python puro
-> remux (FLAC/Opus/MP4/AC-4) -> tags/capa/.lrc -> arquivo final
atômico. A pasta do álbum nasce com a etiqueta da qualidade real das
representações (uniforme ``[FLAC 24/96]``, mista lista explícita até
3 e depois ``[FLAC misto]``); playlist não promete qualidade na pasta.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ultra_core.pool import run_pool

from amazon_dl.api.models import Faixa
from amazon_dl.configuracao.settings import Settings
from amazon_dl.downloads import cenc, remux, widevine
from amazon_dl.downloads.manifesto import Representacao, pssh_bytes, selecionar
from amazon_dl.letras.amazon import parse_letra
from amazon_dl.nucleo.exceptions import DownloadError
from amazon_dl.tags import escrita as tags_escrita

_EXTENSOES_CONHECIDAS = (".flac", ".opus", ".m4a", ".mp4", ".ac4")


@dataclass
class ResultadoItem:
    faixa: Faixa
    caminho: str = ""
    erro: str = ""
    pulada: bool = False
    qualidade_real: str = ""
    tier: str = ""
    codec: str = ""


@dataclass
class PlanoLote:
    """Faixas + pasta resolvida + representação escolhida por faixa."""

    faixas: list[Faixa]
    pasta: str
    representacoes: dict[str, Representacao] = field(default_factory=dict)
    erros: dict[str, str] = field(default_factory=dict)


def _limpar_nome(nome: str) -> str:
    limpo = "".join(c if c not in '/\\:*?"<>|' else "／" for c in nome)
    return " ".join(limpo.split()).strip(" .")


def nome_arquivo(settings: Settings, faixa: Faixa) -> str:
    valores = {
        "track_number": f"{faixa.numero:02d}" if faixa.numero else "00",
        "disc_number": faixa.disco or 1,
        "title": faixa.titulo,
        "track_title": faixa.titulo,
        "track_title_base": faixa.titulo,
        "artist": faixa.artista,
        "album_artist": faixa.artista_album or faixa.artista,
        "album": faixa.album,
        "year": faixa.ano or "",
        "asin": faixa.asin,
    }
    formato = settings.track_format
    if (faixa.total_discos or 1) > 1:
        formato = settings.multiple_disc_track_format
    try:
        nome = formato.format(**valores)
    except (KeyError, IndexError, ValueError):
        nome = f"{valores['track_number']}. {faixa.titulo}"
    return _limpar_nome(nome) or faixa.asin


def etiqueta_qualidade(representacoes: list[Representacao]) -> str:
    """Etiqueta da pasta a partir das qualidades reais das faixas."""
    etiquetas: list[str] = []
    for rep in representacoes:
        etiqueta = rep.etiqueta_pasta()
        if etiqueta and etiqueta not in etiquetas:
            etiquetas.append(etiqueta)
    if not etiquetas:
        return ""
    if len(etiquetas) == 1:
        return etiquetas[0].strip("[]")
    if len(etiquetas) <= 3:
        return " + ".join(etiqueta.strip("[]") for etiqueta in etiquetas)
    codecs = sorted({rep.codec.upper() for rep in representacoes if rep.codec})
    return f"{codecs[0]} misto" if len(codecs) == 1 else "misto"


def pasta_album(
    settings: Settings, faixa: Faixa, *, quality_tag: str = ""
) -> str:
    pasta = settings.folder_format.format(
        album_artist=faixa.artista_album or faixa.artista,
        artist=faixa.artista,
        album=faixa.album,
        year=faixa.ano or "",
        quality_tag=quality_tag,
    ).strip()
    if not quality_tag:
        # Sem qualidade real conhecida, nada de colchete vazio/orfão.
        pasta = pasta.replace("[]", "").replace("[ ]", "").strip()
    pasta = _limpar_nome(pasta)
    return os.path.join(settings.directory, pasta)


def pasta_playlist(settings: Settings, nome: str) -> str:
    try:
        pasta = settings.playlist_folder_format.format(playlist_name=nome)
    except (KeyError, IndexError, ValueError):
        pasta = nome
    return os.path.join(settings.directory, _limpar_nome(pasta) or "Playlist")


def verificar_espaco(settings: Settings) -> str:
    """Pré-verificação best-effort: OSError vira aviso, nunca derruba o lote."""
    if not settings.check_storage:
        return ""
    alvo = settings.directory
    while alvo and not os.path.exists(alvo):
        alvo = os.path.dirname(alvo)
    try:
        livre = shutil.disk_usage(alvo or ".").free
    except OSError as exc:
        return f"não foi possível verificar espaço livre: {exc}"
    return f"{livre / 1e9:.1f} GB livres".replace(".", ",")


def _asin_da_tag(caminho: str) -> str:
    try:
        from mutagen import File as MutagenFile

        audio = MutagenFile(caminho, easy=True)
        if audio is not None and audio.tags:
            for chave in ("amazon_asin", "AMAZON_ASIN"):
                valores = audio.tags.get(chave)
                if valores:
                    return str(valores[0])
    except Exception:
        pass
    return ""


def _existente(pasta: str, nome: str, asin: str = "") -> str:
    for extensao in _EXTENSOES_CONHECIDAS:
        caminho = os.path.join(pasta, nome + extensao)
        if os.path.isfile(caminho):
            # Nome igual de outra faixa (playlist) não é esta faixa:
            # só pula se a tag não disser outro ASIN.
            asin_tag = _asin_da_tag(caminho)
            if asin and asin_tag and asin_tag != asin:
                continue
            return caminho
    return ""


def planejar_album(
    settings: Settings, cliente: Any, faixas: list[Faixa]
) -> PlanoLote:
    """Manifesto de todas as faixas antes: pasta com qualidade real."""
    representacoes: dict[str, Representacao] = {}
    erros: dict[str, str] = {}
    try:
        manifestos = cliente.manifestos([f.asin for f in faixas])
    except Exception as exc:  # manifesto do lote falhou: erro por item
        manifestos = {}
        for faixa in faixas:
            erros[faixa.asin] = str(exc)
    for faixa in faixas:
        manifesto = manifestos.get(faixa.asin)
        if manifesto is None and len(manifestos) == 1 and len(faixas) == 1:
            manifesto = next(iter(manifestos.values()))
        if manifesto is None:
            erros.setdefault(faixa.asin, f"manifesto de {faixa.asin} não devolvido")
            continue
        try:
            representacoes[faixa.asin] = selecionar(
                manifesto,
                settings.quality,
                permitir_fallback=settings.allow_quality_fallback,
            )
        except Exception as exc:
            erros[faixa.asin] = str(exc)
    etiqueta = etiqueta_qualidade(list(representacoes.values()))
    pasta = pasta_album(settings, faixas[0], quality_tag=etiqueta) if faixas else settings.directory
    return PlanoLote(
        faixas=faixas, pasta=pasta, representacoes=representacoes, erros=erros
    )


def planejar_playlist(
    settings: Settings, cliente: Any, nome: str, faixas: list[Faixa]
) -> PlanoLote:
    plano = planejar_album(settings, cliente, faixas)
    plano.pasta = pasta_playlist(settings, nome)
    return plano


def baixar_faixa(
    settings: Settings,
    cliente: Any,
    faixa: Faixa,
    pasta: str,
    representacao: Representacao,
    *,
    capa: bytes | None = None,
) -> ResultadoItem:
    """Uma faixa de ponta a ponta; falha vira erro do item, não do lote."""
    nome = nome_arquivo(settings, faixa)
    extensao = remux.extensao(representacao.codec)
    destino = os.path.join(pasta, nome + extensao)
    if os.path.isfile(destino):
        asin_tag = _asin_da_tag(destino)
        if asin_tag and asin_tag != faixa.asin:
            # Mesmo nome, outra faixa: não sobrescreve nem pula errado.
            nome = f"{nome} [{faixa.asin}]"
            destino = os.path.join(pasta, nome + extensao)
    existente = _existente(pasta, nome, faixa.asin)
    if existente:
        return ResultadoItem(
            faixa=faixa,
            caminho=existente,
            pulada=True,
            qualidade_real=representacao.rotulo_qualidade(),
            tier=representacao.tier,
            codec=representacao.codec,
        )
    protegido = cliente.baixar_stream(representacao.base_url)
    kid = cenc.kid_do_arquivo(protegido)
    if representacao.pssh or kid is not None:
        chave = widevine.obter_chave(
            pssh_bytes(representacao.pssh),
            settings.widevine_cdm,
            lambda desafio: cliente.licenca(faixa.asin, desafio),
            kid=kid,
        )
        limpo = cenc.descriptografar(protegido, chave)
    else:
        limpo = protegido  # manifesto/arquivo sem proteção declarada
    conteudo = remux.remux(limpo, representacao.codec)
    qualidade_real = _qualidade_do_arquivo(conteudo, representacao)

    os.makedirs(pasta, exist_ok=True)
    fd, temporario = tempfile.mkstemp(dir=pasta, prefix=".amdl-", suffix=extensao)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(conteudo)
        letra_texto, letra_lrc = _letra(settings, cliente, faixa)
        tags_escrita.gravar(
            temporario,
            faixa,
            multi=settings.multi_value_tags,
            qualidade_real=qualidade_real,
            capa=capa if settings.embed_art else None,
            letra=letra_texto,
        )
        os.replace(temporario, destino)
        temporario = ""
        if letra_lrc and settings.save_lrc:
            with open(
                os.path.splitext(destino)[0] + ".lrc", "w", encoding="utf-8"
            ) as fh:
                fh.write(letra_lrc + "\n")
    finally:
        if temporario and os.path.exists(temporario):
            os.remove(temporario)
    return ResultadoItem(
        faixa=faixa,
        caminho=destino,
        qualidade_real=qualidade_real,
        tier=representacao.tier,
        codec=representacao.codec,
    )


def _qualidade_do_arquivo(conteudo: bytes, representacao: Representacao) -> str:
    """Qualidade real: probe do FLAC final quando dá, senão a representação."""
    if representacao.codec.lower() == "flac":
        try:
            import io

            from mutagen.flac import FLAC

            info = FLAC(io.BytesIO(conteudo)).info
            if info.bits_per_sample and info.sample_rate:
                taxa = info.sample_rate / 1000
                return f"FLAC {info.bits_per_sample}bit/{taxa:g}kHz"
        except Exception:
            pass
    return representacao.rotulo_qualidade()


def _letra(settings: Settings, cliente: Any, faixa: Faixa) -> tuple[str, str]:
    if not settings.lyrics:
        return "", ""
    try:
        letra = parse_letra(cliente.letra(faixa.asin))
    except Exception:
        return "", ""  # letra é extra: nunca derruba o download
    if settings.only_synced_lyrics and not letra.sincronizada:
        return "", ""
    return letra.texto_puro(), letra.lrc() if settings.synced_lyrics else ""


def gravar_capa_e_sentinela(
    settings: Settings,
    plano: PlanoLote,
    resultados: list[ResultadoItem],
    capa: bytes | None,
    *,
    sentinela: bool = True,
    contexto: str = "",
) -> None:
    """cover.jpg na pasta e .missing.txt com o que faltou (retry lê)."""
    if not resultados:
        return
    if capa and settings.save_cover_file:
        try:
            os.makedirs(plano.pasta, exist_ok=True)
            destino = os.path.join(plano.pasta, "cover.jpg")
            if not os.path.isfile(destino):
                with open(destino, "wb") as fh:
                    fh.write(capa)
        except OSError:
            pass
    if sentinela and settings.write_sentinel:
        caminho = os.path.join(plano.pasta, ".missing.txt")
        try:
            # Mescla com o que já estava pendente: baixar uma faixa
            # avulsa não apaga as outras pendências da pasta. Só sai
            # da lista quem foi tentado agora e deu certo.
            anteriores: list[str] = []
            contexto_anterior = ""
            if os.path.isfile(caminho):
                with open(caminho, encoding="utf-8", errors="replace") as fh:
                    for linha in fh:
                        linha = linha.strip()
                        if linha.startswith("#contexto:"):
                            contexto_anterior = linha[len("#contexto:"):]
                        elif linha:
                            anteriores.append(linha)
            resolvidos = {r.faixa.asin for r in resultados if not r.erro}
            faltantes = [a for a in anteriores if a not in resolvidos]
            for resultado in resultados:
                if resultado.erro and resultado.faixa.asin not in faltantes:
                    faltantes.append(resultado.faixa.asin)
            contexto_final = contexto or contexto_anterior
            if faltantes:
                os.makedirs(plano.pasta, exist_ok=True)
                linhas = ([f"#contexto:{contexto_final}"] if contexto_final else [])
                linhas += faltantes
                with open(caminho, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(linhas) + "\n")
            elif os.path.isfile(caminho):
                os.remove(caminho)
        except OSError:
            pass


async def baixar_plano(
    settings: Settings,
    cliente: Any,
    plano: PlanoLote,
    *,
    capa: bytes | None = None,
    dry_run: bool = False,
    progresso: Callable[[ResultadoItem], None] | None = None,
) -> list[ResultadoItem]:
    async def worker(_indice: int, faixa: Faixa) -> ResultadoItem:
        representacao = plano.representacoes.get(faixa.asin)
        if faixa.asin in plano.erros or representacao is None:
            resultado = ResultadoItem(
                faixa=faixa, erro=plano.erros.get(faixa.asin, "sem representação")
            )
        elif dry_run:
            destino = os.path.join(
                plano.pasta,
                nome_arquivo(settings, faixa) + remux.extensao(representacao.codec),
            )
            resultado = ResultadoItem(
                faixa=faixa,
                caminho=destino,
                pulada=True,
                qualidade_real=representacao.rotulo_qualidade(),
                tier=representacao.tier,
                codec=representacao.codec,
            )
        else:
            try:
                resultado = await asyncio.to_thread(
                    baixar_faixa, settings, cliente, faixa, plano.pasta,
                    representacao, capa=capa,
                )
            except Exception as exc:  # falha do item, lote segue
                resultado = ResultadoItem(faixa=faixa, erro=str(exc))
        if progresso is not None:
            progresso(resultado)
        return resultado

    resultados = await run_pool(
        plano.faixas, worker, workers=max(1, settings.max_workers)
    )
    saida: list[ResultadoItem] = []
    for item in resultados:
        if isinstance(item, Exception):
            raise DownloadError(str(item)) from item
        saida.append(item)
    return saida


async def baixar_lote(
    settings: Settings,
    faixas: list[Faixa],
    baixar_um: Callable[[Faixa, str], Awaitable[str]],
    *,
    dry_run: bool = False,
) -> list[ResultadoItem]:
    """Contrato antigo injetável (teste/modos locais), sem catálogo."""

    async def worker(_indice: int, faixa: Faixa) -> ResultadoItem:
        destino = os.path.join(
            pasta_album(settings, faixa), nome_arquivo(settings, faixa) + ".flac"
        )
        if dry_run:
            return ResultadoItem(faixa=faixa, caminho=destino, pulada=True)
        if os.path.isfile(destino):
            return ResultadoItem(faixa=faixa, caminho=destino, pulada=True)
        try:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            caminho = await baixar_um(faixa, destino)
        except Exception as exc:  # falha do item, lote segue
            return ResultadoItem(faixa=faixa, erro=str(exc))
        return ResultadoItem(faixa=faixa, caminho=caminho)

    resultados = await run_pool(faixas, worker, workers=max(1, settings.max_workers))
    saida: list[ResultadoItem] = []
    for item in resultados:
        if isinstance(item, Exception):
            raise DownloadError(str(item)) from item
        saida.append(item)
    return saida


def baixar_lote_sync(
    settings: Settings,
    faixas: list[Faixa],
    baixar_um: Callable[[Faixa, str], Awaitable[str]],
    *,
    dry_run: bool = False,
) -> list[ResultadoItem]:
    return asyncio.run(baixar_lote(settings, faixas, baixar_um, dry_run=dry_run))
