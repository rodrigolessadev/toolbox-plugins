# 🧩 Stract JSON — Editor & Visualizador de JSON e Logs Kibana

O **Stract JSON** é um **Editor e Visualizador completo de JSON & Logs Kibana** 100% offline, mantendo compatibilidade total com extração rápida de campos, temas compartilhados, Sumário (Outline) navegável e **pré-visualização somente leitura de imagens, PDF e documentos Office**.

> **Requisito mínimo:** Toolbox **`v1.37.0`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `stract-json` e pressione `Enter`.

---

## 📖 Principais Funcionalidades

### 1. Editor CodeMirror 6 Offline & Tema Dracula
- **Realce de sintaxe JSON** com `@codemirror/lang-json`, numeração de linhas, *code folding*, cores diferenciadas para chaves/colchetes (`{}` / `[]`) e busca `Ctrl + F` traduzida para **pt-BR**.
- **Tema padrão `Dracula`**, alinhado ao Visualizador de Markdown, com suporte a `Padrão M3`, `Customizado` e temas compartilhados em `editor_themes/`.
- **Validação em tempo real:** banner de erro destacando linha, coluna e trecho com marcador `^` — clique no banner para pular direto ao erro.
- **Formatação e utilidades:** botões **Formatar 2**, **4 esp.**, **Minificar** e **Extrair → Nova Aba**.
- **Regra estrita de edição:** arquivos salvos no disco que **não** sejam `.json` (assim como mídias e documentos Office) são abertos em modo **somente leitura** via compartimento nativo do CodeMirror 6, preservando a integridade do arquivo original.

### 2. Leitor Inteligente para Logs Kibana
- **Badges de metadados automáticos** (`level`, `tenant`, `contextId`, `requestId`, `pod`, `@timestamp`) com cópia em 1 clique.
- **Árvore JSON interativa e colapsável** (`Expandir` / `Recolher`), sincronizada com as cores `--cm-*` do tema ativo.
- **Cópia limpa no Leitor:** botão **Copiar Formatado** e suporte nativo a `Ctrl + A` / `Ctrl + C` sem incluir marcadores visuais (`▾` / `▸`).
- **Parser single-pass de escapes:** expande `\r\n`, `\n`, `\r`, `\t`, `\"`, `\\`, `\/`, `\b`, `\f`, `\uXXXX` e duplos escapes (`\\n`, `\\\\`), além de strings multilinhas já decodificadas pelo `JSON.parse()`, mantendo o valor original em **Copiar Bruto**.
- **JSON stringificado aninhado:** detecta e renderiza automaticamente payloads JSON dentro de strings.
- **Logs mistos & filtro por campo:** extrai múltiplos blocos JSON automaticamente e filtra qualquer campo em tempo real (inclusive dentro de JSONs aninhados).

### 3. Pré-visualização Somente Leitura (Imagens, PDF e Office)
- Visualize anexos e arquivos do diretório diretamente pelo Explorador, sem sair da janela:
  - **Imagens:** `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`, `.ico`, `.svg` (via `data:` URI segura).
  - **PDF:** `.pdf` (somente leitura).
  - **Office:** `.csv`, `.xls`, `.xlsx`, `.docx`, `.doc` — reutilizando em runtime os motores offline do plugin `office-viewer` (quando instalado), sem duplicar bibliotecas no pacote.

### 4. Múltiplas Abas, Hot Exit, Explorador & Sumário (Outline)
- **Múltiplas abas** com persistência automática (*Hot Exit*, sem armazenar binários no snapshot), confirmação de fechamento para abas sujas, *Drag & Drop* e menu de contexto.
- **Explorador lateral recolhível** com filtro, alternância `.json`/todos e CRUD completo (criar arquivos/pastas aninhados, renomear, mover e excluir).
- **Painel de Sumário (Outline)** navegável: lista chaves/subchaves de JSON válido, blocos de logs Kibana (com badges `ERROR`/`WARN`/`INFO` e indicador de JSON aninhado) e informações contextuais para arquivos de pré-visualização, com filtro rápido e navegação sincronizada para Editor e Leitor.

---

## ⌨️ Atalhos Úteis

- `Ctrl + T` / `Ctrl + N`: Nova Aba
- `Ctrl + O`: Abrir Arquivo Local
- `Ctrl + S` / `Ctrl + Shift + S`: Salvar / Salvar Como
- `Ctrl + W`: Fechar Aba Ativa
- `Ctrl + F`: Buscar / Substituir (pt-BR)
- `Ctrl + A` / `Ctrl + C` (no Leitor): Selecionar / Copiar conteúdo limpo
- `Ctrl + Tab` / `Ctrl + 1..9`: Navegar entre Abas

---

## ⚠️ Limitações

- Apenas arquivos novos (sem caminho) ou `.json` existentes permitem edição e salvamento; arquivos de outros formatos e mídias são exibidos em modo **somente leitura**.
- A pré-visualização de planilhas/documentos Office (`.xls`, `.xlsx`, `.docx`, `.doc`) reutiliza o plugin `office-viewer` em runtime; caso ele não esteja instalado, é exibido aviso orientando a instalação pelo Marketplace.
