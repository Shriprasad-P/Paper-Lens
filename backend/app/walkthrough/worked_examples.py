"""Worked numeric examples for standard formulas. Pure arithmetic: no model call, no paper numbers.

An example is offered only when the paper's equation clearly has the shape of a known formula. It is shown as
"illustrative numbers" with the generic form of the formula, never as a result the paper reports.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable

from ..models.walkthrough import WorkedExampleStep, WorkedExampleValue, WorkedExampleWidget


def _n(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in {"-0", ""} else text


def _vec(values: list[float]) -> str:
    return "[" + ", ".join(_n(v) for v in values) + "]"


def _compact(latex: str) -> str:
    return re.sub(r"\s+", "", latex.replace("$", "")).lower()


def _softmax() -> WorkedExampleWidget:
    z = [2.0, 1.0, 0.1]
    exps = [math.exp(v) for v in z]
    total = sum(exps)
    out = [v / total for v in exps]
    return WorkedExampleWidget(
        family="softmax",
        generic_latex=r"\mathrm{softmax}(z)_i = \frac{e^{z_i}}{\sum_j e^{z_j}}",
        inputs=[WorkedExampleValue(name="z", value=_vec(z))],
        steps=[
            WorkedExampleStep(label="Exponentiate each score", expression="e^z", result=_vec(exps)),
            WorkedExampleStep(label="Add them up", expression="sum of e^z", result=_n(total)),
            WorkedExampleStep(label="Divide each by the sum", expression="e^z / sum", result=_vec(out)),
            WorkedExampleStep(label="Check: the results add to 1", expression="sum of results", result=_n(sum(out))),
        ],
    )


def _sigmoid() -> WorkedExampleWidget:
    x = 1.5
    e = math.exp(-x)
    return WorkedExampleWidget(
        family="sigmoid",
        generic_latex=r"\sigma(x) = \frac{1}{1 + e^{-x}}",
        inputs=[WorkedExampleValue(name="x", value=_n(x))],
        steps=[
            WorkedExampleStep(label="Compute e to the minus x", expression="e^(-1.5)", result=_n(e)),
            WorkedExampleStep(label="Add 1", expression="1 + e^(-x)", result=_n(1 + e)),
            WorkedExampleStep(label="Take the reciprocal", expression="1 / (1 + e^(-x))", result=_n(1 / (1 + e))),
        ],
    )


def _relu() -> WorkedExampleWidget:
    xs = [-2.0, 0.5, 3.0]
    return WorkedExampleWidget(
        family="ReLU",
        generic_latex=r"\max(0, x)",
        inputs=[WorkedExampleValue(name="x", value=_vec(xs))],
        steps=[
            WorkedExampleStep(label=f"Compare {_n(v)} with 0", expression=f"max(0, {_n(v)})", result=_n(max(0.0, v)))
            for v in xs
        ],
    )


def _cross_entropy() -> WorkedExampleWidget:
    y = [0.0, 1.0, 0.0]
    p = [0.2, 0.7, 0.1]
    terms = [-yi * math.log(pi) for yi, pi in zip(y, p)]
    return WorkedExampleWidget(
        family="cross-entropy",
        generic_latex=r"L = -\sum_i y_i \log p_i",
        inputs=[WorkedExampleValue(name="y (true)", value=_vec(y)), WorkedExampleValue(name="p (predicted)", value=_vec(p))],
        steps=[
            WorkedExampleStep(label="Take the log of each prediction", expression="log p", result=_vec([math.log(v) for v in p])),
            WorkedExampleStep(label="Multiply by the true label and negate", expression="-y * log p", result=_vec(terms)),
            WorkedExampleStep(label="Add them up", expression="sum", result=_n(sum(terms))),
        ],
    )


def _mse() -> WorkedExampleWidget:
    y = [3.0, -0.5, 2.0]
    yhat = [2.5, 0.0, 2.0]
    diffs = [a - b for a, b in zip(y, yhat)]
    sq = [d * d for d in diffs]
    return WorkedExampleWidget(
        family="mean squared error",
        generic_latex=r"\frac{1}{n}\sum_i (y_i - \hat{y}_i)^2",
        inputs=[WorkedExampleValue(name="y", value=_vec(y)), WorkedExampleValue(name="y-hat", value=_vec(yhat))],
        steps=[
            WorkedExampleStep(label="Subtract prediction from truth", expression="y - y-hat", result=_vec(diffs)),
            WorkedExampleStep(label="Square each difference", expression="(y - y-hat)^2", result=_vec(sq)),
            WorkedExampleStep(label="Average them", expression=f"sum / {len(sq)}", result=_n(sum(sq) / len(sq))),
        ],
    )


def _layer_norm() -> WorkedExampleWidget:
    x = [1.0, 2.0, 3.0, 4.0]
    eps = 1e-5
    mu = sum(x) / len(x)
    var = sum((v - mu) ** 2 for v in x) / len(x)
    out = [(v - mu) / math.sqrt(var + eps) for v in x]
    return WorkedExampleWidget(
        family="layer normalization",
        generic_latex=r"\hat{x}_i = \frac{x_i - \mu}{\sqrt{\sigma^2 + \epsilon}}",
        inputs=[WorkedExampleValue(name="x", value=_vec(x)), WorkedExampleValue(name="epsilon", value="0.00001")],
        steps=[
            WorkedExampleStep(label="Mean", expression="sum(x) / 4", result=_n(mu)),
            WorkedExampleStep(label="Variance", expression="mean of (x - mean)^2", result=_n(var)),
            WorkedExampleStep(label="Normalize each value", expression="(x - mean) / sqrt(var + epsilon)", result=_vec(out)),
        ],
    )


def _gradient_step() -> WorkedExampleWidget:
    theta, lr, grad = 0.8, 0.1, 0.5
    return WorkedExampleWidget(
        family="gradient descent update",
        generic_latex=r"\theta \leftarrow \theta - \eta \nabla L(\theta)",
        inputs=[
            WorkedExampleValue(name="theta", value=_n(theta)),
            WorkedExampleValue(name="learning rate", value=_n(lr)),
            WorkedExampleValue(name="gradient", value=_n(grad)),
        ],
        steps=[
            WorkedExampleStep(label="Scale the gradient by the learning rate", expression="0.1 * 0.5", result=_n(lr * grad)),
            WorkedExampleStep(label="Subtract from the parameter", expression="0.8 - 0.05", result=_n(theta - lr * grad)),
        ],
    )


def _cosine() -> WorkedExampleWidget:
    a, b = [1.0, 2.0, 3.0], [2.0, 0.0, 1.0]
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return WorkedExampleWidget(
        family="cosine similarity",
        generic_latex=r"\cos(a, b) = \frac{a \cdot b}{\|a\| \, \|b\|}",
        inputs=[WorkedExampleValue(name="a", value=_vec(a)), WorkedExampleValue(name="b", value=_vec(b))],
        steps=[
            WorkedExampleStep(label="Dot product", expression="a . b", result=_n(dot)),
            WorkedExampleStep(label="Length of each vector", expression="|a|, |b|", result=f"{_n(na)}, {_n(nb)}"),
            WorkedExampleStep(label="Divide", expression="dot / (|a| * |b|)", result=_n(dot / (na * nb))),
        ],
    )


# (family detector over the whitespace-free, lower-cased LaTeX, builder). First match wins.
_FAMILIES: list[tuple[Callable[[str], bool], Callable[[], WorkedExampleWidget]]] = [
    (lambda f: "softmax" in f and not ("qk" in f or ("q" in f and "k" in f and "sqrt" in f)), _softmax),
    (lambda f: "layernorm" in f or ("\\mu" in f and "\\sigma" in f and "\\frac" in f and "-\\mu" in f), _layer_norm),
    (lambda f: "\\cos" in f or ("\\cdot" in f and "\\|" in f and "\\frac" in f), _cosine),
    (lambda f: re.search(r"-\\sum.*\\log", f) is not None, _cross_entropy),
    (lambda f: re.search(r"\\frac\{1\}\{[nm]\}\\sum", f) is not None and "^2" in f and "-" in f, _mse),
    (lambda f: "\\nabla" in f and "-" in f and any(r in f for r in ("\\eta", "\\alpha", "\\lambda")), _gradient_step),
    (lambda f: ("\\sigma(" in f and "\\mu" not in f) or "sigmoid" in f or "1+e^{-" in f, _sigmoid),
    (lambda f: re.search(r"\\max[\(\{\\]0,", f) is not None or "relu" in f, _relu),
]


def worked_example_for(latex: str, *, equation_id: str | None = None, evidence_ids: list[str] | None = None) -> WorkedExampleWidget | None:
    """A worked example when the equation has the shape of a known formula, else None."""

    compact = _compact(latex)
    for detect, build in _FAMILIES:
        if detect(compact):
            return build().model_copy(update={"equation_id": equation_id, "evidence_ids": list(evidence_ids or [])})
    return None
