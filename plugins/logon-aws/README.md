# ☁️ Logon AWS & Port Forwarding (SSM)

O **Logon AWS & Port Forwarding** simplifica a autenticação corporativa via **AWS IAM Identity Center (SSO)**, o gerenciamento de túneis seguros via **AWS Systems Manager (SSM)** e a geração de **credenciais temporárias IAM para PostgreSQL/RDS** (DBeaver).

> **Requisito mínimo (modo plugin):** Toolbox **`v1.35.00`** ou superior.

---

## 📦 Formas de Instalação

### Opção 1 — Instalador Windows Standalone (`.exe`)
Ideal para quem deseja utilizar o **Logon AWS** diretamente no Windows sem instalar Python nem o aplicativo Toolbox:

1. Baixe o instalador `LogonAWS-Setup-X.Y.Z.exe` na [página de Releases do `toolbox-plugins`](https://github.com/rodrigolessadev/toolbox-plugins/releases).
2. Execute o instalador normalmente (instalação por usuário em `%LOCALAPPDATA%\LogonAWS`, **sem exigir privilégios de Administrador**).
3. Abra pelo Menu Iniciar (**Logon AWS & Port Forwarding**).
4. **Atualização automática integrada:** quando uma nova versão é publicada no Marketplace, o aplicativo notifica no topo da janela e atualiza silenciosamente mantendo seus perfis e hosts RDS.

### Opção 2 — Plugin Integrado via Toolbox Marketplace (`.zip`)
Para quem já utiliza o launcher **Toolbox**:

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (ou importe o `.zip` da release) e abra digitando `logon-aws` + `Enter`.
3. As atualizações passam a ser gerenciadas diretamente pelo Marketplace do Toolbox.

> **Dados compartilhados:** tanto a versão standalone quanto o plugin integrado utilizam o mesmo banco SQLite Central do Toolbox (`%APPDATA%\com.toolbox.desktop\toolbox.db`), preservando perfis, apelidos e hosts RDS entre ambos.

---

## ⚙️ Pré-requisitos no Sistema

O aplicativo verifica os utilitários externos automaticamente ao abrir e exibe um banner orientativo caso algum esteja ausente no `PATH`:

- **AWS CLI v2** (`aws`) configurado com seus perfis SSO em `~/.aws/config`
- **AWS Session Manager Plugin** (`session-manager-plugin`)

---

## 📖 Principais Funcionalidades

### 1. Logon AWS SSO Persistente & Túnel SSM One-Click
- Valida a sessão ativa via AWS STS (`aws sts get-caller-identity --output json`) antes de abrir o navegador.
- Caso expirada, aciona o fluxo `aws sso login` no navegador padrão e inicia o túnel SSM (`AWS-StartPortForwardingSessionToRemoteHost` / EC2 `SSH Tunneling Instance`) em uma única ação.
- Persiste **Porta Local**, **Região AWS** e último profile de forma global no SQLite Central, mantendo o túnel ativo ao consultar credenciais de múltiplos bancos.

### 2. Credenciais Temporárias IAM RDS (Multi-Perfil + DBeaver)
- Descobre automaticamente os profiles configurados em `~/.aws/config` (ignorando seções auxiliares `[sso-session ...]`) e exibe blocos individuais por banco.
- Permite configurar **Apelido amigável**, **Host RDS** e **Porta RDS** com **auto-save** imediato, além de destacar visualmente o **nome curto do host**.
- Gera `UserId` via STS (`AROA...:usuario`) e token IAM RDS válido por **15 minutos** (`aws rds generate-db-auth-token`) em memória, sem gravar o token em disco nem exibi-lo nos logs, com cópia em 1 clique e contador regressivo independente por profile.

### 3. Ícone Dinâmico & Encerramento Limpo de Processos
- O ícone na barra de tarefas no Windows reflete o estado real do túnel SSM (**conectado** / **desconectado**).
- Ao fechar a janela ou clicar em **Desconectar**, toda a árvore de processos `aws.exe` e `session-manager-plugin.exe` é encerrada com segurança, liberando a porta local imediatamente.

---

## ⚠️ Limitações

- O instalador standalone (`.exe`) e o ícone dinâmico na barra de tarefas são exclusivos para **Windows**.
- O uso depende de acesso de rede corporativa aos endpoints da AWS (STS, SSO e SSM) e de perfis previamente configurados em `~/.aws/config`.
