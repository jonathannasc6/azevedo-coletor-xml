# Azevedo Coletor de XML

Programa para instalar **no computador do cliente** que manda para a Azevedo Contabilidade, sozinho e de hora em hora,
os XML das **notas de venda (NF-e 55 e NFC-e 65)** que o emissor do cliente já grava no disco.

A SEFAZ não entrega ao emitente as notas que ele mesmo emitiu (NT 2014.002, cStat 641), e por isso o escritório
não consegue buscá-las sozinho. O coletor pega o XML original no computador onde a nota nasceu.

## O que ele faz

1. **Acha as pastas sozinho.** Procura nos discos as pastas com notas autorizadas dos CNPJs configurados. Faz isso
   na instalação, toda semana e quando uma pasta some ou as notas param de aparecer. Também pega as pastas de mês
   que o emissor ainda vai criar.
2. **Lê só o que pode ir.** Aceita `nfeProc` autorizado (cStat 100/150) em produção, emitido pelo CNPJ da empresa,
   e eventos (cancelamento, CC-e) registrados (135/136). Também lê os XML dentro de `.zip`. Nunca altera, monta ou
   corrige XML.
3. **Manda por e-mail.** Envia lotes `.zip` (até ~14 MB) para a caixa que o **Azevedo Captura Fiscal** já lê. O
   Captura separa por empresa e ignora repetidos. Uma nota só conta como enviada quando o servidor de e-mail aceita.
4. **Avisa quando algo para.** Manda um sinal de vida diário e avisos para o e-mail do escritório quando não acha
   pasta, uma pasta some, as notas param de aparecer, o envio falha há mais de 1 dia ou uma atualização é desfeita.
5. **Se atualiza sozinho.** Uma vez por dia confere o ramo `atualizacoes` deste repositório. Só instala pacote **assinado**
   com a chave do escritório (Ed25519). Se a versão nova não abrir, volta sozinho para a anterior e avisa.

Roda como **SYSTEM** pela tarefa agendada "Azevedo Coletor de XML". Funciona sem ninguém logado e na bateria, e
recupera a rodada perdida quando o computador liga.

## Instalar no cliente

1. Crie (uma vez) uma conta Gmail **só para envio**, ative a verificação em duas etapas e gere uma **senha de app**.
   Não use a caixa que o Captura lê.
2. Rode `AzevedoColetorXML-Setup-<versão>.exe` como administrador e preencha:
   - CNPJ (pode ser mais de um);
   - e-mail remetente e senha de app;
   - e-mail que o Captura lê;
   - e-mail para avisos.

   O instalador já manda um e-mail de teste. Se falhar, ele não segue.
3. **Sem digitar nada:** deixe um `coletor.ini` ao lado do instalador e rode `Setup.exe /S`. Serve para instalar
   pelo acesso remoto.

   ```ini
   [coletor]
   nome=Empresa Exemplo
   cnpjs=11.222.333/0001-81
   remetente=coletor.exemplo@gmail.com
   senha=xxxx xxxx xxxx xxxx
   destino=caixa-do-captura@exemplo.com
   aviso=avisos@exemplo.com
   desde=01/11/2026
   ```

   Salve o `.ini` em "Unicode" se tiver acento. Guarde com cuidado o `.ini` que tiver a senha.

| Onde | O quê |
|---|---|
| `C:\Program Files\AzevedoColetor` | Python, lançador (`iniciar.py`) e a versão do instalador |
| `C:\ProgramData\AzevedoColetor\dados` | configuração, senha cifrada (DPAPI da máquina), estado e log. Só SYSTEM e Administradores |
| `C:\ProgramData\AzevedoColetor\app` | versões vindas da atualização automática |
| `C:\ProgramData\AzevedoColetor\situacao\situacao.html` | situação (Iniciar > Azevedo Coletor de XML) |

## Ramos

| Ramo | Conteúdo |
|---|---|
| `main` | código |
| `atualizacoes` | `ultima.json` + `coletor-app-<versão>.zip` + `.sig`: o que os coletores instalados baixam |
| `instaladores` | `AzevedoColetorXML-Setup-<versão>.exe` para instalar em cliente novo |
| `pacotes` | `coletor-base-python-3.12-win64.zip` (Python para Windows usado para montar o instalador) |

## Publicar uma versão

1. Suba `VERSAO` em `coletor/__init__.py` no `main` e rode os testes (`python -m pytest testes`).
2. `Actions > Publicar versão > Run workflow`, modo `publicar`. O GitHub monta o instalador, assina o pacote com o
   secret `COLETOR_CHAVE_PRIVADA`, confere a assinatura e publica nos ramos `instaladores` e `atualizacoes`, com o
   `ultima.json` por último. Recusa se a versão não for maior que a publicada.
3. O modo `conferir` só verifica se o secret é a chave que os coletores aceitam.

A chave **privada** de assinatura nunca entra neste repositório. Sem ela, ninguém consegue publicar uma atualização
que os coletores aceitem.

## Teste no Windows

`Actions > Teste no Windows > Run workflow`: monta o instalador, roda os testes no Windows, instala em modo silencioso
com XML fictícios, confere senha cifrada, ACL, tarefa agendada, envio e desinstala.
