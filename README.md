# Obscure Project 0.3

Editor de código em Python com Tk, sem Electron. Tem abas, explorador de pastas com carregamento sob demanda, busca local, edição e salvamento de arquivos de texto e a paleta Dark+ oficial do Code - OSS.

## Usar no Windows

- Abra **Abrir Obscure.cmd**. Ele usa o executável quando disponível e recorre ao Python com Tcl/Tk quando você baixou apenas o fonte.
- Se o executável estiver incluído, abra **dist\Obscure\Obscure.exe**. Mantenha a pasta inteira de distribuição junto do executável.
- **Ctrl+Shift+O** abre uma pasta no explorador. Expanda pastas e clique uma vez em um arquivo. Use o **×** da aba ou **Ctrl+W** para fechar. Ao abrir um arquivo, a aba de boas-vindas sem alterações sai do caminho; conteúdo editado nunca é descartado automaticamente. **Ctrl+F** busca no arquivo atual e **F3** avança.
- **Ctrl+Shift+M** ou **Visualizar → Prévia Markdown** mostra títulos, listas, citações e blocos de código de um README/Markdown em um painel dentro do editor. A prévia não executa HTML nem carrega imagens da internet.
- O editor abre arquivos de texto mesmo que a extensão seja desconhecida. O destaque é básico e só se aplica a formatos reconhecidos, como Markdown/README, XML, JSON, JavaScript, Python, CMD e PowerShell. Binários e codificações sem suporte são recusados em vez de serem alterados.

## Extensões

No menu **Extensões**, importe um arquivo VSIX que contribua com temas ou snippets, ou um pacote nativo .obscure-plugin. Escolha um tema e reabra o app para aplicá-lo. Use **Inserir snippet** para colocar o texto no arquivo atual. Campos dinâmicos e tabstops do VS Code não são expandidos. **Exportar extensão** gera um pacote só dos dados reconhecidos; não copia o VSIX original.

A importação lê apenas dados do pacote. Não executa código do VSIX e não suporta plugins do Codex, servidor de linguagem, depurador, terminal, Marketplace nem a API de extensões do VS Code. Se um VSIX contiver código junto com um tema, somente os dados do tema/snippets serão importados.

## Organização do fonte

- **app/**: interface do editor e estilos do workbench, acesso a arquivos, sintaxe, explorador, temas e extensões em módulos separados.
- **tests/**: testes automatizados de arquivos, busca, explorador e plugins.
- **tools/**: empacotamento opcional para Windows.
- **code-oss/**: arquivos originais da paleta Dark+ e respectiva licença MIT. Fonte oficial: https://github.com/microsoft/vscode/tree/0ca9a840038e2bf4805f87f38b7dcf47fe2f4147/extensions/theme-defaults
- **dist/**: build local, quando gerada. Não é necessária para editar o fonte.

## Desenvolver e empacotar

No PowerShell, dentro da pasta do projeto:

    $env:PYTHONPATH = "app"
    python -B -m unittest discover -s tests
    powershell -NoProfile -File .\tools\build-windows.ps1

O empacotador instala o PyInstaller somente em um ambiente isolado **.build-venv/** para gerar o executável. Não é necessário para rodar pelo atalho Python. Não inclui Rattle, Electron ou indexadores em segundo plano. A comparação de velocidade e memória com VS Code/Sublime depende de medir no mesmo PC, com os mesmos arquivos.
