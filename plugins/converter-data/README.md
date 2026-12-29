# 📅 Conversor de Data, Serial Excel, Epoch Unix e ISO 8601

O **Converter Data** realiza a conversão bidirecional entre datas/horas civis convencionais, **Número Serial do Excel/Lotus** (base `30/12/1899`), **Epoch Unix** (segundos/milissegundos) e **ISO 8601**, agilizando integrações de banco de dados, análise de logs e planilhas.

> **Requisito mínimo:** Toolbox **`v1.22.3`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `converter-data` e pressione `Enter`.

---

## 📖 Guia Passo a Passo

### 1. Converter Data e Hora → Serial Excel, Epoch Unix e ISO 8601
1. Informe **Data** (`AAAA-MM-DD`, ex.: `2026-08-26`) e **Hora** (`HH:MM`, ex.: `14:30`).
2. O plugin gera instantaneamente os valores equivalentes em **Serial Excel**, **Epoch Unix** e **ISO 8601**.
3. Clique no valor ou em **Copiar** para transferir para a área de transferência.

### 2. Converter Serial Excel, Epoch Unix ou ISO 8601 → Data e Hora
1. Cole o valor desejado no campo correspondente (ex.: serial `45500.5`, timestamp Unix ou string ISO `2026-08-26T14:30:00Z`).
2. Acione a conversão para obter a data e hora legíveis equivalentes.

---

## 💡 Dicas e Limitações

- **Data padrão:** ao abrir a janela, o plugin já vem pré-preenchido com a data e o horário atuais do computador.
- **Formato de data:** utilize sempre o ano com 4 dígitos (`AAAA-MM-DD`) para evitar interpretações ambíguas.
- **Execução offline:** todas as conversões ocorrem localmente em Python, sem chamadas de rede.
