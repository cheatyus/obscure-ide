# Chat do Obscure

Abra **Obscure Project > Abrir Obscure.cmd** e selecione **Chat**. O painel fica à direita, separado do Explorador. Use **Enviar** para enviar ao provedor selecionado, com os anexos visíveis naquele envio.


## Usar o plano ou usar uma API

| Provedor | Uso da assinatura em app externo | Nesta instalação |
| --- | --- | --- |
| **Antigravity** | O Google permite usar o runtime oficial, sem modificações, por ACP. A conta e o plano determinam o catálogo. O CLI pode carregar hooks e ferramentas do usuário; o Obscure não o inicia automaticamente. [FAQ](https://antigravity.google/docs/faq/#can-i-use-third-party-software-such-as-hermes-openclaw-opencode-or-claude-code-with-my-antigravity-account) · [ACP](https://antigravity.google/docs/ide/extensions/acp/) | Conector ACP não habilitado. Não acessa ou copia credenciais do Google. |
| **ChatGPT / Codex** | [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) permite que apps abertos/locais peçam autorização separada para usar a franquia de contas elegíveis. Isso não importa sessões, ferramentas ou todos os modelos do Codex. | A conexão é iniciada em **Configurações → Chat → Conexões → Entrar com ChatGPT**, no navegador. O provedor separado **OpenAI API** usa `OPENAI_API_KEY` do processo, com a cobrança da API. |
| **Claude Code** | A [assinatura comum não pode ser roteada por um app de terceiros](https://code.claude.com/docs/en/legal-and-compliance). O [Linked billing](https://platform.claude.com/docs/en/manage-claude/oauth-apps/linked-billing) exige uma organização com acesso e faturamento próprio de API. | O provedor separado **Claude API** usa `ANTHROPIC_API_KEY` do processo. Não importa a sessão do Claude Code. |

O painel não autentica a sua conta automaticamente nem faz fallback de um plano para uma API cobrada. A API opcional só recebe solicitações se você a escolher, selecionar o modelo e clicar em Enviar.

## API personalizada

1. Abra **Configurações → Chat → Conexões → API personalizada**.
2. Digite um nome, a URL base de uma API compatível com OpenAI e, se necessário, o identificador do modelo. Use o endereço informado pelo serviço, sem chave na URL. O Obscure usa as rotas `/models` e `/chat/completions`.
3. Se a chave for necessária, selecione a opção de chave e confirme. Digite-a na janela nativa do Windows, não no chat.
4. Consulte o catálogo pelo botão **Carregar modelos** ou digite o ID exato se o serviço não publicar um catálogo. Os modelos, a cota e o preço são os do serviço escolhido.

São aceitos endereços HTTPS e endereços HTTP locais de loopback. Não são aceitos redirecionamentos do servidor, URLs com credenciais nem comandos de instalação de ferramentas. Uma API local compatível pode ser usada sem comprar créditos de um provedor externo; isso depende do serviço que você já tem rodando.

## Skills, agentes, MCP e armazenamento

- **Catálogo local:** salve `SKILL.md` dentro de `%USERPROFILE%\.obscurecode\skills` e agentes Markdown dentro de `%USERPROFILE%\.obscurecode\agents`. Use **Atualizar catálogo local** para reler o diretório. Digite `/skill nome` para selecioná-la sem enviar a mensagem. São listados até 512 itens por tipo, incluindo arquivos em subpastas.
- **Agentes:** escolha um agente local no seletor. Ele é um conjunto de instruções de texto, sem execução de programas. O histórico enviado é separado por provedor e agente. O texto do agente e das skills selecionadas soma até 8 KiB por mensagem; o restante do catálogo não é enviado.
- **Acesso:** os modos a seguir só se aplicam à pasta aberta e explicitamente autorizada. Sem autorização, o chat não ganha ferramentas.
- **Anexos:** selecione arquivos de texto pelo botão **Anexar texto**. Os nomes aparecem no compositor antes do envio. A resposta derivada de anexos não entra no próximo histórico por padrão. Não há envio de imagem ou áudio nesta versão.

- **Skills:** importe manualmente um `SKILL.md` como texto. Marque apenas as que devem ser enviadas com a próxima mensagem. O Obscure não executa scripts, não lê arquivos incluídos e não importa a pasta de skills de outro programa.
- **MCP:** o painel oferece busca manual na documentação oficial da OpenAI, com confirmação da consulta. O resultado aparece como texto separado; não é injetado no chat. Servidores arbitrários, ferramentas MCP que alteram dados e MCPs de outros agentes não são executados.
- **Configuração:** provedores personalizados, modelos padrão, skills importadas e a preferência do MCP ficam em `%USERPROFILE%\.obscurecode\chat.json`. Esse é um arquivo separado das preferências gerais do editor.
- **Migração:** se o novo arquivo estiver ausente, são lidas as preferências legadas de `%USERPROFILE%\.config\obscure\chat.json`. A próxima gravação fica em `.obscurecode`; o arquivo anterior não é apagado.
- **Credenciais:** chaves de API personalizada ficam protegidas pelo Windows (DPAPI) para o usuário que as salvou. Não aparecem no navegador embutido ou no histórico. Por isso, copiar o arquivo de configuração para outro computador ou usuário não transfere suas chaves.
- **Histórico:** fica em memória, separado por provedor. O botão **Enviar** usa o modelo e provedor selecionados; não manda rascunhos, projetos ou mensagens de outro provedor automaticamente. **Parar** interrompe a solicitação atual, não desfaz o texto já enviado nem garante estorno de uso.

A prévia é validada com serviços simulados. Disponibilidade, modelos e cobrança de contas reais dependem do provedor; o Obscure não afirma que uma assinatura foi conectada sem autenticação e um teste real autorizado.

## Seletores e largura do chat

- Troque ou configure o provedor em **Configurações → Chat → Conexões**. O menu do compositor lista apenas os modelos disponíveis daquele provedor.
- Abra o único seletor do modelo para ver o esforço e mudar o modelo no mesmo quadro. A barra só usa os níveis informados no catálogo da conta; Padrão não envia um nível explícito.
- **Fast (1,5×)** só aparece quando o catálogo da conexão ChatGPT anuncia o modo naquele modelo. Fica desligado por padrão, pode consumir mais franquia e não garante um ganho fixo de velocidade.
- Arraste a borda esquerda do chat para mudar a largura. Com a divisória em foco, as setas esquerda e direita também a ajustam.

## Modos de acesso ao workspace

Abra uma pasta de projeto e selecione um modelo ChatGPT que suporte as ferramentas desta integração. No seletor de acesso, autorize a pasta. O conteúdo dos arquivos lidos pode fazer parte das solicitações enviadas ao ChatGPT. Fechar o workspace ou trocar de conta invalida o acesso.

- **Request View:** solicita aprovação para cada ação.
- **Automático:** lista e lê arquivos elegíveis sem pedir aprovação a cada consulta; criação e edição exigem revisão.
- **Turbo:** lista, lê e cria novos arquivos elegíveis sem aprovações intermediárias. Sobrescrever um arquivo existente ainda exige revisão.

O painel mostra as mudanças confirmadas e pode abrir os arquivos na aba de edição. Não há shell livre, execução arbitrária de código, acesso fora da pasta ou ferramentas web para o agente. Arquivos sensíveis, links e gravações binárias são bloqueados. Alguns modelos e contas não oferecem ferramentas ou modo rápido; o Obscure não apresenta esses recursos como disponíveis quando faltam as capacidades.
