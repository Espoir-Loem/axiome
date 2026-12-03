"""Reference functions Axiome can write, each checked by properties in the sandbox.

Nothing here is generated: every entry is a hand-written Python function with the
words that name it (French and English), a property that any correct
implementation satisfies, and a deterministic family of inputs. At answer time the
function and its property run in the sandbox (``verify``); a function that does not
pass is never given. The catalog is sorted by id. User-facing texts (title, what it
does, docstring) live in the locale catalogs under ``code.lib.<id>.*``.
"""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass

from axiome.code.sandbox import SandboxLimits, run
from axiome.core.errors import CodeError
from axiome.i18n import t_in

DOC_MARK = "@DOC@"
TIMEOUT_SECONDS = 20.0

HARNESS = """\
def _lcg(seed):
    while True:
        seed = (seed * 1103515245 + 12345) % 2147483648
        yield seed


def _words(alphabet, longest):
    out = [""]
    layer = [""]
    for _ in range(longest):
        layer = [w + c for w in layer for c in alphabet]
        out.extend(layer)
    return out


def _lists(values, longest):
    out = [[]]
    layer = [[]]
    for _ in range(longest):
        layer = [w + [v] for w in layer for v in values]
        out.extend(layer)
    return out


def _random_lists(count, longest, spread):
    rng = _lcg(7)
    return [
        [next(rng) % (2 * spread + 1) - spread for _ in range(next(rng) % (longest + 1))]
        for _ in range(count)
    ]


def _nested(depth):
    if depth == 0:
        return [1, 2, 3]
    inner = _nested(depth - 1)
    return [[], *inner, [inner[0]], [inner[0], inner[-1]], [inner[-1], [inner[0]]]]


def _random_trees(count):
    rng = _lcg(11)

    def tree(depth):
        size = next(rng) % 4
        return [
            tree(depth - 1) if depth and next(rng) % 3 == 0 else next(rng) % 10
            for _ in range(size)
        ]

    return [tree(3) for _ in range(count)]


def cases(kind):
    if kind == "list":
        return [(x,) for x in _lists((-2, 0, 1, 2, 2), 3) + _random_lists(60, 12, 50)]
    if kind == "text":
        return [(s,) for s in _words("aB c", 4) + ["Esope reste ici et se repose", "été"]]
    if kind == "natural":
        return [(n,) for n in range(0, 21)]
    if kind == "pair":
        return [(a, b) for a in range(-12, 31) for b in range(-12, 31)]
    if kind == "sorted_pair":
        small = [sorted(x) for x in _lists((0, 1, 2), 3)]
        return [(a, b) for a in small for b in small]
    if kind == "search":
        pool = [sorted(x) for x in _lists((-1, 0, 1, 2), 4) + _random_lists(30, 12, 9)]
        return [(a, v) for a in pool for v in range(-3, 4)]
    if kind == "target":
        return [(x, v) for x in _lists((0, 1, 2), 4) for v in range(-1, 4)]
    if kind == "nested":
        fixed = (_nested(0), _nested(1), _nested(2), [], [[]], [[[]]])
        return [(x,) for x in fixed + tuple(_random_trees(60))]
    raise KeyError(kind)


def run_checks(kind, fn, prop):
    passed = 0
    for case in cases(kind):
        if prop(fn, *case) is not True:
            print("FAIL", repr(case))
            raise SystemExit(1)
        passed += 1
    print("OK", passed)
"""


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    function: str  # name of the function in ``source``
    signature: str
    words_fr: tuple[str, ...]  # folded words naming the task; a trailing * is a prefix
    words_en: tuple[str, ...]
    source: str  # the function; DOC_MARK stands for its docstring
    kind: str  # family of inputs of the harness (see ``cases``)
    prop: str  # ``def prop(f, *case) -> bool`` source

    def words(self) -> tuple[str, ...]:
        return self.words_fr + self.words_en

    def title(self, locale: str) -> str:
        return t_in(locale, f"code.lib.{self.id}.title")

    def what(self, locale: str) -> str:
        return t_in(locale, f"code.lib.{self.id}.what")

    def code(self, locale: str) -> str:
        return (
            self.source.replace(DOC_MARK, t_in(locale, f"code.lib.{self.id}.doc")).rstrip() + "\n"
        )


def _e(  # noqa: PLR0917
    id: str,
    function: str,
    signature: str,
    fr: str,
    en: str,
    source: str,
    kind: str,
    prop: str,
) -> Entry:
    return Entry(id, function, signature, tuple(fr.split()), tuple(en.split()), source, kind, prop)


_LIST_CASES = "list"

CATALOG: tuple[Entry, ...] = tuple(
    sorted(
        (
            _e(
                "binary_search",
                "binary_search",
                "binary_search(items, target)",
                "dichotom* recherch* cherch* index indice",
                "binary search* index lookup",
                '''def binary_search(items, target):
    """@DOC@"""
    low, high = 0, len(items) - 1
    while low <= high:
        middle = (low + high) // 2
        if items[middle] < target:
            low = middle + 1
        elif items[middle] > target:
            high = middle - 1
        else:
            return middle
    return -1
''',
                "search",
                """def prop(f, items, target):
    found = f(items, target)
    return items[found] == target if found != -1 else target not in items
""",
            ),
            _e(
                "count_occurrences",
                "count_occurrences",
                "count_occurrences(items, target)",
                "compt* occurrence* occurrences frequen*",
                "count* occurrence* occurrences times frequency",
                '''def count_occurrences(items, target):
    """@DOC@"""
    total = 0
    for item in items:
        if item == target:
            total += 1
    return total
''',
                "target",
                """def prop(f, items, target):
    return f(items, target) == len([i for i in items if i == target]) == items.count(target)
""",
            ),
            _e(
                "factorial",
                "factorial",
                "factorial(n)",
                "factoriel*",
                "factorial*",
                '''def factorial(n):
    """@DOC@"""
    if n < 0:
        raise ValueError("n must be non-negative")
    result = 1
    for factor in range(2, n + 1):
        result *= factor
    return result
''',
                "natural",
                """def prop(f, n):
    return f(n) == (1 if n == 0 else n * f(n - 1)) and (n == 0 or f(n) % n == 0)
""",
            ),
            _e(
                "fibonacci",
                "fibonacci",
                "fibonacci(n)",
                "fibonacci fibo suite*",
                "fibonacci fibo",
                '''def fibonacci(n):
    """@DOC@"""
    if n < 0:
        raise ValueError("n must be non-negative")
    previous, current = 0, 1
    for _ in range(n):
        previous, current = current, previous + current
    return previous
''',
                "natural",
                """def prop(f, n):
    return f(0) == 0 and f(1) == 1 and (n < 2 or f(n) == f(n - 1) + f(n - 2))
""",
            ),
            _e(
                "flatten",
                "flatten",
                "flatten(nested)",
                "aplat* aplanir applat* nivel*",
                "flatten* flat",
                '''def flatten(nested):
    """@DOC@"""
    flat = []
    for item in nested:
        if isinstance(item, list):
            flat.extend(flatten(item))
        else:
            flat.append(item)
    return flat
''',
                "nested",
                """def prop(f, nested):
    import re
    return f(nested) == [int(token) for token in re.findall(r"\\d+", repr(nested))]
""",
            ),
            _e(
                "gcd",
                "gcd",
                "gcd(a, b)",
                "pgcd gcd diviseur* commun*",
                "gcd greatest common divisor*",
                '''def gcd(a, b):
    """@DOC@"""
    a, b = abs(a), abs(b)
    while b:
        a, b = b, a % b
    return a
''',
                "pair",
                """def prop(f, a, b):
    g = f(a, b)
    if a == 0 and b == 0:
        return g == 0
    common = [d for d in range(1, max(abs(a), abs(b)) + 1) if a % d == 0 and b % d == 0]
    return g == max(common) and g == f(b, a)
""",
            ),
            _e(
                "is_palindrome",
                "is_palindrome",
                "is_palindrome(text)",
                "palindrom*",
                "palindrom*",
                '''def is_palindrome(text):
    """@DOC@"""
    letters = [c.lower() for c in text if c.isalnum()]
    return letters == letters[::-1]
''',
                "text",
                """def prop(f, text):
    letters = "".join(c.lower() for c in text if c.isalnum())
    return f(text) == (letters == letters[::-1]) and f(text + text[::-1]) is True
""",
            ),
            _e(
                "is_prime",
                "is_prime",
                "is_prime(n)",
                "premier* primalite",
                "prime* primality",
                '''def is_prime(n):
    """@DOC@"""
    if n < 2:
        return False
    divisor = 2
    while divisor * divisor <= n:
        if n % divisor == 0:
            return False
        divisor += 1
    return True
''',
                "pair",
                """def prop(f, a, b):
    return f(a) == (a > 1 and all(a % d for d in range(2, a))) and (
        not f(a * b) or abs(a) < 2 or abs(b) < 2 or a * b < 2
    )
""",
            ),
            _e(
                "maximum",
                "maximum",
                "maximum(items)",
                "maximum max grand* extremum",
                "maximum max largest biggest greatest highest",
                '''def maximum(items):
    """@DOC@"""
    if not items:
        raise ValueError("empty list")
    best = items[0]
    for item in items[1:]:
        if item > best:
            best = item
    return best
''',
                _LIST_CASES,
                """def prop(f, items):
    if not items:
        try:
            f(items)
        except ValueError:
            return True
        return False
    best = f(items)
    return best in items and all(item <= best for item in items)
""",
            ),
            _e(
                "merge_sorted",
                "merge_sorted",
                "merge_sorted(left, right)",
                "fusion* fusionn* mela* interclass*",
                "merge* combine*",
                '''def merge_sorted(left, right):
    """@DOC@"""
    merged = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged
''',
                "sorted_pair",
                """def prop(f, left, right):
    before = (list(left), list(right))
    merged = f(left, right)
    return merged == sorted(left + right) and (left, right) == before
""",
            ),
            _e(
                "minimum",
                "minimum",
                "minimum(items)",
                "minimum min petit*",
                "minimum min smallest lowest least",
                '''def minimum(items):
    """@DOC@"""
    if not items:
        raise ValueError("empty list")
    best = items[0]
    for item in items[1:]:
        if item < best:
            best = item
    return best
''',
                _LIST_CASES,
                """def prop(f, items):
    if not items:
        try:
            f(items)
        except ValueError:
            return True
        return False
    best = f(items)
    return best in items and all(item >= best for item in items)
""",
            ),
            _e(
                "reverse_string",
                "reverse_string",
                "reverse_string(text)",
                "invers* renvers* retourn*",
                "revers* invert* backwards",
                '''def reverse_string(text):
    """@DOC@"""
    return text[::-1]
''',
                "text",
                """def prop(f, text):
    out = f(text)
    return len(out) == len(text) and f(out) == text and all(
        out[i] == text[len(text) - 1 - i] for i in range(len(text))
    )
""",
            ),
            _e(
                "sort_list",
                "sort_list",
                "sort_list(items, reverse=False, key=None)",
                "tri tris trie tries trier trions triez ordonn* classer croissant* decroissant*",
                "sort sorts sorting order* rank*",
                '''def sort_list(items, reverse=False, key=None):
    """@DOC@"""
    return sorted(items, key=key, reverse=reverse)
''',
                _LIST_CASES,
                """def prop(f, items):
    before = list(items)
    up, down = f(items), f(items, reverse=True)
    by_key = f(items, key=lambda x: -x)
    return (
        items == before
        and all(up[i] <= up[i + 1] for i in range(len(up) - 1))
        and all(down[i] >= down[i + 1] for i in range(len(down) - 1))
        and sorted(up) == sorted(before) == sorted(down)
        and by_key == f(items, reverse=True)
    )
""",
            ),
            _e(
                "sum_list",
                "sum_list",
                "sum_list(items)",
                "somm* addition* total* additionn*",
                "sum* add* total*",
                '''def sum_list(items):
    """@DOC@"""
    total = 0
    for item in items:
        total += item
    return total
''',
                _LIST_CASES,
                """def prop(f, items):
    half = len(items) // 2
    return f(items) == sum(items) and f(items) == f(items[:half]) + f(items[half:])
""",
            ),
            _e(
                "unique_ordered",
                "unique_ordered",
                "unique_ordered(items)",
                "doublon* dedoubl* uniq* distinct* repet*",
                "duplicat* dedup* uniq* distinct* repeat*",
                '''def unique_ordered(items):
    """@DOC@"""
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
''',
                _LIST_CASES,
                """def prop(f, items):
    out = f(items)
    first = [x for i, x in enumerate(items) if x not in items[:i]]
    return out == first and len(set(out)) == len(out)
""",
            ),
        ),
        key=lambda entry: entry.id,
    )
)

BY_ID = {entry.id: entry for entry in CATALOG}


@dataclass(frozen=True, slots=True)
class Verification:
    """Outcome of running an entry's property in the sandbox."""

    available: bool  # False: the sandbox could not run at all
    passed: int  # number of cases that held
    ok: bool
    detail: str = ""  # first failing case, when ``ok`` is False


def script(entry: Entry, locale: str = "en") -> str:
    """The self-contained program the sandbox runs: harness, function, property, runner."""
    return "\n".join(
        (
            HARNESS,
            entry.code(locale),
            entry.prop,
            f"run_checks({entry.kind!r}, {entry.function}, prop)",
            "",
        )
    )


def verify(entry: Entry, locale: str = "en") -> Verification:
    """Run the function against its properties in the sandbox, at answer time."""
    limits = SandboxLimits(timeout_seconds=TIMEOUT_SECONDS)
    try:
        with tempfile.TemporaryDirectory(prefix="axiome-lib-") as empty:
            result = run(
                empty,
                [sys.executable, "check.py"],
                limits,
                overlay={"check.py": script(entry, locale)},
            )
    except (CodeError, OSError):
        return Verification(False, 0, False)
    line = result.stdout.strip().splitlines()[-1:] or [""]
    parts = line[0].split()
    if result.passed and len(parts) == 2 and parts[0] == "OK" and parts[1].isdigit():
        return Verification(True, int(parts[1]), True)
    if result.returncode in (0, 1) and not result.timed_out:
        return Verification(True, 0, False, line[0] or result.stderr.strip()[-200:])
    return Verification(False, 0, False)


def _matches(word: str, token: str) -> bool:
    return token.startswith(word[:-1]) if word.endswith("*") else token == word


def select(tokens: list[str]) -> tuple[Entry, ...]:
    """Entries named by the request's folded words: the best score, ties kept."""
    scored = [
        (sum(any(_matches(w, tok) for w in entry.words()) for tok in set(tokens)), entry)
        for entry in CATALOG
    ]
    best = max((score for score, _ in scored), default=0)
    return tuple(entry for score, entry in scored if score and score == best)
