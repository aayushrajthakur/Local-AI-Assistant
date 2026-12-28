import re


SUPERSCRIPT_TRANSLATION = str.maketrans(
    "0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾"
)
SUBSCRIPT_TRANSLATION = str.maketrans(
    "0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"
)
LATEX_SYMBOLS = {
    r"\times": "×",
    r"\cdot": "·",
    r"\div": "÷",
    r"\approx": "≈",
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\neq": "≠",
    r"\pi": "π",
    r"\theta": "θ",
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\infty": "∞",
    r"\pm": "±",
    r"\%": "%",
    r"\left": "",
    r"\right": "",
}


def _unicode_power(value):
    converted = value.translate(SUPERSCRIPT_TRANSLATION)
    if converted != value or all(char in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾" for char in value):
        return converted
    return "^(" + value + ")"


def _unicode_index(value):
    converted = value.translate(SUBSCRIPT_TRANSLATION)
    if converted != value or all(char in "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎" for char in value):
        return converted
    return "_(" + value + ")"


def _has_math_content(value):
    value = value.strip()
    return bool(
        value
        and (
            re.search(r"\\[A-Za-z]+|[=<>×·÷√≈≤≥≠±⁄^_]", value)
            or re.fullmatch(r"[A-Za-z][A-Za-z0-9]*|\d+(?:\.\d+)?", value)
        )
    )


def _strip_math_delimiters(text):
    text = re.sub(
        r"\\\((.*?)\\\)|\\\[(.*?)\\\]",
        lambda match: match.group(1) or match.group(2),
        text,
        flags=re.DOTALL,
    )
    text = re.sub(
        r"\$\$(.*?)\$\$",
        lambda match: match.group(1),
        text,
        flags=re.DOTALL,
    )
    result = []
    index = 0
    while index < len(text):
        if text[index] != "$":
            result.append(text[index])
            index += 1
            continue
        closing = text.find("$", index + 1)
        if closing < 0:
            result.append(text[index:])
            break
        content = text[index + 1:closing]
        if _has_math_content(content):
            result.append(content)
            index = closing + 1
        else:
            result.append("$")
            index += 1
    return "".join(result)


def format_math_text(text):
    """Convert common LaTeX math notation to Unicode without changing code."""
    def format_fragment(fragment):
        fragment = _strip_math_delimiters(fragment)
        fragment = re.sub(
            r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}",
            r"\1⁄\2",
            fragment,
        )
        fragment = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√(\1)", fragment)
        for command, symbol in LATEX_SYMBOLS.items():
            fragment = fragment.replace(command, symbol)
        fragment = re.sub(
            r"\^\{([^{}]+)\}|\^([0-9+\-=()]+)",
            lambda match: _unicode_power(match.group(1) or match.group(2)),
            fragment,
        )
        fragment = re.sub(
            r"_\{([^{}]+)\}|_([0-9+\-=()]+)",
            lambda match: _unicode_index(match.group(1) or match.group(2)),
            fragment,
        )
        fragment = re.sub(
            r"\\(?:text|mathrm|mathbf|operatorname)\s*\{([^{}]*)\}",
            r"\1",
            fragment,
        )
        fragment = re.sub(r"\\([A-Za-z]+)", r"\1", fragment)
        return fragment.replace("{", "").replace("}", "")

    parts = re.split(r"(```[\s\S]*?```|`[^`\n]*`)", text)
    return "".join(
        part if part.startswith("`") else format_fragment(part)
        for part in parts
    )
