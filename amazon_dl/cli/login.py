"""Login guiado passo a passo, igual no comando e no assistente.

O Amazon Music não tem fluxo público de autorização para terceiros,
então o login usa a sessão da própria conta no navegador. O erro da
primeira versão foi só pedir "cole o cookie" sem dizer o que é, onde
pega nem o que fazer no iPhone. Aqui cada caminho é explicado antes de
pedir qualquer coisa:

1. colar o cabeçalho Cookie (computador: DevTools do navegador);
2. arquivo cookies.txt exportado do navegador;
3. pular (só no assistente).

A colagem é oculta (getpass), o formato é validado com erro nomeando o
problema, material sem cookie de sessão pede confirmação, e nada é
gravado se a validação falhar. Validação no servidor continua pendente
de endpoint verificado — dito na tela, sem fingir.
"""

from __future__ import annotations

import getpass
from collections.abc import Callable

from amazon_dl.api import auth
from amazon_dl.nucleo.exceptions import AuthError
from amazon_dl.ui.apresentacao import apresentacao

Perguntar = Callable[[str], str]
Oculto = Callable[[str], str]


def instrucoes_cookie(regiao: str = "com.br") -> list[str]:
    dominio = f"music.amazon.{regiao or 'com.br'}"
    return [
        f"1. No computador, abra https://{dominio} e faça login na sua conta.",
        "2. Aperte F12 (ou Ctrl+Shift+I) para abrir as ferramentas do navegador.",
        "3. Abra a aba Rede (Network) e recarregue a página (F5).",
        "4. Clique na primeira requisição da lista (o documento da página).",
        "5. Em Cabeçalhos (Headers), ache 'cookie:' dentro de Request Headers.",
        "6. Copie o valor inteiro depois de 'cookie:' (é uma linha longa,",
        "   com vários nome=valor separados por ';').",
        "7. Volte aqui e cole. A colagem fica oculta e nada é enviado:",
        "   a sessão fica só neste aparelho, em arquivo restrito (0600).",
        "",
        "No iPhone/iPad não há F12: faça os passos 1-6 num computador e",
        "transfira o texto direto para cá, apagando qualquer cópia",
        "intermediária em seguida (não deixe a sessão em nota sincronizada),",
        "ou exporte um cookies.txt e use: amdl login --arquivo cookies.txt",
        "Nunca cole sua senha: o programa não pede e não usa senha.",
    ]


def _painel_instrucoes(accent: str, regiao: str) -> None:
    ap = apresentacao(accent)
    print("\n".join(ap.painel("Login Amazon Music — onde pegar o cookie", linhas=instrucoes_cookie(regiao))))


def escolher_regiao(perguntar: Perguntar, atual: str = "", accent: str = "") -> str:
    """Região da conta; Enter mantém a atual ou o Brasil."""
    ap = apresentacao(accent)
    linhas = [f"{i}. {codigo}: {nome}" for i, (codigo, nome) in enumerate(auth.REGIOES.items(), 1)]
    print("\n".join(ap.painel("Região da sua conta Amazon", linhas=linhas)))
    padrao = atual if atual in auth.REGIOES else "com.br"
    while True:
        resposta = perguntar(f"Região (número ou código) [{padrao}]:\n- ").strip().lower()
        if not resposta:
            return padrao
        if resposta in auth.REGIOES:
            return resposta
        if resposta.isdigit() and 1 <= int(resposta) <= len(auth.REGIOES):
            return list(auth.REGIOES)[int(resposta) - 1]
        print(f"[!] região desconhecida: {resposta!r} (use o número ou o código da lista)")


def _confirmar_sem_sessao(sessao: auth.Sessao, perguntar: Perguntar) -> bool:
    if sessao.tem_cookie_de_sessao:
        return True
    print(
        "[!] O material colado não tem nenhum cookie de sessão conhecido\n"
        "    (session-id, at-main, x-main, ubid-*). Provavelmente não é a\n"
        "    sessão logada do music.amazon, ou foi copiado incompleto."
    )
    resposta = perguntar("Guardar mesmo assim? [s/N]:\n- ").strip().lower()
    return resposta in ("s", "sim", "y", "yes")


def executar_login(
    pasta: str | None = None,
    *,
    accent: str = "",
    regiao_atual: str = "",
    arquivo: str = "",
    regiao_forcada: str = "",
    permitir_pular: bool = False,
    perguntar: Perguntar | None = None,
    oculto: Oculto | None = None,
) -> tuple[bool, str]:
    """Fluxo completo. Devolve (guardou, região). Ctrl+C/EOF propagam."""
    perguntar = perguntar or input
    oculto = oculto or getpass.getpass
    estado = auth.estado_login(pasta)
    if estado.get("logado") and not arquivo:
        ap = apresentacao(accent)
        print(
            "\n".join(
                ap.painel(
                    "Login já guardado",
                    pares=[
                        ("Sessão", f"{estado.get('cookies')} cookies neste aparelho"),
                        ("Região", str(estado.get("regiao") or regiao_atual or "não registrada")),
                        ("Origem", str(estado.get("origem") or "colado")),
                    ],
                    linhas=["Enter mantém o login atual; 'trocar' entra com outra sessão."],
                )
            )
        )
        resposta = perguntar("Manter ou trocar? [Enter = manter]:\n- ").strip().lower()
        if resposta not in ("trocar", "t", "novo", "nova"):
            return False, str(estado.get("regiao") or regiao_atual)
    regiao = regiao_atual
    if arquivo:
        sessao = auth.ler_cookies_txt(arquivo, regiao_forcada=regiao_forcada)
        regiao = sessao.regiao or regiao
        if not regiao:
            regiao = escolher_regiao(perguntar, regiao_atual, accent)
            sessao.regiao = regiao
    else:
        regiao = escolher_regiao(perguntar, regiao_atual, accent)
        _painel_instrucoes(accent, regiao)
        while True:
            bruto = oculto("Cole o cookie aqui (oculto) e aperte Enter:\n- ").strip()
            if not bruto and permitir_pular:
                print("Login pulado. Depois é só rodar: amdl login")
                return False, regiao
            try:
                sessao = auth.normalizar_cookie(bruto)
                break
            except AuthError as exc:
                print(f"[!] {exc}")
                resposta = perguntar("Tentar colar de novo? [S/n]:\n- ").strip().lower()
                if resposta in ("n", "nao", "não", "no"):
                    raise
        sessao.regiao = regiao
    if not _confirmar_sem_sessao(sessao, perguntar):
        raise AuthError("login não guardado: material sem cookie de sessão reconhecido")
    destino = auth.salvar_sessao(sessao, pasta)
    ap = apresentacao(accent)
    print(
        "\n".join(
            ap.painel(
                "Login guardado",
                pares=[
                    ("Região", f"{regiao} (music.amazon.{regiao})"),
                    ("Cookies", f"{len(sessao.nomes)} guardados, valor nunca exibido"),
                    ("Arquivo", destino),
                ],
                linhas=[
                    "Formato validado localmente. A conferência da sessão no",
                    "servidor depende de endpoint ainda não verificado na conta",
                    "real; se a sessão vencer, rode amdl login de novo.",
                    "Próximo passo: amdl doctor",
                ],
            )
        )
    )
    return True, regiao
