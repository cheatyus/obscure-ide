# Obscure Project 0.4 — WebView2

A interface desktop é feita com React, TypeScript e Tailwind, compilada pelo Vite. No Windows, o pywebview abre a interface local no WebView2. O app final não roda Node/Vite em segundo plano, não baixa scripts de CDN e não leva Electron. O WebView2 Runtime é um requisito do Windows.

## Abrir no Windows

Se o pacote compilado estiver presente, abra **Abrir Obscure.cmd**. A pasta **dist/Obscure/** deve ficar completa junto do EXE. Se estiver testando somente o fonte, gere o bundle em **ui/dist/** e instale as dependências Python no seu próprio ambiente virtual.

## Código e distribuição

- **ui/**: fonte da interface web e lockfile de dependências.
- **app/**: janela nativa, API de arquivos, importação/exportação de extensões e testes automatizados. O host não expõe uma função para executar código do computador.
- **code-oss/**: paleta Dark+ original e licença MIT da Microsoft, do [Code - OSS](https://github.com/microsoft/vscode/tree/0ca9a840038e2bf4805f87f38b7dcf47fe2f4147/extensions/theme-defaults).
- **tools/**: script de build para Windows e instruções.
- **dist/**: binário, runtime Python empacotado e recursos. Os arquivos de desenvolvimento não dependem dessa pasta.

Na raiz, em PowerShell, rode **tools/build-windows.ps1**. Use **-BuildFrontend** para recompilar a interface com Node e npm. Sem esse sinalizador, o script reutiliza uma build web pronta em **ui/dist**. A dependência de empacotamento fica em **.build-venv**, isolada das instalações globais.

## Escopo

O Obscure é um editor próprio. A aparência usa convenções de editores de código; a versão mantém o leitor de temas/snippets declarativos, e não executa extensões do VS Code ou do Codex nem scripts abertos no editor. A interface WebView2 melhora a flexibilidade visual, não garante por si só menor uso de RAM. A comparação requer medir a mesma tarefa contra a versão anterior.

### Atalhos e limites

Use Ctrl+Shift+O para abrir uma pasta, Ctrl+O para arquivos, Ctrl+N para rascunho, Ctrl+S para salvar, Ctrl+W para fechar a aba, Ctrl+F para buscar e Ctrl+Shift+M para prévia Markdown. O app abre um arquivo por clique no explorador e não abre uma aba vazia ao iniciar. Rascunhos alterados pedem confirmação ao fechar. O limite por arquivo é de 16 MiB.

O conteúdo do editor não vira HTML ativo. Comandos PowerShell/CMD são editados como texto, e o host acessa somente arquivos escolhidos pelo seletor nativo ou arquivos de uma pasta que você abriu. O pacote não depende de conexão com internet para abrir a interface. Para rodar os testes do host, use PYTHONPATH=app e python -m unittest discover -s app/tests.
