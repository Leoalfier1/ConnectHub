from __future__ import annotations

from eval.stats import bootstrap_accuracy_delta, mcnemar_exact


def test_mcnemar_exact_basic():
    a = [1, 1, 0, 0, 1]
    b = [1, 0, 1, 0, 0]
    result = mcnemar_exact(a, b)
    assert result["n"] == 5
    assert result["b_sarec_only_correct"] == 2
    assert result["c_other_only_correct"] == 1
    assert 0.0 <= result["p_value"] <= 1.0


def test_bootstrap_is_deterministic():
    a = [1, 0, 1, 1, 0, 1, 0, 1]
    b = [1, 1, 0, 1, 0, 0, 0, 1]
    r1 = bootstrap_accuracy_delta(a, b, samples=1000, seed=20261122)
    r2 = bootstrap_accuracy_delta(a, b, samples=1000, seed=20261122)
    assert r1 == r2
    assert r1["samples"] == 1000
    assert r1["seed"] == 20261122
    assert r1["n"] == 8
