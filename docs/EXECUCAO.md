# Executar, compilar e depurar

Salve o arquivo e procure os controles à direita do caminho, acima do código. Em um arquivo de código executável, o **▶** inicia o arquivo ativo. Em um `.vcxproj`, `.sln` ou `.slnx`, o **▶** permite [escolher um executável existente](#abrir-um-exe-existente), enquanto o **martelo** só compila. A seta **Opções de execução** abre os outros modos disponíveis para o arquivo.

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
| MSBuild (`.sln`, `.slnx`, `.csproj`, `.fsproj`, `.vbproj`, `.vcxproj`) | Compilar, Compilar em Release. Projetos de aplicativo `.vcxproj` também têm [Compilar e executar](#compilar-e-abrir-um-jogo-c-com-msbuild). | Visual Studio ou Build Tools com os componentes do projeto. O SDK .NET pode servir para projetos e soluções gerenciados compatíveis. O suporte a `.slnx` depende da versão do MSBuild. |

O ZIP portátil não inclui compiladores, SDKs nem interpretadores externos. O Obscure procura instalações locais compatíveis, não instala ferramentas nem restaura dependências automaticamente. Se a ferramenta não for encontrada, passe o mouse sobre a ação indisponível para ver o motivo. Comandos manuais do Terminal continuam disponíveis para configurações não detectadas pelo botão. Abrir um arquivo não o executa.

## Abrir um EXE existente

1. Abra o `.vcxproj`, `.sln` ou `.slnx` e clique no **▶ Escolher e executar .exe…**. Você também encontra essa opção no menu de contexto do arquivo no Explorador.
2. Selecione o `.exe` local que você quer abrir. Se o executável já estiver aberto no editor ou listado no Explorador, use **Executar este .exe** para evitar o seletor.
3. Confira o caminho na confirmação do Windows. Execute apenas programas de origem confiável. Abrir o arquivo para inspecionar seus bytes não o executa.

O atalho **não compila, não salva o projeto e não liga um depurador**. Não precisa de MSBuild para abrir o executável. O Obscure não procura nem lembra o último executável: abre só o arquivo escolhido. O programa roda na pasta do próprio `.exe`, portanto suas dependências e arquivos de jogo ainda precisam estar no lugar esperado.

A sessão fica no **Terminal**. Uma janela gráfica pode abrir sem imprimir texto. **Encerrar sessão** para o programa e os subprocessos que o Obscure iniciou e controla, não outras instâncias. **Remover sessão encerrada** tira a sessão da lista sem apagar o `.exe`.

## Compilar e abrir um jogo C++ com MSBuild

1. Abra a pasta do workspace que contém o projeto e abra o arquivo **`.vcxproj`** do jogo. Salve as alterações.
2. Na seta **Opções de execução**, acima do código, escolha **Compilar e executar**.
3. Escolha **Configuração** e **Plataforma**, por exemplo `Debug | x64` ou `Release | x64`. A lista mostra os pares aplicáveis declarados no projeto. Clique em **Compilar e executar** e confirme o projeto e o par na caixa de confirmação do Windows.

**Debug aqui é a configuração de compilação:** o jogo abre sem depurador, tanto em Debug quanto em Release. Para somente gerar os arquivos, use **Compilar** ou **Compilar em Release**. Uma solução `.sln` ou `.slnx` não escolhe automaticamente qual aplicativo iniciar: abra o `.vcxproj` correspondente para compilar e abrir, ou use o **▶** da solução para escolher um `.exe` já compilado.

A compilação usa a pasta do `.vcxproj` como diretório de trabalho. O jogo roda na pasta do executável gerado; se ele lê arquivos por caminhos relativos, eles precisam estar acessíveis a partir dali. É necessário o MSBuild do Visual Studio ou Build Tools com os componentes C++ do projeto e suporte à verificação do executável gerado. O Obscure não instala componentes nem restaura dependências.

O jogo só abre se a compilação terminar com sucesso e o Obscure confirmar o executável de aplicativo, correspondente à configuração e à plataforma, dentro do workspace. Ele não procura um `.exe` antigo pelo nome. Se o primeiro build reaproveitar um executável já existente sem produzir uma saída nova ou alterada, nada abre. Um build incremental posterior pode reaproveitar a mesma imagem que o Obscure já verificou e iniciou nesta janela, para aquele mesmo projeto e par.

O **Terminal** reúne a compilação, a confirmação de que o jogo iniciou e o código de encerramento. Um jogo com interface gráfica pode abrir numa janela própria sem imprimir texto durante a execução. **Encerrar sessão** para a compilação ou o jogo e os subprocessos que a sessão controla, sem encerrar outra instância do jogo. Depois de coletar a saída, **Remover sessão encerrada** tira o item da lista sem apagar os artefatos.

## Sessões e resultados

A saída da execução ou compilação aparece no **Terminal** integrado. Use o botão quadrado **Encerrar sessão** para pedir a parada. Depois que a sessão terminar e a saída for coletada, **Remover sessão encerrada** fecha a sessão sem apagar arquivos ou resultados. Para o inspetor de JavaScript, use os controles do painel **Debug**.

Cargo, .NET e MSBuild usam a pasta de saída configurada pelo projeto, como `target` ou `bin`. Um novo build do projeto pode atualizar artefatos nessas pastas. O Obscure não escolhe um executável de solução para iniciar por conta própria.

Para compilação avulsa de Rust e Java, a saída bem-sucedida fica em uma pasta nova em `%LOCALAPPDATA%\ObscureProject\Builds`. Procure **Resultado da compilação** no Terminal para ver o caminho. Rust gera um executável; Java gera classes, não um JAR. O programa temporário de **Executar** não é um artefato de build para distribuição.

O log do Terminal continua sendo a referência para toda a saída da ferramenta. **Problemas** lista erros e avisos reconhecidos; quando um deles identifica uma linha no arquivo de origem aberto, selecione-o para ir até essa linha. Outras mensagens ficam no log ou aparecem sem navegação. A ausência de itens em Problemas não significa que a compilação passou: confira a saída e o código de encerramento da sessão.
