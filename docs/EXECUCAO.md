# Executar, compilar e depurar

Salve o arquivo e use a barra de ações no topo do editor. Nela ficam os controles de execução, Salvar, Hex, Novo arquivo e os comandos de layout e grupos. Em um arquivo de código com suporte à execução, o **▶** inicia o arquivo ativo. Em um `.vcxproj`, `.sln` ou `.slnx`, o **▶ Iniciar sem depurar** [abre o aplicativo C++ já compilado](#executar-um-projeto-c) sem compilar novamente. O **martelo** só compila. A seta **Opções de execução** abre as outras ações.

- **Executar** inicia o arquivo ou projeto. Pode compilar primeiro, por exemplo num projeto Rust com Cargo.
- **Compilar** gera a saída sem iniciar o programa.
- **Compilar em Release** usa o perfil Release do projeto ou ativa otimizações para um arquivo avulso. A saída é local: não envia nada ao GitHub, não publica pacotes e não cria um instalador.
- **Depurar** inicia o depurador compatível. Em **Python**, use o prompt `(Pdb)` no **Terminal**: `n` avança uma linha, `s` entra numa chamada, `c` continua e `q` sai. Em **JavaScript**, use o painel **Debug**, que controla o inspetor local do Node.js. Uma compilação com símbolos de depuração não equivale a iniciar um depurador.

O Obscure pede confirmação antes de iniciar a ação. Use o botão em código e projetos que você confia: uma compilação pode executar etapas definidas pelo projeto.

## Compatibilidade

| Arquivo ativo | Ações | Requisito |
| --- | --- | --- |
| Python (`.py`) | Executar, Depurar | Python local; o depurador `pdb` vem com ele. |
| JavaScript (`.js`, `.mjs`, `.cjs`) | Executar, Depurar | Node.js local. |
| Lua (`.lua`) | Executar | Interpretador Lua local. |
| PowerShell, CMD (`.ps1`, `.cmd`, `.bat`) | Executar | Ferramenta do Windows disponível; a política local continua valendo. |
| Java (`.java`) | Executar, Compilar | JDK 11 ou mais recente. O botão trabalha com o arquivo selecionado; não executa tarefas de Maven ou Gradle. |
| Rust (`.rs`) | Executar, Compilar, Compilar em Release | Cargo de uma toolchain instalada para projetos com `Cargo.toml`, ou `rustc` para um arquivo avulso. O Cargo roda sem baixar dependências. |
| C# (`.cs`) | Executar, Compilar, Compilar em Release | SDK .NET, não apenas o runtime, e um `.csproj` correspondente na pasta aberta. Restaure as dependências antes. Para executar, o projeto precisa gerar um aplicativo. |
| Código e cabeçalhos C/C++ (como `.cpp` e `.hpp`) | Edição com realce, sem iniciar ou compilar o arquivo avulso pelo botão. | Para ações de projeto do Visual Studio, abra o `.vcxproj` correspondente. |
| MSBuild (`.sln`, `.slnx`, `.csproj`, `.fsproj`, `.vbproj`, `.vcxproj`) | Compilar, Compilar em Release. Projetos C++ de aplicativo e soluções com um aplicativo compatível têm [Iniciar sem depurar](#executar-um-projeto-c). | Visual Studio ou Build Tools com os componentes do projeto. O SDK .NET pode servir para projetos e soluções gerenciados compatíveis. O suporte a `.slnx` depende da versão do MSBuild. |

O ZIP portátil não inclui compiladores, SDKs nem interpretadores externos. O Obscure procura instalações locais compatíveis, não instala ferramentas nem restaura dependências automaticamente. Se a ferramenta não for encontrada, passe o mouse sobre a ação indisponível para ver o motivo. Comandos manuais do Terminal continuam disponíveis para configurações não detectadas pelo botão. Abrir um arquivo não o executa.

## Abrir um EXE existente

1. Se você quiser abrir um executável específico, em vez de executar o projeto, abra a seta **Opções de execução** e escolha **Escolher e executar .exe…**. Essa opção também fica no menu de contexto do `.vcxproj`, `.sln` ou `.slnx` no Explorador.
2. Selecione o `.exe` local que você quer abrir. Se o executável já estiver aberto no editor ou listado no Explorador, use **Executar este .exe** para evitar o seletor.
3. Confira o caminho na confirmação do Windows. Execute apenas programas de origem confiável. Abrir o arquivo para inspecionar seus bytes não o executa.

O atalho **não compila, não salva o projeto e não liga um depurador**. Não precisa de MSBuild para abrir o executável. O Obscure não procura nem lembra o último executável: abre só o arquivo escolhido. O programa roda na pasta do próprio `.exe`, portanto suas dependências e arquivos de jogo ainda precisam estar no lugar esperado.

A sessão fica no **Terminal**. Uma janela gráfica pode abrir sem imprimir texto. **Encerrar sessão** para o programa e os subprocessos que o Obscure iniciou e controla, não outras instâncias. **Remover sessão encerrada** tira a sessão da lista sem apagar o `.exe`.

## Executar um projeto C++

1. Abra o workspace e salve o **`.vcxproj`**, **`.sln`** ou **`.slnx`**.
2. Clique em **▶ Iniciar sem depurar**. O Obscure identifica o aplicativo C++ elegível da solução. Se houver mais de um candidato e não houver uma escolha válida salva no Obscure nem uma indicação de projeto inicial na solução, escolha o **Projeto de inicialização**. O Obscure não lê preferências pessoais do Visual Studio para fazer essa escolha. Use os seletores **Configuração** e **Plataforma** na barra para escolher um par declarado pela solução ou pelo projeto, como `Debug | x64`. **Ctrl+F5** também inicia o projeto ativo sem depurar.
3. Confirme o projeto e a configuração na caixa de confirmação. Para mudar a escolha, use **Opções de execução → Escolher projeto de inicialização…**.

**Iniciar sem depurar nunca compila.** O MSBuild só consulta a configuração para identificar o executável do aplicativo. O Obscure abre o arquivo já compilado para aquela configuração e plataforma, dentro do workspace, sem pedir que você procure o `.exe`. Se ele não existir, nada é iniciado. Compile explicitamente antes de tentar de novo. Salvar alterações no código não muda o executável: para rodar o código novo, compile a mesma configuração antes de executar.

**Debug é a configuração de compilação**, não o depurador: o aplicativo abre sem depurador em Debug ou Release. Para gerar arquivos sem iniciar o aplicativo, selecione **Debug** ou **Release**, a plataforma e use **Compilar**; a compilação usa esse par. Com a solução ativa, **Ctrl+Shift+B** chama **Compilar solução**; com um `.vcxproj` ativo, compila o projeto. Se o atalho já tiver sido atribuído a outro comando, use o martelo ou a paleta de comandos. No `.vcxproj` compatível, **Compilar e executar** é uma ação separada que solicita a compilação antes de abrir. O fluxo de projeto requer MSBuild do Visual Studio ou Build Tools com os componentes C++ necessários. O Obscure não instala componentes nem restaura dependências. Se uma solução não puder ser reconhecida, abra o `.vcxproj` do aplicativo diretamente.

O Terminal mostra a saída de cada ação, o início do aplicativo e o código de encerramento. O programa abre com a pasta do executável como diretório de trabalho e pode não imprimir texto se tiver janela própria. **Encerrar sessão** para a compilação ou o aplicativo e os subprocessos controlados por aquela sessão. **Remover sessão encerrada** tira o item da lista sem apagar os artefatos.

## Sessões e resultados

Ao usar o Play num arquivo de código, a saída aparece no **Terminal** integrado, junto com as outras sessões, sem uma aba de saída separada. Se o Terminal já estiver aberto, o Obscure usa esse mesmo lugar. Quando o Terminal inferior não estiver visível, o Play pode mostrar o próprio **Terminal** como uma aba do editor. O programa continua rodando quando você volta ao código. Use o quadrado vermelho **Parar execução**, na mesma barra do Play, para encerrar só o programa iniciado. **Encerrar sessão**, dentro do painel, atua apenas na sessão que você selecionou. Depois que a sessão terminar e a saída for coletada, **Remover sessão encerrada** fecha a sessão sem apagar arquivos ou resultados. Para o inspetor de JavaScript, use os controles do painel **Debug**.

### Terminal interativo

Abra **Terminal → Nova sessão** para escolher um perfil como CMD ou PowerShell. Quando a sessão estiver em modo interativo, clique no próprio terminal para digitar. Use as setas para editar a linha e recuperar comandos conforme o shell, **Ctrl+C** para interromper um comando e **Ctrl+Shift+C / Ctrl+Shift+V** para copiar a seleção e colar texto. Colagens com várias linhas são bloqueadas para não disparar comandos sem querer. A sessão continua no mesmo diretório quando você troca de aba ou esconde o painel. Se o Windows não oferecer o modo interativo para o perfil, o campo de comando por linha continua disponível.

As sessões que o Obscure abre para **Executar**, **Compilar** e rodar **Tarefas** mostram logs, não prompts de shell. Cada tipo reutiliza sua aba quando a execução anterior termina, sem fechar sessões manuais nem misturar o log do último build com o programa em execução. Você pode criar sessões manuais adicionais pelo botão **+**.

Cargo, .NET e MSBuild usam a pasta de saída configurada pelo projeto, como `target` ou `bin`. Um novo build do projeto pode atualizar artefatos nessas pastas. O Obscure não procura executáveis por nome nem pela data da última build.

Para compilação avulsa de Rust e Java, a saída bem-sucedida fica em uma pasta nova em `%LOCALAPPDATA%\ObscureProject\Builds`. Procure **Resultado da compilação** no Terminal para ver o caminho. Rust gera um executável; Java gera classes, não um JAR. O programa temporário de **Executar** não é um artefato de build para distribuição.

O log do Terminal continua sendo a referência para toda a saída da ferramenta. **Problemas** lista erros e avisos reconhecidos; quando um deles identifica uma linha no arquivo de origem aberto, selecione-o para ir até essa linha. Outras mensagens ficam no log ou aparecem sem navegação. A ausência de itens em Problemas não significa que a compilação passou: confira a saída e o código de encerramento da sessão.
