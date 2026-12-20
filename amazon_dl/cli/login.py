"""Login guiado passo a passo, igual no comando e no assistente.

Principal: OAuth de aparelho, igual aos projetos de referência — o
programa mostra a URL de login, o usuário entra no navegador (senha e
2FA só lá), cai numa página em branco e cola a URL completa; o
programa troca o código por tokens, registra o aparelho e renova
sozinho. Alternativas documentadas: colar o cabeçalho Cookie
(``--cookie``) ou arquivo cookies.txt (``--arquivo``). Pular só no
assistente.

A colagem é oculta (getpass), cada formato é validado com erro
nomeando o problema e nada é gravado se a troca falhar. O fluxo OAuth
ainda não foi verificado na conta real — dito na tela, sem fingir, e
com a alternativa do cookie oferecida se a Amazon recusar.
"""

from __future__ import annotations

import getpass
import warnings
from collections.abc import Callable

from amazon_dl.api import auth, oauth
from amazon_dl.nucleo.exceptions import AuthError
from amazon_dl.ui.apresentacao import apresentacao

Perguntar = Callable[[str], str]
Oculto = Callable[[str], str]


def oculto_padrao(prompt: str) -> str:
    """Colagem oculta de verdade: sem eco desligável, recusa colar.

    ``getpass`` avisa com ``GetPassWarning`` quando não consegue
    desligar o eco e aceita a colagem visível mesmo assim. Segredo
    (URL com código, cookie) não pode aparecer na tela: nesse caso
    erro claro em vez de colagem exposta.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning as exc:
            raise AuthError(
                "este terminal não consegue ocultar a colagem, então nada "
                "foi pedido para não expor o segredo na tela. Rode num "
                "terminal interativo ou use a alternativa: "
                "amdl login --arquivo cookies.txt"
            ) from exc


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


def instrucoes_oauth(url: str = "") -> list[str]:
    # A URL vai fora do painel, sem quebra nem borda: copiar do
    # terminal precisa devolver a URL inteira, caractere a caractere.
    return [
        "1. Abra a URL abaixo no navegador (no iPhone, o Safari mesmo).",
        "2. Faça login na sua conta Amazon (senha e código de",
        "   verificação ficam só no navegador; o programa nunca vê).",
        "3. Depois de entrar, o navegador cai numa página em branco",
        "   ou de erro (maplanding). Isso é normal.",
        "4. Copie a URL completa da barra de endereço dessa página",
        "   e cole aqui. A colagem fica oculta.",
        "",
        "O programa troca o código da URL por tokens, registra este",
        "aparelho na sua conta e renova o acesso sozinho. Se a Amazon",
        "recusar, ele oferece a alternativa: amdl login --cookie",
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


def _fluxo_cookie(
    regiao: str,
    accent: str,
    permitir_pular: bool,
    perguntar: Perguntar,
    oculto: Oculto,
) -> auth.Sessao | None:
    _painel_instrucoes(accent, regiao)
    while True:
        bruto = oculto("Cole o cookie aqui (oculto) e aperte Enter:\n- ").strip()
        if not bruto and permitir_pular:
            print("Login pulado. Depois é só rodar: amdl login")
            return None
        try:
            sessao = auth.normalizar_cookie(bruto)
            break
        except AuthError as exc:
            print(f"[!] {exc}")
            resposta = perguntar("Tentar colar de novo? [S/n]:\n- ").strip().lower()
            if resposta in ("n", "nao", "não", "no"):
                raise
    sessao.regiao = regiao
    return sessao


def _fluxo_oauth(
    regiao: str,
    accent: str,
    permitir_pular: bool,
    perguntar: Perguntar,
    oculto: Oculto,
    transporte: oauth.Transporte | None,
) -> auth.Sessao | None:
    fluxo = oauth.iniciar(regiao)
    ap = apresentacao(accent)
    print(
        "\n".join(
            ap.painel(
                "Login Amazon Music — entrar pelo navegador (OAuth)",
                linhas=instrucoes_oauth(),
            )
        )
    )
    print(f"\n{fluxo.url}\n")
    while True:
        bruto = oculto("Cole a URL final aqui (oculto) e aperte Enter:\n- ").strip()
        if not bruto and permitir_pular:
            print("Login pulado. Depois é só rodar: amdl login")
            return None
        try:
            codigo = oauth.extrair_codigo(bruto)
            break
        except AuthError as exc:
            print(f"[!] {exc}")
            resposta = perguntar("Tentar colar de novo? [S/n]:\n- ").strip().lower()
            if resposta in ("n", "nao", "não", "no"):
                raise
    return oauth.registrar(fluxo, codigo, transporte=transporte)


def executar_login(
    pasta: str | None = None,
    *,
    accent: str = "",
    regiao_atual: str = "",
    arquivo: str = "",
    regiao_forcada: str = "",
    metodo: str = "oauth",
    permitir_pular: bool = False,
    perguntar: Perguntar | None = None,
    oculto: Oculto | None = None,
    transporte: oauth.Transporte | None = None,
) -> tuple[bool, str]:
    """Fluxo completo. Devolve (guardou, região). Ctrl+C/EOF propagam.

    ``metodo="oauth"`` é o principal; ``"cookie"`` e ``arquivo`` são as
    alternativas documentadas. Se o OAuth for recusado, oferece o
    cookie na hora em vez de deixar o usuário sem caminho.
    """
    perguntar = perguntar or input
    oculto = oculto or oculto_padrao
    estado = auth.estado_login(pasta)
    if estado.get("logado") and not arquivo:
        ap = apresentacao(accent)
        metodo_atual = str(estado.get("metodo") or "cookie")
        print(
            "\n".join(
                ap.painel(
                    "Login já guardado",
                    pares=[
                        ("Método", "OAuth (renova sozinho)" if metodo_atual == "oauth" else "cookie"),
                        ("Conta", str(estado.get("cliente_nome") or "não registrada")),
                        ("Região", str(estado.get("regiao") or regiao_atual or "não registrada")),
                        ("Origem", str(estado.get("origem") or metodo_atual)),
                    ],
                    linhas=["Enter mantém o login atual; 'trocar' entra com outra sessão."],
                )
            )
        )
        resposta = perguntar("Manter ou trocar? [Enter = manter]:\n- ").strip().lower()
        if resposta not in ("trocar", "t", "novo", "nova"):
            return False, str(estado.get("regiao") or regiao_atual)
    regiao = regiao_atual
    sessao: auth.Sessao | None
    if arquivo:
        sessao = auth.ler_cookies_txt(arquivo, regiao_forcada=regiao_forcada)
        regiao = sessao.regiao or regiao
        if not regiao:
            regiao = escolher_regiao(perguntar, regiao_atual, accent)
            sessao.regiao = regiao
    else:
        regiao = escolher_regiao(perguntar, regiao_atual, accent)
        if metodo == "cookie":
            sessao = _fluxo_cookie(regiao, accent, permitir_pular, perguntar, oculto)
        else:
            try:
                sessao = _fluxo_oauth(
                    regiao, accent, permitir_pular, perguntar, oculto, transporte
                )
            except AuthError as exc:
                print(f"[!] {exc}")
                resposta = perguntar(
                    "Tentar a alternativa por cookie agora? [s/N]:\n- "
                ).strip().lower()
                if resposta not in ("s", "sim", "y", "yes"):
                    if permitir_pular:
                        print("Seguindo sem login. Depois é só rodar: amdl login")
                        # Sessão antiga mantida: região da tentativa
                        # descartada não pode ir para a configuração.
                        return False, regiao_atual if estado.get("logado") else regiao
                    raise
                sessao = _fluxo_cookie(regiao, accent, permitir_pular, perguntar, oculto)
        if sessao is None:
            return False, regiao_atual if estado.get("logado") else regiao
    if sessao.metodo == "cookie" and not _confirmar_sem_sessao(sessao, perguntar):
        raise AuthError("login não guardado: material sem cookie de sessão reconhecido")
    destino = auth.salvar_sessao(sessao, pasta)
    ap = apresentacao(accent)
    if sessao.metodo == "oauth":
        pares = [
            ("Método", "OAuth de aparelho (renova sozinho)"),
            ("Conta", sessao.cliente_nome or "não informada pela Amazon"),
            ("Região", f"{regiao} (music.amazon.{regiao})"),
            ("Arquivo", destino),
        ]
        linhas = [
            "Tokens guardados neste aparelho, valor nunca exibido.",
            "Catálogo/manifesto ainda dependem de validação na conta",
            "real; se algo recusar, a alternativa é: amdl login --cookie",
            "Próximo passo: amdl doctor",
        ]
    else:
        pares = [
            ("Método", "cookie da sessão do navegador"),
            ("Região", f"{regiao} (music.amazon.{regiao})"),
            ("Cookies", f"{len(sessao.nomes)} guardados, valor nunca exibido"),
            ("Arquivo", destino),
        ]
        linhas = [
            "Formato validado localmente. A conferência da sessão no",
            "servidor depende de endpoint ainda não verificado na conta",
            "real; se a sessão vencer, rode amdl login de novo.",
            "Próximo passo: amdl doctor",
        ]
    print("\n".join(ap.painel("Login guardado", pares=pares, linhas=linhas)))
    return True, regiao
