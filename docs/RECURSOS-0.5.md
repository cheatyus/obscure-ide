# Obscure 0.5.0: o que faz e o que ainda não faz

## Arquivos e navegação

- Menus de Arquivo e de contexto separados. Ações exibem os atalhos efetivos, quando existem. F2 é renomear; Delete usa recuperação com confirmação; Ctrl+X/C/V agem na árvore quando ela tem foco.
- Abrir ao lado, abrir com outro aplicativo pelo seletor do Windows, revelar no Explorer, selecionar para comparar, copiar caminho absoluto/relativo, recortar, copiar, colar e renomear.
- Criar arquivo/pasta, listar imagens PNG do diretório e abrir a prévia. PNG e Hex continuam somente leitura.
- Múltiplas raízes, abrir/salvar/duplicar .obscure-workspace, recentes locais, configuração por workspace e pasta. Criação e renomeação não sobrescrevem um destino existente.
- Linha do tempo das operações do Obscure, não do Git. Compartilhar e anexar ao chat são fluxos locais: não há serviço externo conectado nem envio automático.
- Abrir arquivos ou workspaces não executa código. Configurações de terminal e depuração são locais e só iniciam quando o usuário manda.

## Interface

- Explorer com atalhos, dicas, atualização, recolher pastas e seções para editores, pastas, símbolos, histórico e scripts NPM.
- Menus compactos, destaque cobrindo aba e X, cantos discretamente arredondados.
- Mostrar ou ocultar barra primária, painel e barra secundária. Preferências, perfis locais, temas, fonte/tamanho, densidade, atalhos e salvamento automático opt-in.
- A lista de tarefas mostra scripts NPM e permite copiar o comando; não é um motor geral de tasks.json.
- Extensões continuam limitadas a temas e snippets declarativos.

## Painel inferior

- Terminal: sessões CMD, PowerShell, Python e Node, se disponíveis. Entrada por linha e saída local; não emula perfeitamente programas interativos de tela cheia.
- Problemas: erros de sintaxe nas linguagens suportadas e alguns avisos locais. Não substitui um servidor de linguagem e não realiza análise semântica de todos os arquivos.
- Output: eventos locais e saída capturada das sessões.
- Debug: Node Inspector próprio em loopback com pausa, retomada e passos. Não é um debugger geral compatível com DAP, VS Code, breakpoints no editor ou todas as linguagens.
- Portas: mostra portas informadas por sessões próprias, não faz varredura, encaminhamento de portas nem exposição automática.

Esta lista descreve a versão de teste, não paridade total com o VS Code.
