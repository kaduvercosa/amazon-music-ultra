# Login — passo a passo completo

O Amazon Music não oferece login público para programas de terceiros
(a API oficial é beta fechado para parceiros). Por isso, igual aos
projetos de referência, o amazon-music-ultra usa **a sessão da sua
própria conta no navegador**. Ele nunca pede nem usa sua senha.

## O caminho curto

```bash
amdl login
```

O comando guia tudo na tela: escolhe a região da conta, mostra onde
pegar o cookie, aceita a colagem oculta, valida o formato e guarda a
sessão só neste aparelho (`credentials.json`, permissão 0600). Se já
houver login guardado, ele mostra o estado e pergunta se mantém ou troca.

## Onde pegar o cookie (computador)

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
7. Rode `amdl login`, escolha a região e cole quando pedir. A colagem
   fica oculta (não aparece na tela nem no histórico do terminal).

Erros comuns que o programa detecta e nomeia: colar a URL da página,
colar JSON, colar só um pedaço sem `=`, ou material sem nenhum cookie
de sessão conhecido (`session-id`, `at-main`, `x-main`, `ubid-*`) —
nesse caso ele avisa e só guarda se você confirmar.

## Alternativa: arquivo cookies.txt

Se preferir exportar os cookies do navegador (extensão de exportação
no formato Netscape):

```bash
amdl login --arquivo cookies.txt
```

Só os cookies de domínios `amazon.*` são guardados; o resto do arquivo
é ignorado. Arquivo vencido é recusado com erro claro: faça login de
novo no navegador, exporte outra vez e repita.

## No iPhone/iPad (a-Shell)

Não há F12 no Safari do iOS. Faça os passos do computador uma vez e
transfira o texto direto para o aparelho e apague qualquer cópia
intermediária em seguida (não deixe a sessão em nota sincronizada),
depois rode `amdl login` no a-Shell e cole. Ou exporte o
`cookies.txt` no computador, transfira o arquivo e use
`amdl login --arquivo cookies.txt`.

## Conferir, trocar e sair

```bash
amdl auth          # estado do login (nunca mostra o valor do cookie)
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

- A sessão fica só no seu aparelho, em arquivo restrito (0600), fora do
  `config.ini`. Nunca compartilhe o cookie: quem tem ele entra na sua
  conta.
- Se a sessão vencer ou você trocar a senha, rode `amdl login` de novo.
- A validação do formato é local e real. A conferência da sessão no
  servidor depende de endpoint interno ainda não verificado na conta
  real — o programa diz isso na tela em vez de fingir que conferiu.
