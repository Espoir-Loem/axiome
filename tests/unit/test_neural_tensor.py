"""Neural autodiff engine: finite-difference gradient checks, determinism, MLP training."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Callable

import pytest

np = pytest.importorskip("numpy")

import axiome.neural.tensor as T  # noqa: E402,N812
from axiome.core.errors import NeuralError  # noqa: E402
from axiome.i18n import t_in  # noqa: E402
from axiome.neural.tensor import Tensor  # noqa: E402

TOL = 1e-5  # float64, central differences with eps=1e-6


def _rand(seed: int, *shape: int) -> Tensor:
    return T.normal(shape, seed=seed, scale=1.0)


def _check(fn: Callable[..., Tensor], *inputs: Tensor) -> None:
    """Compare analytic gradients of ``sum(fn(*inputs) * w)`` with central differences."""
    out = fn(*inputs)
    w = T.normal(out.shape, seed=99, scale=1.0)

    def loss() -> Tensor:
        return T.sum(T.mul(fn(*inputs), w))

    for x in inputs:
        x.zero_grad()
    loss().backward()
    eps = 1e-6
    for x in inputs:
        num = np.zeros_like(x.data)
        it = np.nditer(x.data, flags=["multi_index"])
        for _ in it:
            idx = it.multi_index
            old = x.data[idx]
            x.data[idx] = old + eps
            hi = float(loss().data)
            x.data[idx] = old - eps
            lo = float(loss().data)
            x.data[idx] = old
            num[idx] = (hi - lo) / (2 * eps)
        assert np.max(np.abs(num - x.grad)) < TOL


def test_grad_add_broadcast() -> None:
    _check(T.add, _rand(1, 3, 4), _rand(2, 4))


def test_grad_mul_broadcast() -> None:
    _check(T.mul, _rand(1, 3, 4), _rand(2, 3, 1))


def test_grad_matmul() -> None:
    _check(T.matmul, _rand(1, 3, 4), _rand(2, 4, 2))


def test_grad_sum_mean() -> None:
    _check(lambda a: T.sum(a, axis=1), _rand(1, 3, 4))
    _check(lambda a: T.sum(a, axis=0, keepdims=True), _rand(1, 3, 4))
    _check(T.mean, _rand(1, 3, 4))
    _check(lambda a: T.mean(a, axis=1), _rand(1, 3, 4))


def test_grad_reshape_transpose() -> None:
    _check(lambda a: T.reshape(a, (4, 3)), _rand(1, 3, 4))
    _check(T.transpose, _rand(1, 3, 4))
    _check(lambda a: T.transpose(a, (2, 0, 1)), _rand(1, 2, 3, 4))


def test_grad_activations() -> None:
    _check(T.tanh, _rand(1, 3, 4))
    x = Tensor(np.array([[-1.5, -0.3, 0.4, 2.0]]))  # away from the kink at 0
    _check(T.relu, x)


def test_grad_softmax_log_softmax() -> None:
    _check(T.softmax, _rand(1, 3, 5))
    _check(T.log_softmax, _rand(1, 3, 5))


def test_grad_cross_entropy() -> None:
    targets = np.array([0, 2, 1])
    _check(lambda z: T.cross_entropy(z, targets), _rand(1, 3, 4))


def test_grad_embedding_with_repeated_ids() -> None:
    ids = np.array([[0, 2, 2], [1, 0, 3]])
    _check(lambda w: T.embedding(w, ids), _rand(1, 4, 3))


def test_grad_layer_norm() -> None:
    _check(T.layer_norm, _rand(1, 3, 5), _rand(2, 5), _rand(3, 5))


def test_softmax_rows_sum_to_one_and_stable() -> None:
    x = Tensor(np.array([[1000.0, 1001.0, 999.0]]))
    p = T.softmax(x).data
    assert np.isfinite(p).all()
    assert abs(float(p.sum()) - 1.0) < 1e-12


def test_shared_node_accumulates() -> None:
    x = Tensor(np.array([2.0]))
    T.sum(T.add(T.mul(x, x), x)).backward()
    assert float(x.grad[0]) == 5.0  # d(x^2 + x) = 2x + 1


def test_backward_order_is_stable() -> None:
    def run() -> bytes:
        a, b = _rand(1, 3, 3), _rand(2, 3, 3)
        T.sum(T.tanh(T.add(T.matmul(a, b), T.matmul(b, a)))).backward()
        return a.grad.tobytes() + b.grad.tobytes()

    assert run() == run()


def test_normal_is_seeded() -> None:
    assert _rand(7, 3, 3).data.tobytes() == _rand(7, 3, 3).data.tobytes()
    assert _rand(7, 3, 3).data.tobytes() != _rand(8, 3, 3).data.tobytes()


@pytest.mark.parametrize(
    "call",
    [
        lambda: T.add(_rand(1, 2, 3), _rand(2, 4, 3)),
        lambda: T.mul(_rand(1, 2, 3), _rand(2, 4)),
        lambda: T.matmul(_rand(1, 2, 3), _rand(2, 4, 2)),
        lambda: T.matmul(_rand(1, 3), _rand(2, 3)),
        lambda: T.reshape(_rand(1, 2, 3), (4, 2)),
        lambda: T.transpose(_rand(1, 2, 3), (0, 0)),
        lambda: T.sum(_rand(1, 2, 3), axis=5),
        lambda: T.softmax(_rand(1, 2, 3), axis=4),
        lambda: T.cross_entropy(_rand(1, 3), np.array([0])),
        lambda: T.cross_entropy(_rand(1, 2, 3), np.array([0, 1, 2])),
        lambda: T.cross_entropy(_rand(1, 2, 3), np.array([0, 3])),
        lambda: T.embedding(_rand(1, 4, 2), np.array([4])),
        lambda: T.embedding(_rand(1, 4), np.array([0])),
        lambda: T.layer_norm(_rand(1, 2, 3), _rand(2, 4), _rand(3, 3)),
        lambda: _rand(1, 2, 3).backward(),
    ],
)
def test_invalid_shapes_raise_clear_error(call: Callable[[], object]) -> None:
    with pytest.raises(NeuralError) as err:
        call()
    assert str(err.value) != err.value.message.key  # translated, not a bare key


def test_error_text_is_translated_in_both_languages() -> None:
    for lang in ("fr", "en"):
        assert t_in(lang, "neural.numpy_missing") != "neural.numpy_missing"
        assert "matmul" in t_in(lang, "neural.shape_error", op="matmul", detail="x")


def test_missing_numpy_raises_neural_error(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("axiome.neural.tensor", "axiome.neural"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, "numpy", None)
    with pytest.raises(NeuralError):
        importlib.import_module("axiome.neural.tensor")


def _train_xor(seed: int) -> tuple[list[float], bytes]:
    x = Tensor(np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]]))
    y = np.array([0, 1, 1, 0])
    w1, b1 = T.normal((2, 8), seed=seed), Tensor(np.zeros(8))
    w2, b2 = T.normal((8, 2), seed=seed + 1), Tensor(np.zeros(2))
    params = [w1, b1, w2, b2]
    for _ in range(300):
        for p in params:
            p.zero_grad()
        h = T.tanh(T.add(T.matmul(x, w1), b1))
        loss = T.cross_entropy(T.add(T.matmul(h, w2), b2), y)
        loss.backward()
        for p in params:
            p.data -= 0.5 * p.grad
    h = T.tanh(T.add(T.matmul(x, w1), b1))
    logits = T.add(T.matmul(h, w2), b2).data
    return [int(i) for i in np.argmax(logits, axis=1)], b"".join(p.data.tobytes() for p in params)


def test_xor_mlp_converges_and_is_byte_deterministic() -> None:
    pred1, bytes1 = _train_xor(0)
    _, bytes2 = _train_xor(0)
    assert pred1 == [0, 1, 1, 0]
    assert bytes1 == bytes2


def test_grad_broadcast_on_two_axes() -> None:
    _check(T.mul, _rand(1, 3, 1), _rand(2, 1, 4))
    _check(T.add, _rand(1, 3, 1), _rand(2, 1, 4))


def test_grad_of_weight_in_linear_layer() -> None:
    x = _rand(1, 5, 3)
    targets = np.array([0, 1, 2, 1, 0])
    _check(
        lambda w, b: T.cross_entropy(T.add(T.matmul(x, w), b), targets),
        _rand(2, 3, 3),
        _rand(3, 3),
    )


def test_second_backward_does_not_double_count_intermediates() -> None:
    x = Tensor(np.array([1.0, 2.0]))
    h = T.mul(x, x)
    T.sum(T.add(h, h)).backward()
    first = x.grad.copy()
    x.zero_grad()
    T.sum(T.add(h, h)).backward()
    assert np.array_equal(x.grad, first)


def test_shared_intermediate_across_two_losses() -> None:
    x = Tensor(np.array([1.0, 2.0]))
    h = T.mul(x, x)
    T.sum(h).backward()
    x.zero_grad()
    T.sum(T.mul(h, Tensor(3.0))).backward()
    assert np.array_equal(x.grad, 6.0 * x.data)


def test_cross_entropy_masked_logit_is_finite_without_warnings(
    recwarn: pytest.WarningsRecorder,
) -> None:
    z = Tensor(np.array([[0.0, -np.inf, 1.0], [2.0, 0.5, -np.inf]]))
    with np.errstate(all="raise"):
        loss = T.cross_entropy(z, np.array([0, 1 - 1]))
        loss.backward()
    assert np.isfinite(loss.data) and np.isfinite(z.grad).all()
    assert not [w for w in recwarn if issubclass(w.category, RuntimeWarning)]


def test_empty_inputs_raise() -> None:
    with pytest.raises(NeuralError):
        T.cross_entropy(Tensor(np.zeros((0, 3))), np.array([], dtype=int))
    with pytest.raises(NeuralError):
        T.mean(Tensor(np.zeros((0, 3))))


def test_constructor_copies_input() -> None:
    raw = np.array([1.0, 2.0])
    t = Tensor(raw)
    raw[0] = 99.0
    assert t.data[0] == 1.0
