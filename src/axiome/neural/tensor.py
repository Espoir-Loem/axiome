"""Tensors and reverse-mode automatic differentiation, in NumPy alone (ADR-0003).

Everything is float64 and deterministic: no implicit randomness (initialisers take
an explicit seed, ``Generator(PCG64(seed))``) and ``backward`` walks a stable
topological order (depth-first, parents in declaration order).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from axiome.core.errors import NeuralError

try:
    import numpy as np
    from numpy.typing import NDArray
except ImportError as exc:  # NumPy is an optional dependency (extra "neural")
    raise NeuralError("neural.numpy_missing") from exc

Array = NDArray[np.float64]
Shape = tuple[int, ...]
_Backward = Callable[[Array], tuple[Array, ...]]


def _shape_error(op: str, detail: str) -> NeuralError:
    return NeuralError("neural.shape_error", op=op, detail=detail)


class Tensor:
    """An n-dimensional array that records how it was computed."""

    def __init__(
        self,
        data: object,
        parents: tuple[Tensor, ...] = (),
        backward_fn: _Backward | None = None,
    ) -> None:
        self.data: Array = np.array(data, dtype=np.float64)  # copy: no aliasing
        self.grad: Array = np.zeros_like(self.data)
        self._parents = parents
        self._backward_fn = backward_fn

    @property
    def shape(self) -> Shape:
        return tuple(self.data.shape)

    def zero_grad(self) -> None:
        self.grad = np.zeros_like(self.data)

    def backward(self) -> None:
        """Accumulate d(self)/d(leaf) into every ancestor's ``grad`` (self must be scalar).

        Leaves (tensors without a backward function) accumulate across calls, as in other
        engines: call ``zero_grad()`` on them between steps. Intermediate nodes of the
        traversed graph are reset first, so repeated calls never double-count them.
        Backward functions read ``.data`` when ``backward`` runs: do not modify tensors in
        place between the forward and the backward pass.
        """
        if self.data.size != 1:
            raise NeuralError("neural.not_scalar", shape=str(self.shape))
        order: list[Tensor] = []
        seen: set[int] = set()
        stack: list[tuple[Tensor, int]] = [(self, 0)]
        while stack:  # iterative post-order DFS: stable and recursion-free
            node, i = stack.pop()
            if i == 0:
                if id(node) in seen:
                    continue
                seen.add(id(node))
            if i < len(node._parents):
                stack.append((node, i + 1))
                stack.append((node._parents[i], 0))
            else:
                order.append(node)
        for node in order:
            if node._backward_fn is not None:
                node.zero_grad()
        self.grad = self.grad + np.ones_like(self.data)
        for node in reversed(order):
            if node._backward_fn is not None:
                for parent, g in zip(node._parents, node._backward_fn(node.grad), strict=True):
                    parent.grad = parent.grad + g

    def __add__(self, other: Tensor) -> Tensor:
        return add(self, other)

    def __mul__(self, other: Tensor) -> Tensor:
        return mul(self, other)

    def __matmul__(self, other: Tensor) -> Tensor:
        return matmul(self, other)


def normal(shape: Shape, *, seed: int, scale: float = 0.5) -> Tensor:
    """Gaussian initialiser from an explicit seed."""
    rng = np.random.Generator(np.random.PCG64(seed))
    return Tensor(rng.standard_normal(shape) * scale)


def _unbroadcast(g: Array, shape: Shape) -> Array:
    while g.ndim > len(shape):
        g = g.sum(axis=0)
    for i, n in enumerate(shape):
        if n == 1 and g.shape[i] != 1:
            g = g.sum(axis=i, keepdims=True)
    return g


def _broadcast_check(op: str, a: Tensor, b: Tensor) -> None:
    try:
        np.broadcast_shapes(a.shape, b.shape)
    except ValueError:
        raise _shape_error(op, f"{a.shape} vs {b.shape}") from None


def add(a: Tensor, b: Tensor) -> Tensor:
    _broadcast_check("add", a, b)
    return Tensor(
        a.data + b.data,
        (a, b),
        lambda g: (_unbroadcast(g, a.shape), _unbroadcast(g, b.shape)),
    )


def mul(a: Tensor, b: Tensor) -> Tensor:
    _broadcast_check("mul", a, b)
    return Tensor(
        a.data * b.data,
        (a, b),
        lambda g: (_unbroadcast(g * b.data, a.shape), _unbroadcast(g * a.data, b.shape)),
    )


def matmul(a: Tensor, b: Tensor) -> Tensor:
    if a.data.ndim != 2 or b.data.ndim != 2 or a.shape[1] != b.shape[0]:
        raise _shape_error("matmul", f"{a.shape} @ {b.shape}")
    return Tensor(a.data @ b.data, (a, b), lambda g: (g @ b.data.T, a.data.T @ g))


def _check_axis(op: str, x: Tensor, axis: int | None) -> None:
    if axis is not None and not -x.data.ndim <= axis < x.data.ndim:
        raise _shape_error(op, f"axis {axis} for shape {x.shape}")


def sum(x: Tensor, axis: int | None = None, keepdims: bool = False) -> Tensor:
    _check_axis("sum", x, axis)

    def back(g: Array) -> tuple[Array, ...]:
        if axis is not None and not keepdims:
            g = np.expand_dims(g, axis)
        return (np.broadcast_to(g, x.shape).copy(),)

    # Typed as Any: NumPy's stubs differ by version, so no ``type: ignore`` is portable.
    data: Any = x.data
    reduced = data.sum(axis=axis, keepdims=keepdims)
    return Tensor(reduced, (x,), back)


def mean(x: Tensor, axis: int | None = None, keepdims: bool = False) -> Tensor:
    _check_axis("mean", x, axis)
    count = x.data.size if axis is None else x.shape[axis]
    if count == 0:
        raise _shape_error("mean", f"empty reduction over shape {x.shape}")
    return mul(sum(x, axis, keepdims), Tensor(1.0 / count))


def reshape(x: Tensor, shape: Shape) -> Tensor:
    if int(np.prod(shape)) != x.data.size:
        raise _shape_error("reshape", f"{x.shape} -> {shape}")
    return Tensor(x.data.reshape(shape), (x,), lambda g: (g.reshape(x.shape),))


def transpose(x: Tensor, axes: Sequence[int] | None = None) -> Tensor:
    perm = tuple(reversed(range(x.data.ndim))) if axes is None else tuple(axes)
    if sorted(perm) != list(range(x.data.ndim)):
        raise _shape_error("transpose", f"axes {perm} for shape {x.shape}")
    inverse = tuple(int(i) for i in np.argsort(perm))
    return Tensor(x.data.transpose(perm), (x,), lambda g: (g.transpose(inverse),))


def relu(x: Tensor) -> Tensor:
    return Tensor(np.maximum(x.data, 0.0), (x,), lambda g: (g * (x.data > 0.0),))


def tanh(x: Tensor) -> Tensor:
    y = np.tanh(x.data)
    return Tensor(y, (x,), lambda g: (g * (1.0 - y * y),))


def softmax(x: Tensor, axis: int = -1) -> Tensor:
    _check_axis("softmax", x, axis)
    e = np.exp(x.data - x.data.max(axis=axis, keepdims=True))
    y = e / e.sum(axis=axis, keepdims=True)
    return Tensor(y, (x,), lambda g: (y * (g - (g * y).sum(axis=axis, keepdims=True)),))


def log_softmax(x: Tensor, axis: int = -1) -> Tensor:
    _check_axis("log_softmax", x, axis)
    shifted = x.data - x.data.max(axis=axis, keepdims=True)
    y = shifted - np.log(np.exp(shifted).sum(axis=axis, keepdims=True))
    return Tensor(y, (x,), lambda g: (g - np.exp(y) * g.sum(axis=axis, keepdims=True),))


def _int_ids(op: str, ids: object, upper: int) -> NDArray[np.int64]:
    arr = np.asarray(ids)
    if arr.dtype.kind not in "iu":
        raise _shape_error(op, "integer indices required")
    if arr.size and (arr.min() < 0 or arr.max() >= upper):
        raise NeuralError("neural.index_error", op=op, detail=f"[0, {upper})")
    return arr.astype(np.int64)


def cross_entropy(logits: Tensor, targets: object) -> Tensor:
    """Mean negative log-likelihood of integer ``targets`` (N,) under ``logits`` (N, C)."""
    if logits.data.ndim != 2:
        raise _shape_error("cross_entropy", f"logits {logits.shape} must be (N, C)")
    ids = _int_ids("cross_entropy", targets, logits.shape[1])
    if ids.shape != (logits.shape[0],):
        raise _shape_error("cross_entropy", f"targets {ids.shape} vs logits {logits.shape}")
    n = ids.size
    if n == 0:
        raise _shape_error("cross_entropy", "empty batch")
    rows = np.arange(n)
    lp = log_softmax(logits)

    def back(g: Array) -> tuple[Array, ...]:
        out = np.zeros_like(lp.data)
        np.add.at(out, (rows, ids), -g / n)
        return (out,)

    return Tensor(-lp.data[rows, ids].mean(), (lp,), back)


def embedding(weight: Tensor, ids: object) -> Tensor:
    """Gather rows of ``weight`` (V, D) at integer ``ids`` of any shape."""
    if weight.data.ndim != 2:
        raise _shape_error("embedding", f"weight {weight.shape} must be (V, D)")
    idx = _int_ids("embedding", ids, weight.shape[0])

    def back(g: Array) -> tuple[Array, ...]:
        out = np.zeros_like(weight.data)
        np.add.at(out, idx, g)
        return (out,)

    return Tensor(weight.data[idx], (weight,), back)


def layer_norm(x: Tensor, gamma: Tensor, beta: Tensor, eps: float = 1e-5) -> Tensor:
    """Normalise over the last axis, then scale by ``gamma`` and shift by ``beta``."""
    d = x.shape[-1] if x.data.ndim else 0
    if x.data.ndim == 0 or gamma.shape != (d,) or beta.shape != (d,):
        raise _shape_error("layer_norm", f"{x.shape} vs {gamma.shape}, {beta.shape}")
    centered = x.data - x.data.mean(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt((centered**2).mean(axis=-1, keepdims=True) + eps)
    xhat = centered * inv

    def back(g: Array) -> tuple[Array, ...]:
        dxhat = g * gamma.data
        dx = inv * (
            dxhat
            - dxhat.mean(axis=-1, keepdims=True)
            - xhat * (dxhat * xhat).mean(axis=-1, keepdims=True)
        )
        flat = (-1, d)
        return (dx, (g * xhat).reshape(flat).sum(axis=0), g.reshape(flat).sum(axis=0))

    return Tensor(xhat * gamma.data + beta.data, (x, gamma, beta), back)
