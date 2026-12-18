# Terminal e interface na 0.5.4

- **+** abre o perfil padrão; **seta de perfis** escolhe outro, abre nova janela, divide o terminal ou define o padrão. JavaScript Debug usa a sessão Node local.
- O menu **Ações do terminal** tem busca na saída, limpar, histórico anterior/próximo, comandos recentes, novo terminal em pasta recente, execução de arquivo ativo e execução de uma linha selecionada. Um comando recente é carregado para revisão antes de ser enviado.
- Clique direito no seletor de sessão para renomear, mudar cor/ícone, ajustar a divisão ou encerrar. O painel pode ser restaurado, maximizado ou ocultado. Mover para uma aba do editor não reinicia a sessão.
- Executar arquivo/tarefa é uma ação explícita com confirmação. As tarefas são scripts npm declarados na pasta escolhida; abrir o workspace não executa nada. A execução de arquivos PowerShell respeita a Execution Policy do Windows.
- As cores do tema são aplicadas também ao Localizar, controles, saída do terminal e à tela inicial. A árvore entra mais compacta; Configurações e controles inferiores têm alvos de clique maiores.

## Limites desta versão

- Abrir **nova janela de terminal** cria uma nova sessão; não transfere a sessão em execução. O movimento preservado vale entre painel e área do editor na mesma janela.
- Histórico anterior/próximo recupera a entrada da sessão; não depende de integração com o prompt do shell. A entrada selecionada aceita uma linha por vez.
- O app não inicia o ditado ou ativa o microfone. O usuário pode usar o ditado nativo do Windows no campo de entrada, se já estiver habilitado.
- Não há encaminhamento de portas, execução automática de tarefas, depurador genérico ou suporte de emulação completa para todos os programas de terminal.
