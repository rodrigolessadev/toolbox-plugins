# 🔌 Toolbox Plugins

Repositório oficial de plugins para o [Toolbox](https://github.com/rodrigolessadev/toolbox).

## 📦 Catálogo Oficial de Plugins

| Plugin | ID | Ícone Lucide | Descrição |
| :--- | :--- | :--- | :--- |
| **Converter Data** | `converter-data` | `calendar-sync` | Conversor de data para serial Excel e formatos ISO |
| **Logon AWS & Port Forwarding** | `logon-aws` | `cloud-cog` | Logon AWS SSO no navegador padrão e túneis SSM |
| **Stract JSON** | `stract-json` | `scan-search` | Extrator e formatador de campos JSON |
| **Tarefas** | `tarefas` | `check-square` | Gerenciador de tarefas com Markdown e anexos |
| **Credenciais Temporárias** | `temp-secret` | `shield-check` | Credenciais temporárias criptografadas (AES-256-GCM + DPAPI) em pastas de evidências |
| **Quick Chat** | `quick-chat` | `message-square-code` | Chat de comandos rápidos extensível (datas, CPF e texto) |
| **Visualizador de Markdown** | `markdown-viewer` | `file-text` | Visualizador e editor de Markdown com abas e GFM |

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
pytest -m safe -v
pytest -m calc_jornadas -v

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
