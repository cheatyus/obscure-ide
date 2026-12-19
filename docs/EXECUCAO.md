# Executar, compilar e depurar

Salve o arquivo e procure o **▶** à direita do caminho, acima do código. Ele executa o arquivo que está aberto naquele grupo. Em um arquivo de projeto ou solução do Visual Studio, o **martelo** é a ação principal e só compila. A seta ao lado, **Opções de execução**, abre os outros modos disponíveis para o arquivo.

- **Executar** inicia o arquivo ou projeto. Pode compilar primeiro, por exemplo com Cargo ou C++.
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
| C++ (`.cpp`, `.cc`, `.cxx`, `.c++`, `.cp`) | Executar, Compilar, Compilar em Release | MSVC, Clang ou GCC compatível. Para projetos do Visual Studio, abra o `.vcxproj` e use MSBuild. |
| MSBuild (`.sln`, `.slnx`, `.csproj`, `.fsproj`, `.vbproj`, `.vcxproj`) | Compilar, Compilar em Release | Visual Studio ou Build Tools com os componentes do projeto. O SDK .NET pode servir para projetos e soluções gerenciados compatíveis. O suporte a `.slnx` depende da versão do MSBuild. |

O ZIP portátil não inclui compiladores, SDKs nem interpretadores externos. O Obscure procura instalações locais compatíveis, não instala ferramentas nem restaura dependências automaticamente. Se a ferramenta não for encontrada, passe o mouse sobre a ação indisponível para ver o motivo. Comandos manuais do Terminal continuam disponíveis para configurações não detectadas pelo botão. Abrir um arquivo não o executa.

## Sessões e resultados

A saída da execução ou compilação aparece no **Terminal** integrado. Use o botão quadrado **Encerrar sessão** para pedir a parada. Depois que a sessão terminar e a saída for coletada, **Remover sessão encerrada** fecha a sessão sem apagar arquivos ou resultados. Para o inspetor de JavaScript, use os controles do painel **Debug**.

Cargo, .NET e MSBuild usam a pasta de saída configurada pelo projeto, como `target` ou `bin`. Um novo build do projeto pode atualizar artefatos nessas pastas. O Obscure não escolhe um executável de solução para iniciar por conta própria.

Para compilação avulsa de C++, Rust e Java, a saída bem-sucedida fica em uma pasta nova em `%LOCALAPPDATA%\ObscureProject\Builds`. Procure **Resultado da compilação** no Terminal para ver o caminho. C++ e Rust geram um executável; Java gera classes, não um JAR. O programa temporário de **Executar** não é um artefato de build para distribuição.

O log do Terminal continua sendo a referência para toda a saída da ferramenta. Use **Problemas** para diagnósticos que o editor consegue identificar; a ausência de um aviso nessa lista não significa que a compilação passou. Confira a saída da sessão e seu código de encerramento.
