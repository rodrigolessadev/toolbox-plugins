"""Domínio declarativo e extensível do plugin quick-chat (Issue #302).

- Histórico do chat opera exclusivamente em memória no MVP (nenhum `.db` criado).
- Para adicionar um novo comando: implemente a função pura e adicione uma
  entrada `CommandSpec` em `COMMANDS`.
"""

from __future__ import annotations

import calendar
import json
import random
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Dict, List, Literal, Tuple

ActionType = Literal["instant", "prefill", "mask"]

PT_CONNECTORS = frozenset({
    "de", "da", "do", "das", "dos",
    "e", "em", "para", "por", "com",
    "a", "o", "as", "os",
})

_DATE_RANGE_RE = re.compile(
    r"^\s*(\d{2}/\d{2}/\d{4})\s*(?:-|at[eé])\s*(\d{2}/\d{2}/\d{4})\s*$",
    re.IGNORECASE,
)
_PREFIX_RE = re.compile(r"^\s*(MA|MI|PRI|AS|AD)\s*>\s*(.*)$", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class CommandSpec:
    id: str
    label: str
    category: str
    description: str
    action_type: ActionType
    template: str
    matcher: Callable[[str], bool]
    handler: Callable[[str], Dict[str, Any]]


# ---------------------------------------------------------------------------
# Datas (aritmética exata de calendário)
# ---------------------------------------------------------------------------

def _add_months(base: date, months: int) -> date:
    total = (base.month - 1) + months
    year = base.year + total // 12
    month = total % 12 + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(base.day, max_day))


def _parse_br_date(raw: str) -> date:
    parts = raw.strip().split("/")
    if len(parts) != 3:
        raise ValueError(f"Data inválida: '{raw}'. Use o formato DD/MM/AAAA.")
    day, month, year = (int(p) for p in parts)
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ValueError(f"Data inexistente: '{raw}'.") from exc


def calculate_date_diff(start: date, end: date) -> Tuple[int, int, int]:
    """Calcula a diferença exata em (anos, meses, dias) restantes entre duas datas."""
    if start > end:
        start, end = end, start
    total_months = (end.year - start.year) * 12 + (end.month - start.month)
    if _add_months(start, total_months) > end:
        total_months -= 1
    anchor = _add_months(start, total_months)
    days = (end - anchor).days
    years, months = divmod(total_months, 12)
    return years, months, days


def _plural(value: int, singular: str, plural: str) -> str:
    return f"{value} {singular if value == 1 else plural}"


def format_date_diff(raw_input: str) -> Dict[str, Any]:
    """Interpreta `DD/MM/AAAA - DD/MM/AAAA` (ou `até`) e retorna o intervalo formatado."""
    match = _DATE_RANGE_RE.match(raw_input or "")
    if not match:
        return {
            "success": False,
            "command_id": "date_diff",
            "title": "Intervalo de Datas",
            "error": "Formato inválido. Use: DD/MM/AAAA - DD/MM/AAAA (ou 'até').",
        }
    try:
        d1 = _parse_br_date(match.group(1))
        d2 = _parse_br_date(match.group(2))
    except ValueError as exc:
        return {
            "success": False,
            "command_id": "date_diff",
            "title": "Intervalo de Datas",
            "error": str(exc),
        }

    inverted = d1 > d2
    start, end = (d2, d1) if inverted else (d1, d2)
    years, months, days = calculate_date_diff(start, end)
    formatted = (
        f"{_plural(years, 'ano', 'anos')}, "
        f"{_plural(months, 'mês', 'meses')} e "
        f"{_plural(days, 'dia', 'dias')}"
    )
    note = (
        f"Datas invertidas automaticamente ({d1.strftime('%d/%m/%Y')} > {d2.strftime('%d/%m/%Y')})."
        if inverted
        else f"De {start.strftime('%d/%m/%Y')} até {end.strftime('%d/%m/%Y')}."
    )
    return {
        "success": True,
        "command_id": "date_diff",
        "title": "Intervalo de Datas",
        "result": formatted,
        "copy_value": formatted,
        "note": note,
        "years": years,
        "months": months,
        "days": days,
        "inverted": inverted,
    }


# ---------------------------------------------------------------------------
# Gerador e validador de CPF
# ---------------------------------------------------------------------------

def _calc_cpf_digit(digits: List[int]) -> int:
    weight_start = len(digits) + 1
    total = sum(d * (weight_start - idx) for idx, d in enumerate(digits))
    rem = (total * 10) % 11
    return 0 if rem == 10 else rem


def generate_valid_cpf(formatted: bool = True) -> str:
    """Gera um CPF válido aleatório (evita sequências repetidas como 111.111.111-11)."""
    while True:
        base = [random.randint(0, 9) for _ in range(9)]
        if len(set(base)) == 1:
            continue
        break
    d1 = _calc_cpf_digit(base)
    d2 = _calc_cpf_digit(base + [d1])
    all_digits = "".join(str(x) for x in base + [d1, d2])
    if formatted:
        return f"{all_digits[:3]}.{all_digits[3:6]}.{all_digits[6:9]}-{all_digits[9:]}"
    return all_digits


def is_valid_cpf(cpf: str) -> bool:
    """Valida CPF com ou sem pontuação."""
    digits_str = re.sub(r"\D", "", str(cpf or ""))
    if len(digits_str) != 11 or len(set(digits_str)) == 1:
        return False
    nums = [int(c) for c in digits_str]
    d1 = _calc_cpf_digit(nums[:9])
    d2 = _calc_cpf_digit(nums[:10])
    return nums[9] == d1 and nums[10] == d2


def _handle_cpf(_: str) -> Dict[str, Any]:
    formatted = generate_valid_cpf(formatted=True)
    digits = re.sub(r"\D", "", formatted)
    return {
        "success": True,
        "command_id": "cpf",
        "title": "CPF Gerado (para testes)",
        "result": formatted,
        "copy_value": formatted,
        "secondary_copy_label": "Copiar só números",
        "secondary_copy_value": digits,
        "note": f"Dígitos: {digits}",
    }


# ---------------------------------------------------------------------------
# Transformações de texto
# ---------------------------------------------------------------------------

def transform_upper(text: str) -> str:
    return str(text).upper()


def transform_lower(text: str) -> str:
    return str(text).lower()


def transform_title_pt(text: str) -> str:
    """Title Case em português: mantém a 1ª palavra capitalizada e ignora conectivos."""
    tokens = re.split(r"(\s+)", str(text))
    word_index = 0
    out: List[str] = []
    for token in tokens:
        if not token or token.isspace():
            out.append(token)
            continue
        lower = token.lower()
        if word_index > 0 and lower in PT_CONNECTORS:
            out.append(lower)
        else:
            out.append(lower[0].upper() + lower[1:])
        word_index += 1
    return "".join(out)


def _handle_prefix_command(
    raw_input: str,
    command_id: str,
    title: str,
    expected_prefix: str,
    transformer: Callable[[str], str],
) -> Dict[str, Any]:
    match = _PREFIX_RE.match(raw_input or "")
    content = match.group(2).strip() if match else ""
    if not content:
        return {
            "success": False,
            "command_id": command_id,
            "title": title,
            "error": f"Informe o texto após o prefixo. Ex.: {expected_prefix} seu texto aqui",
        }
    transformed = transformer(content)
    return {
        "success": True,
        "command_id": command_id,
        "title": title,
        "result": transformed,
        "copy_value": transformed,
    }


def format_quoted_list(raw_text: str, quote_style: Literal["single", "double"]) -> Tuple[str, int]:
    """Formata itens (um por linha) com aspas simples (SQL) ou duplas (JSON), separados por vírgula."""
    items = [line.strip() for line in re.split(r"\r\n|\r|\n", str(raw_text or "")) if line.strip()]
    if not items:
        return "", 0
    if quote_style == "single":
        quoted = [f"'{item.replace(chr(39), chr(39) * 2)}'" for item in items]
    else:
        quoted = [json.dumps(item, ensure_ascii=False) for item in items]
    return ",\n".join(quoted), len(items)


def _handle_quote_list(
    raw_input: str,
    command_id: str,
    title: str,
    expected_prefix: str,
    quote_style: Literal["single", "double"],
) -> Dict[str, Any]:
    match = _PREFIX_RE.match(raw_input or "")
    content = match.group(2) if match else ""
    formatted, count = format_quoted_list(content, quote_style)
    if count == 0:
        return {
            "success": False,
            "command_id": command_id,
            "title": title,
            "error": (
                f"Informe ao menos um item após o prefixo (um por linha). "
                f"Ex.:\n{expected_prefix}\nitem1\nitem2"
            ),
        }
    opposite_style: Literal["single", "double"] = "double" if quote_style == "single" else "single"
    opposite_label = "Copiar aspas duplas" if opposite_style == "double" else "Copiar aspas simples"
    opposite_value, _ = format_quoted_list(content, opposite_style)
    return {
        "success": True,
        "command_id": command_id,
        "title": title,
        "result": formatted,
        "copy_value": formatted,
        "secondary_copy_label": opposite_label,
        "secondary_copy_value": opposite_value,
        "note": f"{_plural(count, 'item formatado', 'itens formatados')}.",
    }


def _match_prefix(raw_input: str, prefix: str) -> bool:
    match = _PREFIX_RE.match(raw_input or "")
    return bool(match and match.group(1).upper() == prefix.upper())


# ---------------------------------------------------------------------------
# Registro declarativo de comandos (Command Registry)
# ---------------------------------------------------------------------------

COMMANDS: List[CommandSpec] = [
    CommandSpec(
        id="cpf",
        label="Gerar CPF",
        category="Geradores",
        description="Gera um CPF válido aleatório para testes.",
        action_type="instant",
        template="CPF",
        matcher=lambda s: s.strip().upper() == "CPF",
        handler=_handle_cpf,
    ),
    CommandSpec(
        id="date_diff",
        label="Intervalo de Datas",
        category="Datas",
        description="Diferença exata em anos, meses e dias restantes.",
        action_type="mask",
        template="DD/MM/AAAA - DD/MM/AAAA",
        matcher=lambda s: bool(_DATE_RANGE_RE.match(s)),
        handler=format_date_diff,
    ),
    CommandSpec(
        id="upper",
        label="Maiúsculo",
        category="Texto",
        description="Converte o texto para MAIÚSCULO.",
        action_type="prefill",
        template="MA > ",
        matcher=lambda s: _match_prefix(s, "MA"),
        handler=lambda s: _handle_prefix_command(s, "upper", "Texto em Maiúsculo", "MA >", transform_upper),
    ),
    CommandSpec(
        id="lower",
        label="Minúsculo",
        category="Texto",
        description="Converte o texto para minúsculo.",
        action_type="prefill",
        template="MI > ",
        matcher=lambda s: _match_prefix(s, "MI"),
        handler=lambda s: _handle_prefix_command(s, "lower", "Texto em Minúsculo", "MI >", transform_lower),
    ),
    CommandSpec(
        id="title_pt",
        label="Primeira Letra",
        category="Texto",
        description="Title Case ignorando conectivos em português.",
        action_type="prefill",
        template="PRI > ",
        matcher=lambda s: _match_prefix(s, "PRI"),
        handler=lambda s: _handle_prefix_command(s, "title_pt", "Primeira Letra (PT-BR)", "PRI >", transform_title_pt),
    ),
    CommandSpec(
        id="quote_single",
        label="Aspas Simples (SQL)",
        category="Formatação",
        description="Formata uma lista (um item por linha) com 'aspas simples' e vírgula.",
        action_type="prefill",
        template="AS > ",
        matcher=lambda s: _match_prefix(s, "AS"),
        handler=lambda s: _handle_quote_list(s, "quote_single", "Lista com Aspas Simples (SQL)", "AS >", "single"),
    ),
    CommandSpec(
        id="quote_double",
        label="Aspas Duplas (JSON)",
        category="Formatação",
        description='Formata uma lista (um item por linha) com "aspas duplas" e vírgula.',
        action_type="prefill",
        template="AD > ",
        matcher=lambda s: _match_prefix(s, "AD"),
        handler=lambda s: _handle_quote_list(s, "quote_double", "Lista com Aspas Duplas (JSON)", "AD >", "double"),
    ),
]


def get_command_catalog() -> List[Dict[str, str]]:
    """Serializa metadados dos comandos para popular a barra lateral da UI."""
    return [
        {
            "id": spec.id,
            "label": spec.label,
            "category": spec.category,
            "description": spec.description,
            "action_type": spec.action_type,
            "template": spec.template,
        }
        for spec in COMMANDS
    ]


def execute_command(raw_input: str) -> Dict[str, Any]:
    """Despacha a entrada do usuário pelo registry declarativo COMMANDS."""
    text = str(raw_input or "").strip()
    if not text:
        return {
            "success": False,
            "command_id": "empty",
            "title": "Entrada vazia",
            "error": "Digite um comando (ex.: CPF, 01/01/2024 - 15/06/2026, MA > texto, MI > texto, PRI > texto, AS > lista ou AD > lista).",
        }

    for spec in COMMANDS:
        if spec.matcher(text):
            return spec.handler(text)

    # Ajuda contextual caso o usuário tenha tentado informar uma data parcial
    if "/" in text and ("-" in text or "até" in text.lower() or "ate" in text.lower()):
        return {
            "success": False,
            "command_id": "date_diff",
            "title": "Intervalo de Datas",
            "error": "Formato de datas inválido. Use: DD/MM/AAAA - DD/MM/AAAA (ex.: 15/03/2024 - 20/06/2026).",
        }

    return {
        "success": False,
        "command_id": "unknown",
        "title": "Comando não reconhecido",
        "error": (
            "Não reconheci este comando. Exemplos válidos: "
            "CPF | 01/01/2024 - 15/06/2026 | MA > texto | MI > texto | PRI > joão da silva | AS > lista | AD > lista"
        ),
    }
