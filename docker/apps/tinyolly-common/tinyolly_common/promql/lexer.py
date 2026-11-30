import re
from dataclasses import dataclass

from .errors import PromQLError


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    pos: int


_WS_RE = re.compile(r'[ \t\r\n]+')
_COMMENT_RE = re.compile(r'#[^\n]*')
_DURATION_RE = re.compile(
    r'(\d+\.?\d*|\.\d+)(ms|s|m|h|d|w|y)(?:(\d+\.?\d*|\.\d+)(ms|s|m|h|d|w|y))*'
)
_NUMBER_RE = re.compile(r'0[xX][0-9A-Fa-f]+|(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')
_IDENT_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*(:[A-Za-z_][A-Za-z0-9_:]*)*')
_STRING_DQ_RE = re.compile(r'"(?:[^"\\\n]|\\.)*"')
_STRING_SQ_RE = re.compile(r"'(?:[^'\\\n]|\\.)*'")
_STRING_BT_RE = re.compile(r'`[^`\n]*`')
_OP_MULTI_RE = re.compile(r'==|!=|=~|!~|>=|<=')
_OP_SINGLE_RE = re.compile(r'=|>|<|\+|-|\*|/|%|\^|@|:|\(|\)|\{|\}|\[|\]|,')

_UNIT_SECONDS = {
    'ms': 0.001,
    's': 1.0,
    'm': 60.0,
    'h': 3600.0,
    'd': 86400.0,
    'w': 604800.0,
    'y': 31536000.0,
}

_ESCAPE_MAP = {
    'a': '\a',
    'b': '\b',
    'f': '\f',
    'n': '\n',
    'r': '\r',
    't': '\t',
    'v': '\v',
    '\\': '\\',
    "'": "'",
    '"': '"',
}

_HEX_DIGITS = set('0123456789abcdefABCDEF')


def _decode_escapes(s: str, start_pos: int) -> str:
    result: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt in _ESCAPE_MAP:
                result.append(_ESCAPE_MAP[nxt])
                i += 2
            elif nxt == 'x':
                if i + 4 > len(s) or not all(c in _HEX_DIGITS for c in s[i + 2:i + 4]):
                    raise PromQLError(f"invalid escape \\x at position {start_pos + i}")
                result.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
            elif nxt == 'u':
                if i + 6 > len(s) or not all(c in _HEX_DIGITS for c in s[i + 2:i + 6]):
                    raise PromQLError(f"invalid escape \\u at position {start_pos + i}")
                result.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
            elif nxt == 'U':
                if i + 10 > len(s) or not all(c in _HEX_DIGITS for c in s[i + 2:i + 10]):
                    raise PromQLError(f"invalid escape \\U at position {start_pos + i}")
                code = int(s[i + 2:i + 10], 16)
                if code > 0x10FFFF:
                    raise PromQLError(f"invalid escape \\U at position {start_pos + i}")
                result.append(chr(code))
                i += 10
            else:
                raise PromQLError(f"invalid escape \\{nxt} at position {start_pos + i}")
        else:
            result.append(s[i])
            i += 1
    return ''.join(result)


def _parse_duration(s: str) -> float:
    total = 0.0
    i = 0
    while i < len(s):
        j = i
        if s[j] == '.':
            j += 1
        while j < len(s) and (s[j].isdigit() or s[j] == '.'):
            j += 1
        num = float(s[i:j])
        if s[j:j + 2] == 'ms':
            unit = 'ms'
            j += 2
        else:
            unit = s[j]
            j += 1
        total += num * _UNIT_SECONDS[unit]
        i = j
    return total


def _check_follow(text: str, end: int, n: int, what: str) -> None:
    if end < n and (text[end].isalnum() or text[end] == '.'):
        raise PromQLError(f"invalid character '{text[end]}' after {what} at position {end}")


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    pos = 0
    n = len(text)

    while pos < n:
        m = _WS_RE.match(text, pos)
        if m:
            pos = m.end()
            continue

        m = _COMMENT_RE.match(text, pos)
        if m:
            pos = m.end()
            continue

        m = _DURATION_RE.match(text, pos)
        if m:
            value = _parse_duration(m.group(0))
            end = m.end()
            _check_follow(text, end, n, "duration")
            tokens.append(Token("DURATION", value, pos))
            pos = end
            continue

        m = _NUMBER_RE.match(text, pos)
        if m:
            raw = m.group(0)
            if raw.startswith('0x') or raw.startswith('0X'):
                value = float(int(raw, 16))
            else:
                value = float(raw)
            end = m.end()
            _check_follow(text, end, n, "number")
            tokens.append(Token("NUMBER", value, pos))
            pos = end
            continue

        m = _IDENT_RE.match(text, pos)
        if m:
            tokens.append(Token("IDENT", m.group(0), pos))
            pos = m.end()
            continue

        if text[pos] == '"':
            m = _STRING_DQ_RE.match(text, pos)
            if not m:
                raise PromQLError(f"unterminated string at position {pos}")
            raw = m.group(0)[1:-1]
            value = _decode_escapes(raw, pos + 1)
            tokens.append(Token("STRING", value, pos))
            pos = m.end()
            continue

        if text[pos] == "'":
            m = _STRING_SQ_RE.match(text, pos)
            if not m:
                raise PromQLError(f"unterminated string at position {pos}")
            raw = m.group(0)[1:-1]
            value = _decode_escapes(raw, pos + 1)
            tokens.append(Token("STRING", value, pos))
            pos = m.end()
            continue

        if text[pos] == '`':
            m = _STRING_BT_RE.match(text, pos)
            if not m:
                raise PromQLError(f"unterminated string at position {pos}")
            value = m.group(0)[1:-1]
            tokens.append(Token("STRING", value, pos))
            pos = m.end()
            continue

        m = _OP_MULTI_RE.match(text, pos)
        if m:
            tokens.append(Token("OP", m.group(0), pos))
            pos = m.end()
            continue

        m = _OP_SINGLE_RE.match(text, pos)
        if m:
            tokens.append(Token("OP", m.group(0), pos))
            pos = m.end()
            continue

        raise PromQLError(f"unexpected character '{text[pos]}' at position {pos}")

    tokens.append(Token("EOF", None, n))
    return tokens
