# Obscure IDE

**Editor de código portátil para Windows, com explorador, terminal e prévias integrados.**

[Baixar para Windows x64](https://github.com/cheatyus/obscure-ide/releases/latest) · [Notas de versão](https://github.com/cheatyus/obscure-ide/releases) · [Histórico do projeto](docs/HISTORICO-GIT.md)

O Obscure IDE usa o WebView2 já instalado no Windows para exibir a interface, sem empacotar o Chromium do Electron. Depois de extrair o ZIP, você pode editar arquivos locais sem instalar Python, Node ou Vite.

![Obscure IDE com o explorador, o editor JavaScript e a lupa do minimapa abertas num projeto de exemplo](docs/assets/workbench.png)

## Comece por aqui

1. Baixe o arquivo **Windows x64 portable.zip** na [versão mais recente](https://github.com/cheatyus/obscure-ide/releases/latest).
2. Extraia a pasta inteira. Não execute o aplicativo de dentro do ZIP.
3. Abra **`Abrir Obscure.cmd`** e use **Abrir pasta** para começar num projeto.

É necessário ter o [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) instalado. O editor usa arquivos locais; os comandos que você rodar no terminal podem acessar a rede conforme o programa escolhido.

## O que você pode fazer

| Área | Recursos |
| --- | --- |
| **Editor** | Abas de largura fixa, navegação por pastas, edição lado a lado, busca no documento, minimapa, guias de recuo e destaque de chaves. |
| **Pré-visualização** | Markdown com painel redimensionável, PNG e inspeção hexadecimal somente leitura, com busca por texto ou bytes. Objetos `.obj` compilados abrem em hexadecimal; Wavefront OBJ em texto continua editável. |
| **Workspaces** | Várias raízes, arquivos recentes, perfis de preferências, Explorer reorganizável e comandos com atalhos visíveis. |
| **Realce de sintaxe** | C/C++, C#, Visual Basic e outras linguagens, tanto em arquivos de código quanto em blocos de código Markdown. |
| **JavaScript / TypeScript** | Definições, referências, hierarquia de chamadas, formatação e ações de código locais nos arquivos abertos. Renomeações e correções passam por revisão antes de aplicar. |
| **Terminal e painéis** | Sessões CMD, PowerShell, Python e Node (quando disponíveis), saída, problemas e [execução, compilação e depuração pelo editor](docs/EXECUCAO.md). |
| **Aparência** | Temas locais claros, escuros e de alto contraste, personalização de layout e suporte à preferência de reduzir movimento. |
| **Idiomas** | Português (Brasil), inglês, français, italiano e русский, com idioma salvo por perfil. |

Para iniciar um jogo C++, use [▶ Iniciar sem depurar](docs/EXECUCAO.md#executar-um-projeto-c) no `.vcxproj`, `.sln` ou `.slnx`: ele abre a saída já compilada. Para abrir um arquivo específico, [escolha um `.exe` existente](docs/EXECUCAO.md#abrir-um-exe-existente).

Atalhos iniciais: **Ctrl+O** abre arquivos, **Ctrl+Shift+O** abre pasta, **Ctrl+Shift+P** abre a paleta de comandos, **Ctrl+F** busca no arquivo e **Ctrl+Shift+M** alterna a prévia Markdown. Você pode consultar e alterar atalhos nas preferências.

Se o Terminal estiver como aba ou em uma lateral, procure **Acoplar abaixo do editor** na paleta de comandos ou no menu **Painel**. Você também pode arrastar o Terminal para o alvo na borda inferior do editor. A posição volta a **Embaixo**, com alinhamento **Centralizado**, sem reiniciar a sessão.

O **X** de cada barra lateral esconde só aquela região, sem apagar a organização. Para reabrir a secundária, use **Visualizar → Organizar áreas → Barra lateral secundária**.

### Mover arquivos no Explorador

Arraste um arquivo ou pasta até outra pasta ou a raiz aberta do workspace e solte quando o destino estiver destacado. As abas abertas acompanham a mudança no disco. Salve as alterações antes de mover; itens com o mesmo nome nunca são sobrescritos. Para mover pelo teclado, recorte o item, selecione o destino e cole.

### Organizar a área de trabalho

Abra **Visualizar → Organizar áreas** ou procure o comando desejado na paleta. O painel pode ficar acima, abaixo ou ao lado do editor. Arraste a alça do painel para uma das áreas destacadas, ou escolha a posição pelo menu. As barras laterais e a de atividades têm posição própria; os divisores aceitam mouse e teclado. Posições, visibilidade e tamanhos são salvos no perfil, e **Restaurar layout padrão** não altera temas, atalhos ou arquivos.

Em **Alinhamento do painel**, **Centralizado** limita o painel horizontal à área de código e deixa de fora a faixa da lupa/minimapa quando ela está visível na borda direita. **Esquerda** e **Direita** incluem apenas a lateral correspondente, enquanto **Justificado** usa a largura das duas laterais sem sobrepô-las. A distinção entre posição e alinhamento segue o [sistema de layout do Code - OSS](https://github.com/microsoft/vscode/blob/4689225ffc257761d749d79f21ab11bc201f4a65/src/vs/workbench/browser/layout.ts#L2635-L2658).

Para montar a grade do editor, arraste uma aba ou a alça do grupo. Solte **no centro** para juntar, ou **numa borda** para criar outra divisão. Você pode fazer novas divisões dentro das existentes e ajustar cada separador. O grupo ativo tem um selo numerado. As ações de nova aba, dividir, mover e mesclar ficam no menu único **Ações do grupo ativo**, ao lado da engrenagem (na barra superior se a de status estiver oculta). Para reordenar as abas da mesma faixa, arraste até a marca de inserção, ou use **Alt+Shift+←/→** com a aba em foco.

Os grupos das ferramentas funcionam de forma semelhante entre painel e barras laterais: você pode reunir, por exemplo, Terminal e Explorador como abas do mesmo grupo, ou dividi-los de novo. Arraste pelo título da ferramenta ou use o menu de encaixe. Mover a ferramenta não encerra a sessão do Terminal. O perfil guarda a geometria e a posição das ferramentas, sem gravar abas abertas, rascunhos ou caminhos como parte do layout.

### Ler código pelo minimapa

O trilho continua mostrando a posição no arquivo inteiro. Para ler de perto, passe o mouse sobre o trecho ou use o botão de lupa: a lente mostra as linhas vizinhas em fonte maior, sem apertar o editor. Você pode fixar a lente e usar **Esc** para fechá-la.

### Idioma da interface

Em **Configurações → Idioma da interface**, escolha seu idioma. A escolha vale para o perfil ativo e não modifica arquivos, nomes, código ou a saída de programas externos.

## Limites atuais

O Obscure IDE é um editor próprio, não uma distribuição do VS Code. Pode importar **temas e snippets declarativos compatíveis**, mas não executa extensões do VS Code. A análise JS/TS é local e não indexa todas as dependências do workspace. A depuração pelo botão do editor está disponível para Node.js no painel Debug e Python no Terminal. A aba Portas lista portas conhecidas das sessões, sem encaminhamento. O [Chat está em prévia](docs/CHAT.md): o rascunho fica local e mensagens só são enviadas ao provedor escolhido após confirmação.

Abrir um arquivo não o executa. A prévia Markdown não executa HTML ou scripts externos. Executar um arquivo ou comando no terminal é uma ação separada.

## Desenvolver e empacotar

Requisitos de desenvolvimento: **Windows x64**, WebView2, Python, Node.js e npm. Clone o repositório e rode, em PowerShell:

```powershell
.\tools\build-windows.ps1 -BuildFrontend
```

O script compila o React/TypeScript com Vite e gera **`dist/Obscure/Obscure.exe`** com PyInstaller. As dependências Python de build ficam no ambiente virtual do projeto. A interface compilada não precisa de um servidor Vite em execução.

| Pasta | Conteúdo |
| --- | --- |
| `app/` | Host Python/pywebview, arquivos, preferências, sessões e testes do backend. |
| `ui/` | Interface React/TypeScript, CodeMirror e testes de integração. |
| `tools/` | Build Windows e empacotamento do fonte. |
| `docs/` | Histórico, notas técnicas e documentação de recursos. |

Para checar o backend no PowerShell:

```powershell
$env:PYTHONPATH = 'app'
python -m unittest discover -s app/tests
```

Na pasta `ui`, use `npm ci` e `npm run build` para verificar tipos e compilar a interface. Os testes Playwright em `ui/tests` usam dados sintéticos e uma interface compilada localmente.

## Contribuir

Ao relatar um problema, inclua a versão do Obscure, a versão do Windows, o idioma, o zoom da interface e passos curtos para reproduzir. Use arquivos de exemplo que possam ser compartilhados, sem expor credenciais ou código privado. Para uma alteração, prefira commits pequenos e inclua um teste de regressão quando possível.

## Versões e licenças

A branch `main` acompanha a versão estável. As tags antigas permanecem acessíveis; os ZIPs portáteis ficam em **Releases**, não no histórico do código. Consulte o [histórico Git](docs/HISTORICO-GIT.md) para saber como as primeiras versões foram importadas.

Código do projeto sob [licença MIT](LICENSE). Os avisos do Code - OSS, das fontes e dos temas reaproveitados ficam em `code-oss/`, `notices/` e `ui/public/notices/`.


## Revisão 0.6.8-r5

Compositor do chat redesenhado: painel integrado, menus compactos acima da caixa, seletores de modelo e agente e respostas em Markdown. Modos de acesso exibidos como prévia visual, sem execução de comandos. A versão dentro do aplicativo continua 0.6.8.
