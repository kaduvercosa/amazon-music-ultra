"""Login guiado passo a passo, igual no comando e no assistente.

Principal: OAuth de aparelho, igual aos projetos de referência — o
programa mostra a URL de login, o usuário entra no navegador (senha e
2FA só lá), cai numa página em branco e cola a URL completa; o
programa troca o código por tokens, registra o aparelho e renova
sozinho. Alternativas documentadas: colar o cabeçalho Cookie
(``--cookie``) ou arquivo cookies.txt (``--arquivo``). Pular só no
assistente.

A colagem é oculta e lida em modo cru do terminal (sem eco e sem o
limite de linha do modo canônico, que no a-Shell quebrava a colagem
da URL longa), cada formato é validado com erro
nomeando o problema e nada é gravado se a troca falhar. Prompt e
pontinhos vão para o stderr, nunca para o descritor de leitura: no
a-Shell o stdin é um pipe somente leitura (com ``isatty`` virtual e
``termios`` simulado, cujo ``tcgetattr`` liga o modo interativo sem
eco), e escrever o prompt nele descartava o candidato antes de ler
qualquer byte — a colagem não era aceita em nenhum teclado. Sem
nenhum caminho oculto, a leitura degrada para visível avisando na
tela antes, em vez de recusar e deixar o login impossível. O fluxo
OAuth ainda não foi verificado na conta real — dito na tela, sem
fingir, e com a alternativa do cookie oferecida se a Amazon recusar.
"""

from __future__ import annotations

import codecs
import getpass
import os
import select
import sys
import warnings
from collections.abc import Callable

from amazon_dl.api import auth, oauth
from amazon_dl.nucleo.exceptions import AuthError
from amazon_dl.ui.apresentacao import apresentacao

Perguntar = Callable[[str], str]
Oculto = Callable[[str], str]


# Teto generoso para a colagem (URL final tem centenas de caracteres;
# cookie, poucos milhares). Acima disso é colagem errada, não segredo.
_LIMITE_COLAGEM = 65536
# Depois de um Enter, quanto esperar por continuação da colagem antes
# de concluir: colar no a-Shell pode entregar a URL em pedaços e até
# com quebra de linha no meio; Enter de verdade não traz nada atrás.
_ESPERA_CONTINUACAO = 0.25


class _TerminalSemModoCru(Exception):
    """O descritor não aceita termios/modo cru (ex.: /dev/tty do a-Shell).

    No aparelho real, abrir ``/dev/tty`` funcionava, mas o
    ``termios.tcgetattr`` nele levantava ``[Errno 9] Bad file
    descriptor`` logo depois de confirmar a região -- erro cru, sem
    fallback, e o login morria antes da colagem. Quem chama tenta o
    próximo candidato (o stdin, onde a pessoa digita) e,
    se nenhum aceitar, degrada com erro claro, nunca com Errno cru.
    """


def _candidatos_tty() -> list[tuple[int, bool]]:
    """Descritores candidatos à leitura oculta, em ordem de preferência.

    Devolve pares (descritor, fechar_depois). O stdin vem primeiro:
    quando ele é um terminal, é nele que a pessoa está digitando.
    No a-Shell o ``/dev/tty`` abriu mas recusou ``tcgetattr`` com
    EBADF no aparelho real, então ele não pode ser a única opção.
    O ``/dev/tty`` continua
    como candidato para stdin redirecionado. Mesmo aparelho dos dois
    lados entra duas vezes de propósito: identidade de dispositivo
    não garante os mesmos direitos de leitura, e descartar o
    segundo pela deduplicação já jogou a colagem longa no getpass
    canônico, que trunca no limite de linha e podia gravar cookie
    cortado. Prompt/pontinhos não pesam mais nessa escolha: vão
    para o stderr, nunca para o descritor de leitura (no a-Shell o
    stdin é pipe somente leitura e escrever nele descartava o
    candidato antes de qualquer byte da colagem).
    """
    candidatos: list[tuple[int, bool]] = []

    def _adicionar(fd: int, fechar: bool) -> None:
        candidatos.append((fd, fechar))

    try:
        fd_stdin = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        fd_stdin = None
    if fd_stdin is not None and os.isatty(fd_stdin):
        _adicionar(fd_stdin, False)
    try:
        fd_tty = os.open("/dev/tty", os.O_RDWR)
    except OSError:
        fd_tty = None
    if fd_tty is not None:
        _adicionar(fd_tty, True)
    return candidatos


def _mostrar(texto: str) -> None:
    """Escreve prompt/pontinhos no stderr, nunca no fd de leitura.

    No a-Shell o stdin é a ponta de leitura de um pipe: escrever nele
    falha com EBADF e era isso que descartava o candidato stdin
    antes de ler qualquer byte da colagem (diagnóstico no fonte do
    a-Shell: sem PTY, ``isatty`` virtual, colagem como uma rajada só
    de bytes, igual nos dois teclados). Falha ao mostrar nunca pode
    derrubar a leitura.
    """
    bruto = texto.encode("utf-8", "replace")
    try:
        os.write(sys.stderr.fileno(), bruto)
        return
    except (AttributeError, OSError, ValueError):
        pass
    try:
        sys.stderr.write(texto)
        sys.stderr.flush()
    except (AttributeError, OSError, ValueError):
        pass


def _ler_oculto_tty(fd: int, prompt: str) -> str:
    """Lê a colagem em modo cru: sem eco, sem limite de linha.

    O ``getpass`` lê em modo canônico, cujo buffer de linha e cuja
    entrega em pedaços quebram a colagem longa no a-Shell (a URL
    final do OAuth tem centenas de caracteres e chegava cortada ou
    travada). Aqui o terminal vai para modo cru (sem eco, sem
    canônico, Ctrl+C continua valendo), a leitura aceita a colagem
    em rajadas de qualquer tamanho, ignora quebra de linha que venha
    no meio da rajada e os marcadores de colagem do terminal
    (bracketed paste), e só conclui no Enter sem continuação atrás.
    Nada do segredo é ecoado: só um ponto a cada 64 caracteres, para
    a pessoa saber que a colagem chegou.

    No a-Shell não há PTY: o stdin é um pipe somente leitura com
    ``isatty`` virtual e ``termios`` simulado -- ``tcgetattr``
    inventa as flags e liga o modo interativo (bytes direto no
    pipe, sem eco e sem editor de linha), ``tcsetattr`` é no-op.
    Por isso prompt e pontinhos vão para o stderr (``_mostrar``) e
    nunca para ``fd``: escrever no fd de leitura falhava e o
    candidato era descartado antes da colagem, em qualquer teclado.
    """
    import termios

    try:
        anterior = termios.tcgetattr(fd)
        cru = termios.tcgetattr(fd)
    except (OSError, termios.error) as exc:
        # Descritor que não é terminal de verdade (a-Shell: /dev/tty
        # abre, mas tcgetattr dá EBADF): quem chama tenta o próximo
        # candidato em vez de mostrar o Errno cru para a pessoa.
        raise _TerminalSemModoCru(str(exc)) from exc
    # lflag: sem eco, sem canônico e sem sinal — Ctrl+C/Ctrl+D chegam
    # como byte e são tratados aqui, igual em qualquer terminal.
    cru[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG | termios.IEXTEN)
    cru[6][termios.VMIN] = 1
    cru[6][termios.VTIME] = 0
    caracteres: list[str] = []
    pontos = 0
    em_colagem_sinalizada = False
    decodificador = codecs.getincrementaldecoder("utf-8")("replace")
    pendente = ""
    try:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, cru)
        except (OSError, termios.error) as exc:
            raise _TerminalSemModoCru(str(exc)) from exc
        _mostrar(prompt)
        while True:
            try:
                bruto = os.read(fd, 4096)
            except OSError as exc:
                raise AuthError(
                    "este terminal não aceitou a leitura oculta da "
                    "colagem, então nada foi guardado. Tente de novo "
                    "num terminal interativo ou use a alternativa: "
                    "amdl login --arquivo cookies.txt"
                ) from exc
            if not bruto:
                raise EOFError
            texto = pendente + decodificador.decode(bruto)
            pendente = ""
            indice = 0
            concluiu = False
            while indice < len(texto):
                char = texto[indice]
                indice += 1
                if char == "\x1b":
                    # Sequência do terminal (colagem sinalizada, setas):
                    # consome a sequência inteira e ignora; o fim da
                    # colagem sinalizada conclui como um Enter. Sequência
                    # partida entre rajadas espera o resto, para o
                    # marcador não vazar para dentro do texto colado.
                    resto = texto[indice:]
                    if resto.startswith("[201~"):
                        em_colagem_sinalizada = False
                        concluiu = True
                        indice += len("[201~")
                        break
                    if resto.startswith("[200~"):
                        em_colagem_sinalizada = True
                        indice += len("[200~")
                        continue
                    if not resto or resto[0] in "[O":
                        # CSI (ESC [ parâmetros final) ou SS3 (ESC O final).
                        fim = 1
                        while fim < len(resto) and "0" <= resto[fim] <= "?":
                            fim += 1
                        while fim < len(resto) and " " <= resto[fim] <= "/":
                            fim += 1
                        if fim >= len(resto):
                            pendente = "\x1b" + resto
                            indice = len(texto)
                            break
                        indice += fim + 1
                        continue
                    # Esc + tecla imprimível é atalho (Alt+letra): consome
                    # os dois, para a letra não entrar no texto colado.
                    # Esc antes de Ctrl+C/Enter não engole a tecla.
                    if resto[0].isprintable():
                        indice += 1
                    continue
                if char in ("\r", "\n"):
                    # Dentro da colagem sinalizada, quebra é do texto
                    # colado, mesmo com pausa depois dela. Fora dela,
                    # quebra no meio da rajada é continuação; Enter de
                    # verdade é o que não traz nada atrás.
                    if em_colagem_sinalizada or indice < len(texto):
                        continue
                    try:
                        prontos, _, _ = select.select(
                            [fd], [], [], _ESPERA_CONTINUACAO
                        )
                    except (OSError, ValueError):
                        prontos = []
                    if prontos:
                        continue
                    concluiu = True
                    break
                if char == "\x03":
                    raise KeyboardInterrupt
                if char == "\x04":
                    if not caracteres:
                        raise EOFError
                    concluiu = True
                    break
                if char in ("\x7f", "\x08"):
                    if caracteres:
                        caracteres.pop()
                    continue
                if char < " " and char != "\t":
                    continue
                caracteres.append(char)
                if len(caracteres) > _LIMITE_COLAGEM:
                    raise AuthError(
                        "a colagem passou do tamanho esperado e foi "
                        "descartada sem guardar nada. Cole só a URL "
                        "completa da página final do login"
                    )
                if len(caracteres) // 64 > pontos:
                    pontos = len(caracteres) // 64
                    _mostrar("•")
            if concluiu:
                break
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, anterior)
        except (OSError, termios.error):
            pass  # restaurar nunca mascara o resultado nem o Ctrl+C
        _mostrar("\n")
    return "".join(caracteres)


def _mostrar_na_tela(texto: str) -> None:
    """Aviso/prompt da colagem visível onde a pessoa realmente vê.

    Com o stderr redirecionado, avisar só nele escondia o aviso de
    quem cola com eco ativo -- credencial exposta sem saber. Se o
    stderr não é terminal, o aviso vai para o stdout, onde o resto
    da interface já aparece.
    """
    try:
        if os.isatty(sys.stderr.fileno()):
            _mostrar(texto)
            return
    except (AttributeError, OSError, ValueError):
        pass
    try:
        print(texto, end="", flush=True)
    except (OSError, ValueError):
        _mostrar(texto)


def _ler_visivel(prompt: str) -> str:
    """Último recurso: colagem visível, avisada antes na tela.

    Só quando nenhum caminho oculto existe (sem candidato em modo
    cru e o getpass sem conseguir desligar o eco ou quebrando no
    descritor). Recusar aqui deixava o login impossível no aparelho
    real; degradar avisando é melhor que travar -- a pessoa decide
    colar sabendo que aparece, e apaga a tela depois. A colagem pode
    ter quebra de linha no meio (cookie partido, código da URL após
    a quebra): lê linhas até uma linha vazia concluir, para nunca
    guardar fragmento truncado no lugar da sessão anterior. Linha
    vazia logo na primeira devolve vazio (pular no assistente) e
    EOF com conteúdo conclui; EOF sem nada continua EOF, para o
    Ctrl+D não virar colagem vazia silenciosa.
    """
    _mostrar_na_tela(
        "[!] Este terminal não aceitou a leitura oculta: a colagem vai\n"
        "    aparecer na tela. Cole, aperte Enter duas vezes (linha\n"
        "    vazia conclui) e apague a tela depois (a alternativa sem\n"
        "    colar é: amdl login --arquivo cookies.txt).\n"
    )
    _mostrar_na_tela(prompt)
    linhas: list[str] = []
    tamanho = 0
    while True:
        try:
            linha = sys.stdin.readline()
        except (AttributeError, OSError, ValueError) as exc:
            raise AuthError(
                "este terminal não aceitou nem a leitura visível da "
                "colagem, então nada foi guardado. Use a alternativa: "
                "amdl login --arquivo cookies.txt"
            ) from exc
        if not linha:  # EOF
            if not linhas:
                raise EOFError
            break
        linha = linha.rstrip("\r\n")
        if not linha:
            break  # linha vazia conclui (ou pula, se for a primeira)
        tamanho += len(linha) + 1
        if tamanho > _LIMITE_COLAGEM:
            raise AuthError(
                "a colagem passou do tamanho esperado e foi "
                "descartada sem guardar nada. Cole só a URL "
                "completa da página final do login"
            )
        linhas.append(linha)
    return "\n".join(linhas)


def oculto_padrao(prompt: str) -> str:
    """Colagem oculta de verdade; sem caminho oculto, degrada avisando.

    Segredo (URL com código, cookie) não pode aparecer na tela. Com
    terminal POSIX, lê em modo cru (``_ler_oculto_tty``), que aceita
    a colagem longa do a-Shell, tentando cada descritor candidato:
    um que recuse termios (o ``/dev/tty`` do a-Shell dá EBADF) não
    derruba o login -- o próximo candidato assume. Sem terminal ou
    sem ``termios`` (Windows), cai para o ``getpass``: ele avisa com
    ``GetPassWarning`` quando não consegue desligar o eco -- aqui
    isso, e OSError cru do terminal também, degradam para a leitura
    visível avisada (``_ler_visivel``) em vez de recusar a colagem
    e deixar o login impossível.
    """
    try:
        import termios  # noqa: F401
    except ImportError:
        candidatos: list[tuple[int, bool]] = []
    else:
        candidatos = _candidatos_tty()
    try:
        for fd, _fechar in candidatos:
            try:
                return _ler_oculto_tty(fd, prompt)
            except _TerminalSemModoCru:
                continue  # próximo candidato; nada foi lido ainda
    finally:
        for fd, fechar in candidatos:
            if fechar:
                os.close(fd)
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except (getpass.GetPassWarning, OSError):
            return _ler_visivel(prompt)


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
        "   e cole aqui, depois aperte Enter. A colagem fica oculta",
        "   (só aparecem pontinhos conforme ela chega) e o programa",
        "   pega só o código de autorização de dentro da URL.",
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
