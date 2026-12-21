# Obscure IDE 0.6.9

## Chat e execução

- Modos **Build** e **Plan**, com leitura separada da proposta em Markdown e **Aprovar e executar** em um clique com o modo já selecionado.
- Histórico preservado ao alternar o agente no mesmo chat e compactação do contexto sem apagar o histórico salvo.
- Leitura paginada de arquivos grandes, registro do que realmente mudou e retomada manual de implementações interrompidas.
- Visão separada por subagente, com tarefa, andamento e resposta; **Advisor** com seleção de modelos em conectores compatíveis e confirmação antes do envio.

## Interface e estabilidade

- O checklist mostra apenas as etapas que o modelo realmente enviou; comandos ficam no histórico de execução, não na lista de arquivos alterados.
- **Worked** e **Arquivos alterados** ficam disponíveis, recolhidos após a execução. A resposta completa entra em Markdown quando termina.
- Correção para consultas concorrentes ao catálogo durante a abertura do chat, preservando o modo de acesso configurado.

A compatibilidade depende do provedor e do modelo. A pesquisa profunda requer busca nativa. O comando **/goal** guarda a missão e o progresso; não promete execução autônoma até o fim em todos os conectores.

## Windows x64

Baixe e extraia o ZIP portátil inteiro, depois abra **Abrir Obscure.cmd**. Requer o **Microsoft Edge WebView2 Runtime**. O ZIP não contém perfis, históricos de conversa, credenciais ou arquivos particulares do projeto.
