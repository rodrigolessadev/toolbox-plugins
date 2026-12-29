# 📊 Visualizador de Documentos (Office Viewer)

O **Visualizador de Documentos** é um leitor leve, offline e **somente leitura** para inspecionar planilhas e documentos de escritório (`CSV`, `XLS`, `XLSX`, `DOCX` e `DOC`) sem precisar abrir suítes pesadas.

> **Requisito mínimo:** Toolbox **`v1.37.0`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `office-viewer` e pressione `Enter`.

---

## 📖 Principais Funcionalidades

- **Planilhas (`CSV`, `XLS`, `XLSX`):** leitura estruturada em abas e tabelas com carregamento offline via SheetJS CE empacotado localmente.
- **Documentos (`DOCX`, `DOC`):** visualização limpa e rápida de texto e formatação via Mammoth offline.
- **100% offline e somente leitura:** nenhum arquivo é enviado para a internet nem modificado acidentalmente no disco.
- **Visual unificado Material Design 3:** alternância fluida entre tema claro e escuro.
- **Motor compartilhado em runtime:** serve como base offline para a pré-visualização de documentos Office nos plugins **Visualizador de Markdown** e **Stract JSON**.

---

## ⚠️ Limitações

- O plugin é estritamente **somente leitura**: não edita, não cria e não salva planilhas ou documentos.
- Macros, gráficos complexos e recursos avançados de layout do Microsoft Office podem não ser renderizados integralmente.
