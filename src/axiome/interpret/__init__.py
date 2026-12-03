"""Optional instruction interpreter (ADR-0013).

An interpreter turns a free sentence into a validated :class:`Directive`. It only
translates: Axiome executes and verifies. Standard library only, nothing is sent
anywhere by this package itself.
"""

from __future__ import annotations

from axiome.interpret.directive import Directive, parse_directive
from axiome.interpret.interpreter import (
    CachedInterpreter,
    Interpreter,
    interpret_or_none,
)

__all__ = ["CachedInterpreter", "Directive", "Interpreter", "interpret_or_none", "parse_directive"]
