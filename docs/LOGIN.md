# Login — passo a passo completo

O login principal é **OAuth de aparelho**, igual aos projetos de
referência: o programa mostra a URL de login da Amazon, você entra no
navegador, cai numa página em branco e cola a URL completa dela. O
programa troca o código por tokens, registra este aparelho na sua
conta e renova o acesso sozinho. **Ele nunca pede nem usa sua senha**
— senha e código de verificação (2FA) ficam só no navegador.

> Estado honesto: esse é o fluxo interno do app mobile, não um fluxo
> público para terceiros. Ele já foi confirmado na conta/aparelho
> real do dono (2026-12-20). Se a Amazon recusar, o programa nomeia o
> passo e oferece a alternativa por cookie na hora.

## O caminho curto (OAuth)

```bash
amdl login
```

1. Escolha a região da conta (Enter mantém `com.br`).
2. Abra a URL que o programa mostrar, no navegador que quiser — no
   iPhone/iPad, o Safari mesmo, sem precisar de computador.
3. Faça login na sua conta Amazon (pode pedir a senha duas vezes e
   um CAPTCHA; é o comportamento conhecido desse fluxo).
4. Depois de entrar, o navegador cai numa **página em branco ou de
   erro** (`maplanding`). Isso é normal.
5. Copie a **URL completa** da barra de endereço dessa página, cole
   no programa e aperte Enter. A colagem fica oculta (não aparece na
   tela nem no histórico do terminal; só surgem pontinhos conforme
   ela chega) e o programa pega só o código de autorização de dentro
   da URL. A leitura aceita a URL longa em pedaços e até com quebra
   de linha no meio. No a-Shell não há terminal de verdade (o stdin
   é um pipe somente leitura): o prompt e os pontinhos vão para o
   stderr, nunca para o canal de leitura, e a colagem chega numa
   rajada só, igual pelo teclado interno ou externo. Se nenhum
   caminho oculto existir, o programa avisa na tela e lê a colagem
   visível, em vez de recusar e deixar o login impossível; apague a
   tela depois nesse caso. Nunca cole essa URL em
   outro lugar (chat, nota): ela traz o código da sua conta.

O programa troca o código da URL por tokens, registra o aparelho e
guarda tudo só neste aparelho (`credentials.json`, permissão 0600).
O access token renova sozinho a partir do refresh token. Se já houver
login guardado, ele mostra o estado e pergunta se mantém ou troca.

Erros comuns que o programa detecta e nomeia: colar texto que não é
URL, colar a URL da página de login em vez da final, ou URL sem o
código de autorização (copiada cortada antes do `?`).

## Depois do login: o download pede o .wvd

Login não basta para baixar: o stream é protegido por Widevine e o
download usa o seu CDM (`.wvd`) como extra opcional: coloque o
arquivo na pasta Documents do a-Shell e rode `amdl doctor` — a
descoberta é automática e o caminho fica registrado junto das
credenciais (`Documents/.amazon-music-ultra`). Passo a passo e
segurança em [WIDEVINE.md](WIDEVINE.md). Login só por cookie também
não baixa (a API mobile exige o aparelho registrado no OAuth) — ele
serve para estado/diagnóstico; para baixar, rode o login OAuth.

## Alternativa: cookie da sessão do navegador

Se o OAuth for recusado, dá para entrar com o cookie da sessão já
logada no navegador:

```bash
amdl login --cookie
```

No computador:

1. Abra <https://music.amazon.com.br> (ou o domínio da sua região) e
   faça login na sua conta.
2. Aperte **F12** (ou Ctrl+Shift+I) para abrir as ferramentas do
   navegador.
3. Abra a aba **Rede** (Network) e recarregue a página (**F5**).
4. Clique na primeira requisição da lista (o documento da página).
5. Em **Cabeçalhos** (Headers), ache `cookie:` dentro de
   **Request Headers**.
6. Copie o **valor inteiro** depois de `cookie:` — é uma linha longa,
   com vários `nome=valor` separados por `;`, começando geralmente com
   `session-id=...`.
7. Rode `amdl login --cookie`, escolha a região e cole quando pedir.

No iPhone/iPad não há F12: prefira o OAuth acima, que funciona no
Safari. Para o cookie, faça os passos num computador e transfira o
texto direto para o aparelho, apagando qualquer cópia intermediária
em seguida (não deixe a sessão em nota sincronizada).

## Alternativa: arquivo cookies.txt

```bash
amdl login --arquivo cookies.txt
```

Só os cookies de domínios `amazon.*` são guardados; o resto do arquivo
é ignorado. Arquivo vencido é recusado com erro claro: faça login de
novo no navegador, exporte outra vez e repita.

## Conferir, trocar e sair

```bash
amdl auth          # estado do login (nunca mostra segredo)
amdl login         # manter ou trocar a sessão guardada
amdl logout        # apagar a sessão deste aparelho
amdl doctor        # diagnóstico completo
```

## Região da conta

A região define o domínio (`music.amazon.com.br`, `.com`, `.co.uk`...)
e o catálogo que a conta vê. O login pergunta e grava em `region` no
`config.ini`; dá para ajustar depois:

```bash
amdl config set region com.br
```

## Segurança

- Tokens e cookie ficam só no seu aparelho, em arquivo restrito
  (0600), fora do `config.ini`. Nunca compartilhe a URL final do
  login, o cookie ou os tokens: quem tem um deles entra na sua conta.
- Se trocar a senha ou desautorizar o aparelho, rode `amdl login` de
  novo.
- Catálogo, busca e manifesto ainda dependem de validação na conta
  real — o programa diz isso na tela em vez de fingir que conferiu.
