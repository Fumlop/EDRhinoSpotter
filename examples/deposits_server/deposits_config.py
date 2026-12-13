"""Admin settings: the environment, else .env beside this file (DEPOSITS_ENV: another path), else the default.

.env lines: KEY=value; blank lines and lines starting with # are skipped. example.env lists every key.
"""
import os

PATH = os.environ.get('DEPOSITS_ENV') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')


def _read(path):
    """{KEY: value} of a .env file; {} when it does not exist."""
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return {}
    values = {}
    for line in lines:
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"\'')
    return values


_FILE = _read(PATH)


def get(name, default):
    """`name` from the environment or .env as the type of `default` (int, float, str); `default` when unset or empty.
    Raises SystemExit naming the key on a value of the wrong type or below 1 for numbers."""
    raw = os.environ.get(name) or _FILE.get(name)
    if not raw:
        return default
    try:
        value = type(default)(raw)
    except ValueError:
        raise SystemExit(f'{name}={raw!r} (environment or {PATH}): not a {type(default).__name__}') from None
    if isinstance(value, (int, float)) and value < 1:
        raise SystemExit(f'{name}={raw!r} (environment or {PATH}): must be 1 or more')
    return value
