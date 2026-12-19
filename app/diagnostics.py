"""Syntax diagnostics without executing the source being edited."""
from __future__ import annotations

import ast
import json
import re
import xml.etree.ElementTree as ET

from host_locale import DEFAULT_LOCALE, LocalizedValueError, error_text, translate


MAX_DIAGNOSTIC_CHARS = 512_000


def _result(line, column, message, severity, source):
    return [{"line": max(1, line or 1), "column": max(1, column or 1),
             "message": str(message)[:260], "severity": severity, "source": source}]


def diagnose_text(language, text, locale=DEFAULT_LOCALE):
    def t(source, **values):
        return translate(locale, source, **values)

    if not isinstance(language, str) or len(language) > 40 or not isinstance(text, str):
        raise ValueError("Texto ou linguagem inválida.")
    kind = language.casefold()
    if kind not in {"python", "json", "xml"}:
        return []
    if len(text) > MAX_DIAGNOSTIC_CHARS:
        return _result(1, 1, t("Arquivo acima do limite de análise de sintaxe (512 mil caracteres)."),
                       "info", language)
    try:
        if kind == "python":
            tree = ast.parse(text)
            warnings = []
            for node in ast.walk(tree):
                if len(warnings) >= 50:
                    break
                if not isinstance(node, ast.Compare):
                    continue
                values = (node.left, *node.comparators)
                for idx, operator in enumerate(node.ops):
                    if not isinstance(operator, (ast.Is, ast.IsNot)):
                        continue
                    if any(isinstance(value, ast.Constant) and type(value.value) in (str, bytes, int, float, complex)
                           for value in values[idx:idx+2]):
                        warnings.extend(_result(node.lineno, node.col_offset + 1,
                            t("Comparação de literal com is/is not; use == ou != para comparar valores."), "warning", "Python"))
                        break
            return warnings[:50]
        elif kind == "json":
            def reject_constant(name):
                raise LocalizedValueError("{name} não é permitido pelo formato JSON.", name=name)
            duplicates = []
            def pairs(values):
                seen = {}
                for name, value in values:
                    if name in seen and len(duplicates) < 25:
                        duplicates.append(name)
                    seen[name] = value
                return seen
            json.loads(text, parse_constant=reject_constant, object_pairs_hook=pairs)
            return [item for key in duplicates
                    for item in _result(1, 1, t("Chave JSON repetida: {name}", name=repr(key)), "warning", "JSON")]
        else:
            if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
                return _result(1, 1, t("DOCTYPE e entidades personalizadas não são analisados."), "info", "XML")
            ET.fromstring(text)
    except SyntaxError as error:
        return _result(error.lineno, error.offset, error.msg, "error", "Python")
    except json.JSONDecodeError as error:
        return _result(error.lineno, error.colno, error.msg, "error", "JSON")
    except ET.ParseError as error:
        line, col = error.position
        return _result(line, col + 1, str(error), "error", "XML")
    except (RecursionError, ValueError) as error:
        return _result(1, 1, error_text(locale, error), "error", language)
    return []
