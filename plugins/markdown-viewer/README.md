# 📝 Visualizador e Editor de Markdown (GFM)

O **Visualizador de Markdown** é um visualizador e editor completo com **CodeMirror 6**, renderização em tempo real de **GitHub Flavored Markdown (GFM)**, múltiplas abas, Explorador de arquivos, temas compartilhados, **pré-visualização somente leitura de imagens, PDF e documentos Office** e retenção automática de sessão (*Hot Exit*).

> **Requisito mínimo:** Toolbox **`v1.37.0`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `markdown-viewer` e pressione `Enter`.

---

## 📖 Principais Funcionalidades

### 1. Editor CodeMirror 6 & Suporte Avançado a GFM
- Realce de sintaxe para Markdown e blocos de código (`SQL`, `JSON`, `Python`, `JS/TS`, `HTML`, `XML`, `YAML`, `CSS`, `Shell`, `PowerShell`).
- *Code folding* (inclusive seções `[#####...`), fechamento e destaque de colchetes, multi-cursor (`Ctrl + D`), busca/substituição `Ctrl + F` em **pt-BR** e colagem inteligente preservando formatação.
- Renderização rica de tabelas, **checkboxes interativos**, callouts semânticos (`Erro`, `Atenção`, `Sucesso`) e diagramas Mermaid.

### 2. Pré-visualização Somente Leitura (Imagens, PDF e Office)
- Visualize diretamente pelo Explorador ou abertura de arquivo, sem sair da janela:
  - **Imagens:** `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`, `.ico`, `.svg` (via `data:` URI segura).
  - **PDF:** `.pdf` (em modo somente leitura).
  - **Office:** `.csv`, `.xls`, `.xlsx`, `.docx`, `.doc` — reutilizando em runtime os motores offline do plugin `office-viewer` (quando instalado), sem duplicar bibliotecas no pacote.
- Arquivos de mídia e documentos Office são sempre abertos em modo **somente leitura** (edição e salvamento bloqueados para evitar corrupção).

### 3. Temas Compartilhados (`editor_themes/`)
- Inicia por padrão com **Dracula**, com suporte a **Padrão M3**, **Customizado** e importação/exportação de temas **Toolbox** e **VS Code (JSONC)**.
- Temas salvos são persistidos no diretório central compartilhado `editor_themes/` — reutilizáveis também pelo **Stract JSON**.

### 4. Múltiplas Abas, Explorador & Hot Exit
- Abra múltiplos documentos com títulos dinâmicos, menu de contexto nas abas e indicador visual de alterações pendentes.
- Explorador lateral recolhível com filtro, rolagem vertical/horizontal e criação/renomeação/movimentação/exclusão de arquivos e pastas aninhadas.
- Retenção automática de sessão (*Hot Exit*) preservando abas abertas, conteúdo não salvo, tema e estado dos painéis — sem gravar conteúdo binário de imagens/PDF/Office no snapshot de sessão.

### 5. Modos de Visualização & Atalhos
- 👁️ **Visualização**, ✏️ **Editor** e 🌓 **Dividido (Split)** com sincronização de rolagem.
- `Ctrl + N` / `Ctrl + T`: Nova Aba
- `Ctrl + W`: Fechar Aba
- `Ctrl + O`: Abrir Arquivo
- `Ctrl + S`: Salvar
- `Ctrl + B` / `Ctrl + I`: Negrito / Itálico
- `Ctrl + K` (ou `Ctrl + Click` no botão **Inserir Link**): Abrir modal **Inserir Link**
- `Ctrl + Click` no botão **Inserir Imagem**: Selecionar imagem local (caminhos externos são copiados automaticamente para `./assets/`) e exibir imagens relativas no modo **Leitor / Split**
- `Ctrl + F`: Buscar / Substituir (pt-BR)
- `Ctrl + Shift + Z` / `Ctrl + Y`: Refazer (*redo*)
- `Alt + Arrastar`: Seleção em blocos (retangular/colunar) no CodeMirror 6
- `Ctrl + /` ou `F1`: Abrir lista completa de atalhos de teclado
- `F2`: Renomear arquivo ou pasta selecionado no Explorador (ou arquivo da aba ativa dentro da pasta aberta)
- **Arrastar e soltar no Explorador:** mova arquivos e pastas para outra pasta ou para a raiz diretamente na árvore lateral

---

## ⚠️ Limitações

- A pré-visualização de planilhas/documentos Office (`.xls`, `.xlsx`, `.docx`, `.doc`) reutiliza o plugin `office-viewer` em runtime; caso ele não esteja instalado, o plugin exibe aviso orientando a instalação pelo Marketplace.
- O snapshot de *Hot Exit* não armazena payloads binários de imagens, PDFs ou documentos Office (apenas o caminho de referência do arquivo).
