# Obscure IDE 0.5.8 — WebView2

A interface desktop é feita com React, TypeScript e Tailwind, compilada pelo Vite. No Windows, o pywebview abre a interface local no WebView2. O app final não roda Node/Vite em segundo plano, não baixa scripts de CDN e não leva Electron. O WebView2 Runtime é um requisito do Windows.

## Abrir no Windows

Baixe o ZIP portátil para Windows em [Releases](https://github.com/cheatyus/obscure-ide/releases/latest), extraia a pasta completa e abra **Abrir Obscure.cmd**. A pasta **dist/Obscure/** deve ficar completa junto do EXE. Se estiver testando somente o fonte, gere o bundle em **ui/dist/** e instale as dependências Python no seu próprio ambiente virtual.

## Código e distribuição

- **ui/**: fonte da interface web e lockfile de dependências.
- **app/**: janela nativa, API de arquivos, importação/exportação de extensões e testes automatizados. A execução de comandos no terminal e de arquivos a partir do editor depende de uma ação explícita.
- **code-oss/**: paleta Dark+ original e licença MIT da Microsoft, do [Code - OSS](https://github.com/microsoft/vscode/tree/0ca9a840038e2bf4805f87f38b7dcf47fe2f4147/extensions/theme-defaults).
- **tools/**: script de build para Windows e instruções.
- **dist/**: binário, runtime Python empacotado e recursos. Os arquivos de desenvolvimento não dependem dessa pasta.

Num checkout do Git, rode **.\tools\build-windows.ps1 -BuildFrontend** em PowerShell, na raiz, com Python, Node e npm disponíveis. Use **-BuildFrontend** para recompilar a interface. Sem esse sinalizador, o script reutiliza uma build web pronta em **ui/dist**. A dependência de empacotamento fica em **.build-venv**, isolada das instalações globais.

## Escopo

O Obscure é um editor próprio. A aparência usa convenções de editores de código; a versão mantém o leitor de temas/snippets declarativos, e não executa extensões do VS Code ou do Codex nem scripts abertos no editor. A interface WebView2 melhora a flexibilidade visual, não garante por si só menor uso de RAM. A comparação requer medir a mesma tarefa contra a versão anterior.

### Atalhos e limites

Use Ctrl+Shift+O para abrir uma pasta, Ctrl+O para arquivos, Ctrl+N para rascunho, Ctrl+S para salvar, Ctrl+W para fechar a aba, Ctrl+F para buscar e Ctrl+Shift+M para prévia Markdown. O app abre um arquivo por clique no explorador e não abre uma aba vazia ao iniciar. Rascunhos alterados pedem confirmação ao fechar. O limite da edição de texto é de 16 MiB por arquivo.

O conteúdo do editor não vira HTML ativo. Comandos PowerShell/CMD são editados como texto, e o navegador de arquivos do editor se limita aos itens que você selecionou ou ao workspace aberto. O pacote não depende de conexão com internet para abrir a interface. Para rodar os testes do host, use PYTHONPATH=app e python -m unittest discover -s app/tests.

### Ícones, arquivos com ponto e formatos não textuais

O explorador lista arquivos e pastas com ponto (como .env e .gitignore) quando você abre a pasta deles. Ícones no explorador e nas abas distinguem linguagens e configurações comuns. PNG reconhecido abre em visualização de imagem; arquivos binários podem ser inspecionados em páginas de 4 KiB com deslocamento, bytes hexadecimais e ASCII. Os dois painéis são somente leitura. Arquivos desconhecidos continuam com ícone genérico.

### Markdown

README e arquivos Markdown abrem com editor e prévia lado a lado. Arraste o divisor ou use as setas quando ele estiver focado. Para fechar ou reabrir a prévia, use **Ctrl+Shift+M**. O renderizador CommonMark/GFM reconhece títulos, blocos de código, listas aninhadas, tabelas, citações e listas de tarefas. HTML cru, imagens externas e navegação externa não são executados na prévia.

### Visual

A interface usa Inter, o editor e o painel hex usam JetBrains Mono, e o explorador e as abas reutilizam os ícones Seti do Code - OSS. As fontes são arquivos locais, sem CDN; os avisos de licença acompanham a build.

### Navegação e organização da janela

Use os botões voltar/avançar ou Alt+setas para navegar entre arquivos. O caminho mostra as pastas intermediárias do projeto; clique numa delas para revelá-la no explorador. A largura do explorador é ajustável pelo divisor vertical. As abas têm largura estável e rolagem horizontal, com alterações não salvas à frente das abas limpas.

Ctrl+F abre e fecha a busca do arquivo. Arraste a alça do painel flutuante para reposicionar a busca, ou feche com Esc. O topo tem uma única barra integrada, com os controles de janela do Obscure.

O clique direito nos arquivos do projeto oferece renomear e mover para recuperação. O app não exclui permanentemente: guarda a cópia e um manifesto da origem em %LOCALAPPDATA%\ObscureProject\Recovery. Se não puder mover com segurança, mantém o original. Salve ou feche os arquivos com alterações antes de mover ou renomear a pasta que os contém.

### Procurar no hexadecimal

No painel Hex, escolha **Hex** para buscar pares de dígitos (por exemplo 4D 5A ou 00 FF) ou **Texto UTF-8** para buscar a sequência literal de bytes de um texto. Use anterior/próxima para navegar. O painel mostra o endereço, a grade de bytes e a coluna ASCII com destaque sincronizado. O comando **Ir para endereço** aceita decimal ou hexadecimal no modo indicado. A pesquisa trabalha em blocos e o painel não altera o arquivo.

Em janela maximizada, a área de arraste do cabeçalho restaura o tamanho normal. Maximizar respeita a área útil do monitor e mantém a barra de tarefas visível.

### Menus, workspaces e ferramentas

O explorador tem menus de comandos por contexto. Os atalhos exibidos de recortar/copiar/colar, F2 e Delete valem quando o foco está na árvore; não interferem no texto do editor ou do terminal. Abrir um arquivo com outro aplicativo exige escolher o aplicativo. Excluir usa a recuperação privada do Obscure, não remoção permanente.

Workspaces .obscure-workspace guardam raízes e configurações locais. Selecionar ou importar um workspace não executa scripts. Recentes, perfis e preferências são armazenados no computador. O histórico é de operações locais do Obscure, não é o histórico do Git.

O painel inferior roda sessões locais explícitas de CMD, PowerShell, Python e Node quando disponíveis. A saída do ConPTY é exibida em texto com entrada por linha, não em um emulador completo para aplicações de tela cheia. Nenhuma configuração de execução/proteção do Windows é alterada. O Debug JavaScript usa Node Inspector em loopback, limita-se ao processo iniciado pelo app e permite pausar, continuar e avançar. Requer Node instalado. Não implementa integração DAP genérica, breakpoints de editor avançados ou debug de Python. A aba Portas mostra apenas portas reportadas por sessões próprias, sem varrer a rede. A aba Problemas faz análise de sintaxe nas linguagens suportadas e não executa o conteúdo.

Extensões de tema e snippets continuam declarativas. Não executa extensões do VS Code, não sincroniza configurações pela internet e não envia arquivos a qualquer chat sem integração/autorização explícita.

### Correção 0.5.1

O menu de contexto foi separado em grupos e tem geometria estável. Ele se reposiciona ao abrir perto de uma borda. Se a lista não couber, role dentro do menu. Os atalhos e comandos da versão anterior foram preservados.

### Correção 0.5.2

O painel inferior fica encaixado na coluna central do editor. Os limites de altura preservam a área do código, e os painéis laterais e a barra de status não são cobertos. O seletor de perfil do terminal agora usa os controles visuais do aplicativo. Nomes e ícones de arquivos têm espaçamento fixo no explorador e nas abas.
Use **Visualizar → Layout** para mostrar ou ocultar cada região e restaurar o encaixe padrão.

### Correção 0.5.3

Os menus da barra superior e do clique direito compartilham dimensões e estilos. Grupos e submenus mantêm as listas curtas, com rolagem de segurança apenas quando não há espaço na janela. Salvamento automático mostra um ícone de confirmação e estado acessível no menu Arquivo. A atualização deve substituir só a pasta ativa `Obscure Project` depois de testar e preservar a versão anterior em ZIP.

Em **Configurações → Temas** você encontra Dark+, Dark Modern, Abyss, Monokai, Solarized Dark, Light Modern, Solarized Light e dois temas de alto contraste (claro e escuro). São paletas locais; não precisam de internet. A escolha fica no perfil, e temas declarativos importados continuam disponíveis.

### Minimapa e menus na 0.5.8

- O minimapa usa texto maior em arquivos curtos e marcas compactas quando há muitas linhas. A faixa continua delimitando só as linhas visíveis. A paleta de sintaxe distingue trechos de código e elementos do Markdown, como títulos, links e blocos de código.
- Passe o mouse sobre uma opção com seta para ver o submenu ao lado. Quando faltar espaço, ele abre do outro lado. Clique, toque e navegação por setas continuam disponíveis.

### Correções e layout na 0.5.7

- O destaque do **Minimapa** acompanha as linhas realmente visíveis. A pintura, a área destacada e o arraste usam a mesma escala, mesmo quando sobra espaço embaixo.
- O editor distingue guias neutras de recuo do escopo ativo. O realce de abertura e fechamento usa a estrutura sintática, quando o parser da linguagem consegue validar o par.
- As abas mantêm a largura e rolam na horizontal. Ao trocar de aba, o título e o botão de fechar ficam visíveis. Os ícones de tipo de arquivo ficaram menores.
- No **Explorador**, arraste as alças das seções e das raízes; com uma alça focada, use ↑ ou ↓. A ordem é visual, fica nas preferências e não move arquivos.
- A transição de abertura usa só uma mudança breve de opacidade e respeita a redução de movimento. Menus, busca, terminal e visualizadores compartilham os tokens de tema. **Dracula** agora é um tema local.

### Editor na 0.5.6

- **Visualizar → Minimapa** alterna o mapa de rolagem. Arraste a área realçada ou navegue com as setas quando ela estiver em foco. O código também ganhou guias de recuo, destaque de pares e uma coluna de números separada.
- **Botão direito no código** tem recortar, copiar, colar, seleção exata de ocorrências e paleta. A formatação JSON mantém nomes duplicados e valores numéricos como escritos.
- **JavaScript e TypeScript** têm formatação, definições, referências, hierarquia de chamadas, correções rápidas, renomeação e refatorações no menu. A análise roda localmente sob demanda nos arquivos abertos. Renomeações, correções e refatorações mostram uma revisão antes de aplicar e não gravam arquivos automaticamente.
- A seleção de texto e o tema ativo ganharam contraste. As transições curtas não afetam a digitação e seguem a preferência do sistema para reduzir movimento.
- No modo janela, as bordas e os cantos permitem redimensionar sem colocar outra faixa no topo.

A análise local não indexa todo o workspace e suas dependências. Adicionar ao chat cria só uma referência num rascunho local, sem enviar código nem chamar IA.

### Correção 0.5.5

A janela espera a API do WebView2 ficar disponível antes de carregar as preferências e ativar o editor. A correção não redefine os perfis existentes. O autoteste do executável confere a hidratação da interface com uma preferência gravada em uma pasta temporária.

### Alterações 0.5.4

O botão **+** inicia o perfil padrão; a seta ao lado oferece perfil, divisão e nova janela. **Ações do terminal** dá acesso à busca da saída, ao histórico, à limpeza, à personalização e à execução explícita de arquivos e tarefas. Configurações também abrem pela engrenagem junto da barra lateral. Veja a lista e as limitações em **docs/TERMINAL-0.5.4.md**.
