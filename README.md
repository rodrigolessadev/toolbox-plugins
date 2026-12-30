# 🔌 Toolbox Plugins

Repositório oficial de plugins para o [Toolbox](https://github.com/rodrigolessadev/toolbox).

## 📦 Catálogo Oficial de Plugins

A documentação completa de uso de cada plugin é mantida exclusivamente em `plugins/<id>/README.md` (fonte única de verdade, espelhada automaticamente no site via `plugin-docs-sync`).

| Plugin | ID | Ícone Lucide | Descrição |
| :--- | :--- | :--- | :--- |
| **[Converter Data](plugins/converter-data/README.md)** | `converter-data` | `calendar-sync` | Conversor bidirecional de datas, serial Excel, Epoch Unix e ISO 8601 |
| **[Logon AWS & Port Forwarding](plugins/logon-aws/README.md)** | `logon-aws` | `cloud-cog` | Logon AWS SSO no navegador padrão, túneis SSM e credenciais IAM RDS |
| **[Stract JSON](plugins/stract-json/README.md)** | `stract-json` | `scan-search` | Editor e visualizador de JSON & Logs Kibana com preview somente leitura |
| **[Visualizador de Markdown](plugins/markdown-viewer/README.md)** | `markdown-viewer` | `file-text` | Visualizador e editor de Markdown (GFM) com abas, Hot Exit e preview somente leitura |
| **[Visualizador de Documentos](plugins/office-viewer/README.md)** | `office-viewer` | `file-spreadsheet` | Visualizador offline e somente leitura para CSV, XLS, XLSX, DOCX e DOC |
| **[Tarefas](plugins/tarefas/README.md)** | `tarefas` | `check-square` | Gerenciador de tarefas com chat ágil, abas dinâmicas, Markdown e anexos |
| **[Credenciais Temporárias](plugins/temp-secret/README.md)** | `temp-secret` | `shield-check` | Credenciais temporárias criptografadas (AES-256-GCM + DPAPI) em pastas de evidências |
| **[Quick Chat](plugins/quick-chat/README.md)** | `quick-chat` | `message-square-code` | Chat de comandos rápidos extensível (datas, CPF e texto) |
| **[Senior X API Client](plugins/senior-api-client/README.md)** | `senior-api-client` | `send` | Cliente de APIs para Senior X Bridge e JobConvo API v2 com login Bearer em memória, OpenAPI e diagnóstico de erros |

---

## 🛒 Instalando via Marketplace

Abra o Toolbox, clique em 🛒 **Marketplace** e instale qualquer plugin com um clique.

## 🗂️ Catálogo

O arquivo `catalog.json` é a fonte de verdade do Marketplace, lido diretamente pelo Toolbox via:

```text
https://raw.githubusercontent.com/rodrigolessadev/toolbox-plugins/main/catalog.json
```

## 📁 Estrutura de Arquitetura `pywebview`

```text
toolbox-plugins/
├── catalog.json            # Catálogo oficial de todos os plugins
├── plugins/
│   ├── <plugin_id>/
│   │   ├── plugin.json     # Manifesto com metadados e ícone Lucide
│   │   ├── domain.py       # Regras de negócio puras em Python
│   │   ├── main.py         # Entry point pywebview e classe Api bridge
│   │   └── ui/             # Frontend autossuficiente (HTML/CSS/JS)
├── tests/                  # Suíte de testes unitários e de integração
├── pytest.ini              # Configuração global de marcadores e filtros
└── .github/
```

---

## 🧪 Execução de Testes & Convenções

A suíte de testes utiliza [`pytest.ini`](pytest.ini) e [`tests/conftest.py`](tests/conftest.py) com marcadores formais para isolamento e auto-skip de plataforma:

- **`windows_only`**: Testes que exigem Windows nativo, DPAPI (`crypt32.dll`), Windows Hello ou named pipes (pulados automaticamente com `SKIPPED` em ambientes Linux/macOS).
- **`optional_deps`**: Testes que dependem de bibliotecas opcionais (`pynacl`, `pykeepass`, `cryptography>=42.0.0`).
- **`plugin(name)`**: Marcador semântico associando cada arquivo ao respectivo plugin.

### Comandos de Validação Rápida:

```bash
# 1. Validação focada no plugin em modificação + integridade global (< 1s):
pytest tests/test_plugin_<id>.py tests/test_all_plugins_integrity.py -v

# 2. Execução filtrada por marcador de plugin:
pytest -m tarefas -v
pytest -m stract_json -v
pytest -m logon_aws -v

# 3. Execução agnóstica a plataforma (recomendada para Linux/CI):
pytest -m "not windows_only" -v

# 4. Execução global completa (com auto-skip limpo de testes de plataforma):
pytest -v
```

### Auditoria de Conformidade

A auditoria oficial de conformidade dos plugins é mantida exclusivamente no repositório `toolbox-automation` (fonte canônica única):

```bash
python toolbox-automation/scripts/tb_auto.py audit-plugins
```
