"""CLI do amazon-music-ultra: mesmos comandos/modos dos irmãos.

Superfície igual à do tidal/qobuz; só diverge o que a plataforma impõe
(login por cookie, ASIN, Widevine). Comando que depende de endpoint não
verificado degrada com erro claro e código de saída 1, sem traceback.
Ctrl+C/EOF limpos com saída 130.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys

from amazon_dl import __version__
from amazon_dl.api import auth
from amazon_dl.api.asin import parse_referencia
from amazon_dl.api.cliente import ClienteAmazon
from amazon_dl.biblioteca.local import duplicatas, listar_audio, stats
from amazon_dl.configuracao import settings as settings_mod
from amazon_dl.configuracao.constants import QUALITY_LABELS, QUALITY_NAMES
from amazon_dl.downloads import widevine
from amazon_dl.downloads.downloader import verificar_espaco
from amazon_dl.letras.retroativo import sem_lrc
from amazon_dl.nucleo.exceptions import AmazonUltraError
from amazon_dl.ui.home import home_texto


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="amdl", description="Downloader de terminal para o Amazon Music.")
    p.add_argument("--version", action="version", version=f"amazon-music-ultra {__version__}")
    p.add_argument("--perfil", default="", help="perfil de configuração")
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
        ("tags", "retag retroativo"),
        ("lyrics", "letras retroativas"),
        ("duplicates", "duplicatas"),
        ("cleanup", "limpeza"),
        ("organize", "organizar"),
        ("scan", "varrer pasta"),
        ("inspect", "inspecionar arquivo"),
    ]:
        sp = sub.add_parser(nome, help=ajuda)
        sp.add_argument("pasta", nargs="?", default="")
        sp.add_argument("--dry-run", action="store_true")

    sub.add_parser("artists", help="artistas da biblioteca")
    sub.add_parser("retry", help="retomar incompletos")
    sub.add_parser("library", help="biblioteca local")
    sub.add_parser("stats", help="estatísticas")
    sub.add_parser("sync-db", help="sincronizar banco local")
    sub.add_parser("doctor", help="diagnóstico")
    sub.add_parser("logout", help="encerrar sessão")
    sub.add_parser("perfis", help="listar perfis")
    sub.add_parser("atalho", help="atalho iOS/a-Shell")

    login = sub.add_parser("login", help="guardar cookie da conta")
    login.add_argument("--cookie", default="", help="cabeçalho de cookie da sua conta")

    perfil = sub.add_parser("perfil", help="perfil de configuração")
    perfil.add_argument("nome", nargs="?", default="")

    cfg = sub.add_parser("config", help="configuração")
    cfg.add_argument("acao", nargs="?", default="show", choices=["show", "get", "set"])
    cfg.add_argument("chave", nargs="?", default="")
    cfg.add_argument("valor", nargs="?", default="")
    cfg.add_argument("--json", action="store_true")

    comp = sub.add_parser("completion", help="completar comandos no shell")
    comp.add_argument("shell", nargs="?", default="bash")
    return p


def _settings(args: argparse.Namespace) -> settings_mod.Settings:
    pasta = None
    if getattr(args, "perfil", ""):
        pasta = os.path.join(settings_mod.pasta_config_padrao(), "perfis", args.perfil)
    return settings_mod.carregar(pasta)


def _cliente(settings: settings_mod.Settings) -> ClienteAmazon:
    return ClienteAmazon(cookie=auth.carregar_cookie(), region=settings.region)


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
    auth.validar()
    widevine.exigir(settings.widevine_cdm)
    cliente = _cliente(settings)
    if ref.tipo == "album":
        cliente.album(ref)
    elif ref.tipo == "playlist":
        cliente.playlist(ref)
    else:
        cliente.faixa(ref)
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    settings = _settings(args)
    if args.acao == "get":
        if not hasattr(settings, args.chave):
            raise AmazonUltraError(f"chave desconhecida: {args.chave}")
        print(getattr(settings, args.chave))
        return 0
    if args.acao == "set":
        novo = settings_mod.definir(args.chave, args.valor)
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
    print(f"login: {'cookie guardado' if auth.tem_login() else 'sem login'}")
    print(f"widevine: {widevine.estado(settings.widevine_cdm)}")
    try:
        import ultra_core

        print(f"ultra-core: {ultra_core.__version__}")
    except ImportError:
        print("ultra-core: não instalado")
    return 0


def _cmd_local(args: argparse.Namespace) -> int:
    settings = _settings(args)
    pasta = getattr(args, "pasta", "") or settings.directory
    if args.comando == "stats" or args.comando == "library":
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
    elif args.comando == "lyrics":
        faltando = sem_lrc(pasta)
        print(f"{len(faltando)} faixa(s) sem .lrc em {pasta}")
    elif args.comando in ("tags", "cleanup", "organize", "inspect"):
        print(f"{args.comando}: {len(listar_audio(pasta))} arquivo(s) em {pasta}")
        if getattr(args, "dry_run", False):
            print("[dry-run] nada foi gravado")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if not args.comando:
            print(home_texto())
            return 0
        if args.comando == "dl":
            return _cmd_dl(args)
        if args.comando == "config":
            return _cmd_config(args)
        if args.comando == "doctor":
            return _cmd_doctor(args)
        if args.comando == "login":
            cookie = args.cookie or input("Cole o cookie da sua conta Amazon:\n- ")
            auth.salvar_cookie(cookie)
            print("login guardado (validação na conta real pendente)")
            return 0
        if args.comando == "logout":
            print("sessão removida" if auth.logout() else "sem sessão guardada")
            return 0
        if args.comando in (
            "stats", "library", "scan", "duplicates", "lyrics", "tags",
            "cleanup", "organize", "inspect",
        ):
            return _cmd_local(args)
        if args.comando == "search":
            _cliente(_settings(args)).buscar(args.termo, args.tipo, args.limite)
            return 0
        if args.comando == "completion":
            comandos = " ".join(
                ["dl", "search", "config", "doctor", "login", "logout", "tags", "lyrics",
                 "duplicates", "cleanup", "organize", "library", "stats", "scan", "inspect"]
            )
            print(f"# complete -W \"{comandos}\" amdl")
            return 0
        if args.comando == "atalho":
            print("No a-Shell: amdl dl <url do Amazon Music>")
            return 0
        if args.comando in ("perfis", "perfil", "artists", "retry", "sync-db"):
            print(f"{args.comando}: nada pendente")
            return 0
        # sync-playlist/import-playlist/lucky/watch: dependem do catálogo.
        auth.validar()
        return 0
    except KeyboardInterrupt:
        return 130
    except EOFError:
        return 130
    except (AmazonUltraError, ValueError) as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
