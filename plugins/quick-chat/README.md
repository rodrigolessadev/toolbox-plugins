# 💬 Quick Chat

O **Quick Chat** centraliza pequenos utilitários do dia a dia em uma interface de comandos rápidos em formato de conversa — ideal para cálculos instantâneos, geração de dados de teste e transformações rápidas de texto.

> **Requisito mínimo:** Toolbox **`v1.22.3`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `quick-chat` e pressione `Enter`.

---

## 📖 Principais Funcionalidades

- **Intervalo entre datas:** calcule rapidamente diferença em dias e períodos úteis ou corridos.
- **Gerador de CPF para testes:** produza CPFs sintéticos válidos para ambientes de QA e desenvolvimento.
- **Transformações de texto:** converta maiúsculas/minúsculas, remova espaços extras e aplique formatações úteis em segundos.
- **Formatação de listas (`AS >` e `AD >`):** cole múltiplos itens (um por linha, com `Shift + Enter` no composer multilinha) para gerar listas com **aspas simples (SQL, `AS >`)** ou **aspas duplas (JSON, `AD >`)**, com escape seguro e botão secundário para copiar no formato oposto.
- **Arquitetura extensível:** novos comandos rápidos podem ser adicionados sem poluir o launcher principal.

---

## ⚠️ Limitações e Notas

- Os CPFs gerados são exclusivamente **sintéticos e válidos apenas em algoritmo de dígito verificador**, destinados a testes em ambientes não produtivos.
- Execução 100% local e offline.
