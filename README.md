# Obscure Project

Protótipo de editor de código em Python com Tk, sem Electron. A interface e o editor são uma implementação nova, não um fork completo do VS Code. O primeiro componente que vem do **Code - OSS** é o tema Dark+, incluído com sua licença original.

## Rodar no Windows

1. Extraia a pasta `Obscure Project` na Área de Trabalho.
2. Use uma instalação do Python 3 que inclua Tcl/Tk. Para checar: `py -3 -m tkinter` deve abrir uma janela de teste.
3. Abra `Abrir Obscure.cmd` ou execute `py -3 app\editor.py` na pasta do projeto.

## Fonte original

O tema vem da extensão `extensions/theme-defaults` do [Code - OSS](https://github.com/microsoft/vscode), commit `0ca9a840038e2bf4805f87f38b7dcf47fe2f4147`. Este pacote inclui somente os arquivos upstream necessários para o tema. A licença MIT da Microsoft acompanha esses arquivos em `code-oss/LICENSE.txt`.

O checkout inteiro da fonte não é necessário para rodar. Quem quiser consultar o repositório completo pode clonar em outra pasta, por exemplo:

```powershell
git clone https://github.com/microsoft/vscode.git code-oss-upstream
git -C code-oss-upstream checkout 0ca9a840038e2bf4805f87f38b7dcf47fe2f4147
```

## O que ainda não é

Não inclui o runtime de extensões, o Marketplace, o terminal integrado nem o depurador do VS Code. A meta é abrir rápido e consumir menos memória, mas ainda não há medições comparativas no Windows. Para medir, use o mesmo projeto em ambos os editores, desative extensões no VS Code e compare a mediana de cinco inicializações e o uso de memória em repouso.

## Rattle (experimental)

O [Rattle](https://github.com/anthropics/rattle) é uma linguagem parecida com Rust e voltada à verificação formal. Não é dependência deste editor. Arquivos `.rt` podem ser abertos e editados com realce básico de sintaxe, mas o pacote não inclui compilação, verificação nem execução. As [instruções oficiais](https://github.com/anthropics/rattle/blob/main/rattle/README.md) descrevem apenas Linux x86-64 e informam que compilar a ferramenta do zero requer 32 GiB de RAM.
