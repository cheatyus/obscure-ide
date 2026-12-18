# Histórico Git

O repositório recebeu uma reconstrução dos snapshots de fonte arquivados: **v0.1.0** a **v0.5.5**, na branch `import/release-history`. A branch `release/0.5.6` parte desse histórico e contém o código da 0.5.6. As tags identificam snapshots e não alegam recriar os commits ou as datas originais. Não há um arquivo histórico identificado como versão 1.0.

A importação não contém arquivos pessoais, preferências, o executável, o bundle Vite gerado ou wheels de dependências. A licença existente do repositório e os avisos de terceiros foram preservados. Para empacotar o checkout atual, use `.\tools\build-windows.ps1 -BuildFrontend` conforme o README. Nas tags WebView mais antigas o script ainda espera um wheel separado do proxy_tools; é possível consultar as instruções atuais de build como referência.


## Versões novas

Cada mudança entra num commit de escopo pequeno na branch de preparação. Depois de validar o executável, a versão estável avança a `main` preservando os commits. A tag aponta para o commit validado, e o ZIP portátil é anexado a **Releases**, fora do histórico Git. As tags e branches antigas ficam disponíveis para consulta; não é necessário reescrevê-las.
