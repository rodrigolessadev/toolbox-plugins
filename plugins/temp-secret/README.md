# 🔐 Credenciais Temporárias

O **Credenciais Temporárias** armazena logins, tokens e senhas de uso efêmero diretamente junto às pastas de evidências, utilizando criptografia autenticada **AES-256-GCM** protegida por **Windows DPAPI**.

> **Requisito mínimo:** Toolbox **`v1.22.3`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `temp-secret` e pressione `Enter`.

---

## 📖 Principais Funcionalidades

- **Criptografia autenticada (AES-256-GCM):** os segredos nunca são salvos em texto claro no disco.
- **Proteção vinculada ao usuário (Windows DPAPI):** a chave de proteção é derivada e protegida pelo perfil nativo do Windows.
- **Armazenamento contextual:** mantenha as credenciais associadas à pasta de evidências do atendimento ou projeto, facilitando descarte ao final da demanda.
- **Cópia rápida e segura:** visualize ou copie credenciais com 1 clique mantendo o fluxo de trabalho ágil.

---

## ⚠️ Requisitos e Limitações

- A proteção via **Windows DPAPI** (`crypt32.dll`) exige ambiente **Windows nativo**; os segredos ficam vinculados à conta de usuário do Windows que os criou e não podem ser descriptografados em outro perfil ou máquina.
- Destinado a credenciais **temporárias** de apoio operacional — não substitui um cofre corporativo de senhas.
