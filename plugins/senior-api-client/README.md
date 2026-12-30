# 📡 Senior X API Client

O **Senior X API Client** é um cliente HTTP offline-first especializado nos fluxos reais de integração e suporte do ecossistema **Senior** — **Senior X Platform (Bridge)** e **JobConvo API v2** — com autenticação Bearer em memória, leitura de contratos **OpenAPI/Swagger** (`.json`/`.yaml`), validação pré-envio e diagnóstico inteligente de erros **`genericError`**.

> **Requisito mínimo:** Toolbox **`v1.39.0`** ou superior.

---

## 🚀 Como Abrir o Plugin

1. Abra o **Toolbox** (`Ctrl + Space`).
2. Instale pelo **Marketplace de Plugins** (caso ainda não esteja instalado).
3. Digite `senior-api-client` e pressione `Enter`.

---

## 📖 Principais Funcionalidades

### 1. Construtor de Requisições & Presets de Ambiente
- **Senior X Bridge:** monta automaticamente `https://{host}/t/{tenant}/bridge/1.0/rest/{domain}/{service}/{kind}/{primitive}` (`kind`: `queries` | `actions` | `entities`).
- **JobConvo API v2:** base `https://app.jobconvo.com/pt-br/api/v2/` com atalho para importar o Swagger público (`https://app.jobconvo.com/pt-br/api/v2/public/swagger/`).
- **URL livre:** permite testar qualquer endpoint `http://` ou `https://`.
- Métodos `GET`, `POST`, `PUT`, `PATCH` e `DELETE`, Query Params, Headers e Body JSON com **CodeMirror 6 offline** (Dracula / claro / escuro).

### 2. Autenticação Integrada (Bearer Token em Memória)
- Modal **Autenticar** para obter `access_token`, `refresh_token` e `expires_in` via:
  - `POST https://{host}/t/{tenant}/bridge/1.0/rest/platform/authentication/actions/login` (Bridge); ou
  - `POST https://api.senior.com.br/platform/authentication/login` (opcional).
- Contador regressivo de expiração em tempo real, injeção automática de `Authorization: Bearer <token>`, **Renovar sessão** (`refresh_token`), **Token manual**, **API Key (`X-API-Key` ou header customizado)**, **JobConvo** (`Basic Auth`), **Login POST JobConvo** (extrai `token`, `access_token` ou `access`) e **Sair / Limpar token**.
- Modo **`Direto (api.senior.com.br)`** selecionado por padrão no **Login Senior X** (campos `Host` e `Tenant` exibidos apenas no modo `Bridge`).
- Abertura do modal **Autenticar** já na aba coerente com o **Preset** ativo (`Senior X Bridge` → `Login Senior X`; `JobConvo API v2` → `JobConvo`; `URL livre` → mantém última aba ou `Bearer / API Key`).
- Dica visual automática dos esquemas de autenticação (`securitySchemes` / `securityDefinitions`) quando presentes no contrato OpenAPI/Swagger importado.
- **Zero persistência de segredos:** senhas, API keys, Basic Auth e tokens permanecem **exclusivamente em memória** e são descartados ao fechar a janela ou clicar em **Sair**.

### 3. Regras da API via OpenAPI / Swagger (Local ou URL)
- Importe contratos **`.json` ou `.yaml`** de **arquivo local** (inclusive APIs privadas/offline) ou **URL explícita** informada pelo usuário.
- Aba **Regras da API** exibindo **`Campo | Tipo | Obrigatório | Formato/Enum | Descrição`**.
- Aba **Endpoints** pesquisável com filtro por texto (`path`, resumo, tag) e por método HTTP (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`): clicar em um item preenche automaticamente **Método**, **URL completa** (substituindo `/t/senior.com.br/` ou `/t/{tenant}/` pelo `tenant` ativo e sincronizando os 6 campos do preset **Senior X Bridge** quando aplicável) e carrega suas **Regras da API**.
- Catálogo em cascata **Produto → Categoria → Endpoints** de `https://dev.senior.com.br/apis_privadas/` (acionado manualmente pelo botão **Carregar catálogo Senior**, com allowlist HTTPS estrita, bloqueio de redirecionamentos externos, cache em memória por 15 min e fallback para importação local `.json`/`.yaml`).
- Botão **Gerar payload exemplo** preenchendo o Editor CodeMirror 6 com a estrutura esperada.

### 4. Validação Pré-Envio & Diagnóstico de Erros
- **Pré-envio:** valida o JSON local contra o schema OpenAPI carregado antes de enviar.
- **Pós-erro (`400`/`422`):** interpreta **`genericError` da Senior X** (`message`, `reason`, `errorCode`, `fieldErrors[]`, `dependency`), além de **DRF/JobConvo**, **RFC 7807** e **FastAPI**.
- Cruza os erros com o contrato exibindo **`Campo | Problema | Tipo esperado | Recebido`** com botão **Inserir campos faltantes no JSON**.

### 5. Resposta, Favoritos, Histórico & Integração
- Exibe status HTTP, tempo (`ms`), tamanho, headers e body formatado (CodeMirror 6 read-only).
- Botão **Abrir no Stract JSON** (quando o plugin `stract-json` estiver instalado), **Copiar resposta**, **Salvar `.json`** (diálogo nativo) e **Cancelar** requisição em andamento.
- **Layout & Produtividade:** tema claro/escuro (`data-theme`), sidebar recolhível com busca em **Favoritos** e **Histórico**, modais M3 (criar/editar favorito e confirmação para limpar histórico), splitter arrastável, toggle Lado a lado/Empilhado e barra de status com **Zoom `− | 100% | +`** + **`Ctrl + Scroll`** (`60%–200%`).
- **Atalhos:** `Ctrl + Enter` (enviar), `Ctrl + S` (salvar favorito), `Ctrl + Shift + F` (buscar endpoints), `Esc` (fechar modais).
- **Favoritos, Histórico, Ambientes e Preferências de UI** persistidos exclusivamente no **SQLite Central do Toolbox (`toolbox.db`, Abordagem B)**, com botão **Limpar histórico**.
- **Ambientes & Variáveis (`{{host}}`, `{{tenant}}`, `{{base_url}}`):** interpolação automática no envio com trava anti-segredo bloqueando chaves sensíveis (`password`, `token`, `secret`, `api_key`, etc.) em disco.
- **Pastas & Coleções:** favoritos agrupados por pasta com **Exportar/Importar JSON sanitizado** (`<= 10 MB`).
- **Auto-refresh em `401` (opcional):** checkbox no modal **Autenticar** (desativado por padrão; executa renovação e **no máximo 1 retry**).
- **Extração de variáveis da resposta:** percorre caminhos JSON (ex.: `data.items[0].employeeId`, sem `eval`) para copiar ou salvar como variável de sessão em memória (descartada ao fechar).
- **Múltiplas Abas, Path Params, cURL & Timeout:** barra de abas exclusivamente em memória (nova/duplicar/alternar/fechar, compartilhando a sessão de autenticação), detecção automática de `{param}` na URL (com URL-encoding no envio sem sobrescrever o template), **Importar cURL** via `shlex.split` seguro (sem executar shell), **Copiar cURL** sanitizado por padrão (`[REDACTED]`) e seletor de timeout (`10s`, `30s`, `60s`, `120s`).

---

## 🛡️ Segurança, Privacidade & LGPD

- **Zero telemetria, analytics ou crash reporting.**
- Requisições HTTPS partem **somente** para os endpoints acionados manualmente pelo usuário.
- Payloads/respostas de APIs podem conter dados pessoais (colaboradores, candidatos, clientes): todo armazenamento é **100% local**, com botão explícito **Limpar histórico**.
- Headers sensíveis (`Authorization`, `Cookie`, `Set-Cookie`, `X-Api-Key`, `Proxy-Authorization`) e campos secretos de body (`password`, `senha`, `access_token`, `refresh_token`, `client_secret`, `token`, `secret`) são **sanitizados automaticamente** antes de gravar no histórico ou em logs.
- Logs técnicos diários (`senior-api-client-DD-MM-YYYY.log`) seguem **retenção automática de 7 dias**.
- Renderização segura de respostas, erros e descrições OpenAPI via `textContent` e CodeMirror 6 (sem `innerHTML` bruto).

---

## ⚠️ Limitações

- Apenas **URLs `http://` e `https://`** são permitidas; respostas e contratos têm limite de **10 MB** e timeout configurável (padrão `30s`).
- O parser YAML interno cobre subconjuntos comuns de OpenAPI/Swagger sem exigir dependências extras; contratos YAML altamente complexos podem usar `PyYAML` (se instalado) ou formato `.json`.
- Tokens não são persistidos entre reinicializações (por decisão de segurança).
