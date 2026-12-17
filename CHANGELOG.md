# Changelog

Todas as mudanças relevantes no ecossistema de plugins do Toolbox serão registradas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/),
e este projeto adere ao [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não publicado]

### ✨ Feature / 📦 Packaging & Release
- **Instalador Windows Standalone (Nível 1), Auto-Updater e Release Simultâneo (`plugins/logon-aws`):**
  - Adicionada compatibilidade para execução empacotada via PyInstaller (`--onedir`, `sys.frozen` / `sys._MEIPASS`) compartilhando o mesmo SQLite Central (`toolbox.db`, Abordagem B) com o plugin integrado ao Toolbox.
  - Implementada verificação amigável e não-bloqueante de pré-requisitos externos (`AWS CLI v2` e `AWS Session Manager Plugin`) com banner informativo na interface.
  - Adicionado módulo `updater.py` exclusivo para o modo standalone consultando `catalog.json` raw no GitHub, exibindo notificação de atualização na UI e executando upgrade silencioso via Inno Setup (`PrivilegesRequired=lowest`, `/SILENT /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS`).
  - Adicionados scripts de empacotamento (`plugins/logon-aws/packaging/`) e job condicional `build-standalone-windows` em `.github/workflows/release.yml` para gerar e anexar `LogonAWS-Setup-X.Y.Z.exe` na mesma release de `logon-aws.zip` (#288).

### ✨ Feature / 🎨 UI/UX
- **Apelido Amigável por Profile e Resumo Visual do Host RDS (`plugins/logon-aws`):**
  - Adicionado campo opcional **Apelido** (`display_name`) em cada bloco de profile RDS com auto-save e migração idempotente `ALTER TABLE` na tabela `plugin_logon_aws_profiles` do SQLite Central (`toolbox.db`), exibindo o apelido como título principal do bloco e nos feedbacks de cópia/geração.
  - Adicionado chip visual no cabeçalho de cada bloco destacando automaticamente o nome curto do banco extraído do endpoint RDS (prefixo antes do primeiro `.`), atualizado em tempo real durante a edição (#286).

### ✨ Feature / 🐛 Bug Fix / 🎨 UI/UX
- **Blocos Individuais de Credenciais RDS por Profile e Correção de Clipboard (`plugins/logon-aws`):**
  - Substituído o formulário único de RDS por blocos individuais para cada profile AWS encontrado em `~/.aws/config` (e extras salvos), exibindo `Host RDS`, `Porta RDS`, botão `🔑 Gerar`, `Usuário`, `Senha Temporária` e timer regressivo de 15 minutos independentes por banco.
  - Adicionado auto-save imediato com debounce + `change`/`blur` vinculado diretamente ao profile de cada bloco sem sobrescrever o `last_profile` do túnel SSM, evitando race conditions e impedindo mistura de host e profile de bancos diferentes.
  - Incluídos `profile` e `UserId` no log sanitizado de geração de credenciais RDS (mantendo o sigilo absoluto do token).
  - Corrigido o encoding UTF-8 ao copiar logs e credenciais no Windows fazendo `window.pywebview.api.copy_text` atuar apenas como fallback quando `navigator.clipboard.writeText` não estiver disponível ou falhar (#284).

### ✨ Feature / ♻️ Refactor / 🎨 UI/UX
- **Fluxo Simplificado com Auto-Save por Profile AWS e Porta/Região Globais (`plugins/logon-aws`):**
  - Carregamento automático dos profiles de `~/.aws/config` diretamente no seletor **Profile AWS** em *Parâmetros de Conexão* ao abrir o plugin (com opção de entrada manual para profiles avulsos e botão de recarregar).
  - Persistência global de **Porta Local**, **Região AWS** e **último profile selecionado** na tabela `plugin_logon_aws_settings` do SQLite Central (`shared.db_utils.get_central_db_path()`, Abordagem B), preservando porta, região e túnel SSM ativo ao alternar entre profiles.
  - Auto-carregamento e auto-save transparente de `Host RDS` e `Porta RDS` vinculados a cada profile na tabela `plugin_logon_aws_profiles`, eliminando a barra manual de presets e exibindo micro-feedback discreto (`✓ Salvo`) (#282).
  - Migração automática e idempotente de registros pré-existentes de `plugin_logon_aws_connections` (#280) e `config.json` legado.

### ✨ Feature / 🔐 Segurança / 🎨 UI/UX
- **Autenticação IAM no RDS e Múltiplos Perfis no Plugin Logon AWS (`plugins/logon-aws`):**
  - Implementada geração de credenciais temporárias IAM RDS (`UserId` via STS + `aws rds generate-db-auth-token` com validade de 15 minutos), cópia em 1 clique, alternância de visibilidade do token e contador regressivo de expiração na UI, garantindo que o token nunca seja persistido em disco nem registrado nos logs.
  - Adicionada autodescoberta de profiles AWS a partir de `~/.aws/config` (ignorando seções `[sso-session ...]`) com exibição da `sso_role_name` associada.
  - Implementada persistência de múltiplos presets de conexão RDS na tabela `plugin_logon_aws_connections` no SQLite Central do Toolbox (`shared.db_utils.get_central_db_path()`, Abordagem B) com migração automática única de `config.json` legado.
  - Atualizados rótulos/placeholders (`esocial-db`, `56789`), adicionada dica de configuração de Tunnel SSH para DBeaver, `--output json` explícito em `check_sts_session` e preservação de porta vazia em `save_preferences` (#280).

### 🐛 Bug Fix / 🎨 UI/UX
- **Correção de Carregamento de Markdown e Edição de Descrição no Plugin Tarefas (`plugins/tarefas`):**
  - Eliminado bloqueio de CORS em arquivos locais `file://` ao migrar o carregamento de `markdown-field.js` para script clássico em `plugins/tarefas/ui/index.html`.
  - Empacotado `plugins/shared/ui/markdown/markdown-field.js` como bundle autossuficiente compatível com scripts clássicos, eliminando declarações soltas de `export` que causavam `SyntaxError` no navegador.
  - Adicionado botão explícito de ação `Editar Descrição` / `Visualizar` no cabeçalho da seção de detalhes da tarefa em `plugins/tarefas/ui/app.js` e `style.css`.
  - Implementado fallback nativo resiliente com `<textarea>`, preview e persistência de dados caso scripts externos não estejam disponíveis.
  - Expandidos testes automatizados em `tests/test_plugin_tarefas.py` e `tests/test_shared_markdown.py` (#240).

### ♻️ Refactor / 🎨 UI/UX
- **Fonte Única da Verdade para Estilos M3 e Ícones Comuns (`shared/ui`):**
  - Expandido o catálogo oficial de ícones SVG Lucide em `plugins/shared/ui/icons.js` com novos ícones padronizados: alternância de tema (`sun`, `moon`), edição (`edit`, `pencil`), exclusão (`trash`, `trash-2`), configurações (`settings`), ajuda (`info`, `help-circle`), fechamento (`x`, `close`), ações gerais (`plus`, `filter`, `download`, `upload`, `eye`, `eye-off`).
  - Adicionadas classes utilitárias de ícones (`.icon-sm` com 16px, `.icon-md` com 20px, `.icon-lg` com 24px, `.btn-with-icon`, `.btn-icon`) e suporte completo a tema claro/escuro M3 no `plugins/shared/ui/toolbox-theme.css`.
  - Propagada a sincronização atômica dos arquivos mestre de UI para todos os 15 plugins do catálogo via hash SHA-256.
  - Implementado o teste automatizado `test_all_plugins_shared_ui_sync` em `tests/test_all_plugins_integrity.py` para prevenir qualquer divergência de estilo ou ícones contra a fonte mestre compartilhada (#237).

## [1.2.0] - 2026-09-17


### ♻️ Refactor / Arquitetura
- **Centralização de Versão e Ícone na Barra de Tarefas (`shared/web_utils.py`):**
  - Padronizada a barra de títulos de todos os 15 plugins abertos via `create_plugin_window()` para o formato oficial: `"{Nome} v{X.Y.Z} — Toolbox"`, extraindo a versão automaticamente do `plugin.json` ou de `version`/`plugin_dir`.
  - Centralizada a rotina Win32 (`WM_SETICON`, `LoadImageW`, `EnumWindows`, `AppUserModelID`) no módulo `shared/web_utils.py`, vinculada automaticamente ao evento `shown` da janela.
  - Eliminadas mais de 900 linhas de código Win32 duplicado em 13 arquivos `domain.py` e em `safe/main.py`, substituindo por delegações concisas.
  - Adicionado asset oficial `.ico` para o plugin `tarefas` (`ui/assets/check-square.ico`) e alias `cloud-cog.ico` para `logon-aws` (#236).

## [1.1.1] - 2026-09-16

### ♻️ Refactor / Testing
- **Segmentação de Testes no Pytest:** Implementado arquivo central `pytest.ini` e `tests/conftest.py` com suporte aos marcadores `windows_only`, `optional_deps` e marcadores semânticos por plugin (`plugin("<id>")`).
- **Auto-skip de Plataforma:** Testes dependentes de APIs exclusivas do Windows (DPAPI, Windows Hello, Win32 Session Lock e Clipboard) agora são automaticamente pulados com status `SKIPPED` em ambientes Linux e macOS.
- **Resiliência para Dependências Opcionais:** Testes com dependência de `pynacl`, `pykeepass` e KDFs criptográficos específicos (`Argon2id`) agora executam importações defensivas via `pytest.importorskip`.
