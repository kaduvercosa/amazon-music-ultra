"""CLI do amazon-music-ultra: mesmos comandos/modos dos irmãos.

Superfície igual à do tidal/qobuz; só diverge o que a plataforma impõe
(login por cookie, ASIN, Widevine). Comando que depende de endpoint não
verificado degrada com erro claro e código de saída 1, sem traceback e
sem simular sucesso. Ctrl+C/EOF limpos com saída 130. Primeira execução
interativa (sem config.ini) e ``config reset``/``-r`` abrem o assistente.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import sys

from amazon_dl import __version__
from amazon_dl.api import auth
from amazon_dl.api.asin import parse_referencia
from amazon_dl.api.cliente import ClienteAmazon
from amazon_dl.biblioteca.local import (
    artistas,
    duplicatas,
    gravar_lrc_embutido,
    indice_local,
    inspecionar,
    limpeza,
    listar_audio,
    normalizar_tags,
    organizar,
    pendencias_retry,
    stats,
)
from amazon_dl.cli import assistente
from amazon_dl.configuracao import settings as settings_mod
from amazon_dl.configuracao.constants import QUALITY_LABELS, QUALITY_NAMES
from amazon_dl.downloads import widevine
from amazon_dl.downloads.downloader import verificar_espaco
from amazon_dl.letras.retroativo import sem_lrc
from amazon_dl.nucleo.exceptions import AmazonUltraError
from amazon_dl.ui.home import home_texto

COMANDOS = [
    "dl", "search", "sync-playlist", "import-playlist", "lucky", "artists",
    "watch", "retry", "tags", "lyrics", "duplicates", "cleanup", "organize",
    "library", "stats", "scan", "inspect", "config", "doctor", "login",
    "logout", "perfil", "perfis", "completion", "atalho", "sync-db",
]


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="amdl", description="Downloader de terminal para o Amazon Music.")
    p.add_argument("--version", action="version", version=f"amazon-music-ultra {__version__}")
    p.add_argument("--perfil", default="", help="perfil de configuração")
    p.add_argument("-r", "--reset", action="store_true", help="assistente de configuração")
    sub = p.add_subparsers(dest="comando")

    dl = sub.add_parser("dl", help="baixar faixa, álbum ou playlist")
    dl.add_argument("alvo")
    dl.add_argument("--dry-run", action="store_true")
    dl.add_argument("--multi-tags", action="store_true")
    dl.add_argument("--no-multi-tags", action="store_true")
    dl.add_argument("--max-workers", type=int, default=None)
    dl.add_argument("--concurrency", type=int, default=None, help="alias de --max-workers")
    dl.add_argument("--no-check-storage", action="store_true")
    dl.add_argument("--quality", type=int, default=None)

    busca = sub.add_parser("search", help="buscar no catálogo")
    busca.add_argument("termo")
    busca.add_argument("-t", "--tipo", default="track")
    busca.add_argument("-n", "--limite", type=int, default=25)

    for nome, ajuda in [
        ("sync-playlist", "sincronizar playlist"),
        ("import-playlist", "importar playlist de arquivo"),
        ("lucky", "primeiro resultado da busca"),
        ("watch", "acompanhar novidades"),
    ]:
        sp = sub.add_parser(nome, help=ajuda)
        sp.add_argument("alvo", nargs="?", default="")

    for nome, ajuda in [
        ("tags", "retag retroativo local"),
        ("lyrics", "letras retroativas"),
        ("duplicates", "duplicatas"),
        ("cleanup", "limpeza (simula; --apagar remove)"),
        ("organize", "organizar pelas tags"),
        ("scan", "varrer pasta"),
        ("inspect", "inspecionar arquivo ou pasta"),
        ("artists", "artistas da biblioteca"),
        ("retry", "retomar incompletos"),
        ("library", "biblioteca local"),
        ("stats", "estatísticas"),
        ("sync-db", "sincronizar banco local"),
    ]:
        sp = sub.add_parser(nome, help=ajuda)
        sp.add_argument("pasta", nargs="?", default="")
        sp.add_argument("--dry-run", action="store_true")
        if nome == "tags":
            sp.add_argument("--multi-tags", action="store_true")
            sp.add_argument("--no-multi-tags", action="store_true")
        if nome == "cleanup":
            sp.add_argument("--apagar", action="store_true", help="remove de verdade")

    sub.add_parser("doctor", help="diagnóstico")
    sub.add_parser("logout", help="encerrar sessão")
    sub.add_parser("perfis", help="listar perfis")
    sub.add_parser("atalho", help="atalho iOS/a-Shell")
    sub.add_parser("login", help="guardar cookie da conta (digitação oculta)")

    perfil = sub.add_parser("perfil", help="mostrar ou criar perfil de configuração")
    perfil.add_argument("nome", nargs="?", default="")

    cfg = sub.add_parser("config", help="configuração")
    cfg.add_argument("acao", nargs="?", default="show", choices=["show", "get", "set", "reset"])
    cfg.add_argument("chave", nargs="?", default="")
    cfg.add_argument("valor", nargs="?", default="")
    cfg.add_argument("--json", action="store_true")

    comp = sub.add_parser("completion", help="completar comandos no shell")
    comp.add_argument("shell", nargs="?", default="bash")
    return p


def _pasta_perfil(args: argparse.Namespace) -> str | None:
    """Pasta do perfil selecionado; leitura e escrita usam a mesma."""
    if getattr(args, "perfil", ""):
        return settings_mod.pasta_perfil(args.perfil)
    return None


def _settings(args: argparse.Namespace) -> settings_mod.Settings:
    return settings_mod.carregar(_pasta_perfil(args))


def _cliente(args: argparse.Namespace, settings: settings_mod.Settings) -> ClienteAmazon:
    return ClienteAmazon(cookie=auth.carregar_cookie(_pasta_perfil(args)), region=settings.region)


def _cmd_dl(args: argparse.Namespace) -> int:
    settings = _settings(args)
    if args.max_workers or args.concurrency:
        settings.max_workers = args.max_workers or args.concurrency
    if args.quality is not None:
        settings.quality = args.quality
    if args.no_check_storage:
        settings.check_storage = False
    settings.validate()
    ref = parse_referencia(args.alvo)
    print(f"DESTINO: {settings.directory}")
    print(f"Qualidade pedida: {QUALITY_NAMES[settings.quality]} ({QUALITY_LABELS[settings.quality]})")
    aviso = verificar_espaco(settings)
    if aviso:
        print(aviso)
    if args.dry_run:
        print(f"[dry-run] {ref.tipo} {ref.asin}: nada será baixado nem gravado")
        return 0
    auth.validar(_pasta_perfil(args))
    widevine.exigir(settings.widevine_cdm)
    cliente = _cliente(args, settings)
    if ref.tipo == "album":
        cliente.album(ref)
    elif ref.tipo == "playlist":
        cliente.playlist(ref)
    else:
        cliente.faixa(ref)
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    pasta = _pasta_perfil(args)
    if args.acao == "reset":
        return assistente.executar(pasta)
    settings = _settings(args)
    if args.acao == "get":
        if not hasattr(settings, args.chave):
            raise AmazonUltraError(f"chave desconhecida: {args.chave}")
        print(getattr(settings, args.chave))
        return 0
    if args.acao == "set":
        novo = settings_mod.definir(args.chave, args.valor, pasta)
        print(f"{args.chave}: {getattr(novo, args.chave)}")
        return 0
    dados = {nome: getattr(settings, nome) for nome in vars(settings)}
    if args.json:
        print(json.dumps(dados, ensure_ascii=False, indent=2))
    else:
        for nome, valor in dados.items():
            print(f"{nome}: {valor}")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    settings = _settings(args)
    print(f"versão: amazon-music-ultra {__version__}")
    print(f"python: {platform.python_version()} ({sys.platform})")
    print(f"pasta de download: {settings.directory}")
    print(f"login: {'cookie guardado' if auth.tem_login(_pasta_perfil(args)) else 'sem login'}")
    print(f"widevine: {widevine.estado(settings.widevine_cdm)}")
    try:
        import ultra_core

        print(f"ultra-core: {ultra_core.__version__}")
    except ImportError:
        print("ultra-core: não instalado")
    return 0


def _cmd_perfis(args: argparse.Namespace) -> int:
    base = settings_mod.pasta_config_padrao()
    print("padrão")
    pasta_perfis = os.path.join(base, "perfis")
    if os.path.isdir(pasta_perfis):
        for nome in sorted(os.listdir(pasta_perfis)):
            if os.path.isdir(os.path.join(pasta_perfis, nome)):
                print(nome)
    return 0


def _cmd_perfil(args: argparse.Namespace) -> int:
    if not args.nome:
        print(f"perfil atual: {args.perfil or 'padrão'}")
        return _cmd_perfis(args)
    pasta = settings_mod.pasta_perfil(args.nome)
    if os.path.isfile(settings_mod.caminho_config(pasta)):
        print(f"perfil já existe: {args.nome} (use --perfil {args.nome})")
        return 0
    settings_mod.salvar(_settings(args), pasta)
    print(f"perfil criado: {args.nome} (use --perfil {args.nome})")
    return 0


def _cmd_completion(args: argparse.Namespace) -> int:
    comandos = " ".join(COMANDOS)
    if args.shell == "bash":
        print(f'complete -W "{comandos}" amdl amazon-dl')
    elif args.shell == "zsh":
        print(f"compdef '_arguments \"1:comando:({comandos})\"' amdl amazon-dl")
    elif args.shell == "fish":
        for comando in COMANDOS:
            print(f"complete -c amdl -n '__fish_use_subcommand' -a {comando}")
            print(f"complete -c amazon-dl -n '__fish_use_subcommand' -a {comando}")
    else:
        raise AmazonUltraError(f"shell não suportado: {args.shell} (use bash, zsh ou fish)")
    return 0


def _pasta_local(args: argparse.Namespace, settings: settings_mod.Settings) -> str:
    pasta = getattr(args, "pasta", "") or settings.directory
    if args.comando == "inspect":
        if not os.path.exists(pasta):
            raise AmazonUltraError(f"arquivo ou pasta não encontrado: {pasta}")
    elif not os.path.isdir(pasta):
        raise AmazonUltraError(f"pasta não encontrada: {pasta}")
    return pasta


def _cmd_local(args: argparse.Namespace) -> int:
    settings = _settings(args)
    pasta = _pasta_local(args, settings)
    dry = bool(getattr(args, "dry_run", False))
    if args.comando in ("stats", "library"):
        dados = stats(pasta)
        print(f"arquivos: {dados['arquivos']}")
        print(f"tamanho: {int(str(dados['bytes'])) / 1e9:.2f} GB".replace(".", ","))
        print(f"pasta: {dados['pasta']}")
    elif args.comando == "scan":
        print(f"{len(listar_audio(pasta))} arquivo(s) de áudio em {pasta}")
    elif args.comando == "duplicates":
        dups = duplicatas(pasta)
        print(f"{len(dups)} grupo(s) de duplicatas em {pasta}")
        for caminhos in dups.values():
            for caminho in caminhos:
                print(f"  {caminho}")
    elif args.comando == "artists":
        for artista, total in artistas(pasta):
            print(f"{artista}: {total} faixa(s)")
    elif args.comando == "inspect":
        erros = 0
        alvos = listar_audio(pasta)
        if not alvos and os.path.isdir(pasta):
            print(f"inspect: 0 arquivo(s) de áudio em {pasta}")
            return 0
        for caminho in alvos or [pasta]:
            try:
                dados = inspecionar(caminho)
            except ValueError as exc:
                print(f"[!] {exc}", file=sys.stderr)
                erros += 1
                continue
            qualidade = ""
            if dados["bit_depth"] and dados["sample_rate"]:
                qualidade = f" {dados['bit_depth']}bit/{int(str(dados['sample_rate'])) / 1000:g}kHz".replace(".", ",")
            nome = " - ".join(x for x in (str(dados["artista"]), str(dados["titulo"])) if x)
            print(f"{caminho}: {dados['formato']}{qualidade} {nome}".rstrip())
        return 1 if erros else 0
    elif args.comando == "tags":
        multi = settings.multi_value_tags
        if getattr(args, "multi_tags", False):
            multi = True
        if getattr(args, "no_multi_tags", False):
            multi = False
        alterados, erros_tags = normalizar_tags(pasta, dry_run=dry, multi=multi)
        print(f"tags: {alterados} arquivo(s) {'seriam alterados' if dry else 'alterado(s)'} em {pasta}")
        for erro in erros_tags:
            print(f"[!] {erro}", file=sys.stderr)
        return 1 if erros_tags else 0
    elif args.comando == "cleanup":
        apagar = bool(getattr(args, "apagar", False)) and not dry
        resultado = limpeza(pasta, apagar=apagar)
        total = len(resultado["temporarios"]) + len(resultado["pastas_vazias"])
        for caminho in resultado["temporarios"] + resultado["pastas_vazias"]:
            print(f"  {caminho}")
        if apagar:
            print(f"cleanup: {total} item(ns) removido(s) de {pasta}")
        else:
            print(f"cleanup: {total} item(ns) seriam removidos de {pasta} (use --apagar)")
    elif args.comando == "organize":
        movidos, erros_organize = organizar(pasta, dry_run=dry)
        for origem, destino in movidos:
            print(f"  {origem} -> {destino}")
        print(f"organize: {len(movidos)} arquivo(s) {'seriam movidos' if dry else 'movido(s)'}")
        for erro in erros_organize:
            print(f"[!] {erro}", file=sys.stderr)
        return 1 if erros_organize else 0
    elif args.comando == "lyrics":
        faltando = sem_lrc(pasta)
        gravados = 0
        if not dry:
            gravados = sum(1 for caminho in faltando if gravar_lrc_embutido(caminho))
            faltando = sem_lrc(pasta)
        print(f"lyrics: {gravados} .lrc gravado(s); {len(faltando)} faixa(s) sem .lrc em {pasta}")
        if faltando and not dry:
            raise AmazonUltraError(
                "busca de letras em provedor ainda pendente de validação; "
                f"{len(faltando)} faixa(s) continuam sem .lrc"
            )
    elif args.comando == "sync-db":
        entradas = indice_local(pasta)
        if dry:
            print(f"[dry-run] sync-db: {len(entradas)} faixa(s) seriam indexadas")
        else:
            destino_pasta = _pasta_perfil(args) or settings_mod.pasta_config_padrao()
            os.makedirs(destino_pasta, exist_ok=True)
            destino = os.path.join(destino_pasta, "catalogo-local.json")
            with open(destino, "w", encoding="utf-8") as fh:
                json.dump(entradas, fh, ensure_ascii=False, indent=2)
            print(f"sync-db: {len(entradas)} faixa(s) indexadas em {destino}")
    elif args.comando == "retry":
        pendencias = pendencias_retry(pasta)
        if not pendencias:
            print(f"retry: nada pendente em {pasta}")
            return 0
        for pendencia in pendencias:
            print(f"  {pendencia}")
        raise AmazonUltraError(
            f"retry: {len(pendencias)} pendência(s); retomada depende do catálogo "
            "ainda não verificado na conta real"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.reset:
            return assistente.executar(_pasta_perfil(args))
        if not args.comando:
            config_existe = os.path.isfile(settings_mod.caminho_config(_pasta_perfil(args)))
            if not config_existe and sys.stdin.isatty() and sys.stdout.isatty():
                return assistente.executar(_pasta_perfil(args))
            print(home_texto())
            return 0
        if args.comando == "dl":
            return _cmd_dl(args)
        if args.comando == "config":
            return _cmd_config(args)
        if args.comando == "doctor":
            return _cmd_doctor(args)
        if args.comando == "login":
            cookie = getpass.getpass("Cole o cookie da sua conta Amazon (oculto):\n- ")
            auth.salvar_cookie(cookie, _pasta_perfil(args))
            print("login guardado (validação na conta real pendente)")
            return 0
        if args.comando == "logout":
            print("sessão removida" if auth.logout(_pasta_perfil(args)) else "sem sessão guardada")
            return 0
        if args.comando in (
            "stats", "library", "scan", "duplicates", "lyrics", "tags", "cleanup",
            "organize", "inspect", "artists", "retry", "sync-db",
        ):
            return _cmd_local(args)
        if args.comando == "search":
            _cliente(args, _settings(args)).buscar(args.termo, args.tipo, args.limite)
            return 0
        if args.comando == "completion":
            return _cmd_completion(args)
        if args.comando == "atalho":
            print("No a-Shell: amdl dl <url do Amazon Music>")
            return 0
        if args.comando == "perfis":
            return _cmd_perfis(args)
        if args.comando == "perfil":
            return _cmd_perfil(args)
        # sync-playlist/import-playlist/lucky/watch: dependem do catálogo.
        auth.validar(_pasta_perfil(args))
        _cliente(args, _settings(args)).buscar(args.alvo)
        return 0
    except KeyboardInterrupt:
        return 130
    except EOFError:
        return 130
    except (AmazonUltraError, ValueError, OSError) as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
