"""Conservative historical duel-performance model.

The training target is each player's aggregated duel wins/losses from public
Ancient Arena match pages. It estimates relative strength, not a physics-perfect
simulation of a specific 1v1. The model is disabled unless validation gates pass.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import math
import re

import numpy as np


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).casefold()).strip("_")


def sample_tokens(sample: dict) -> set[str]:
    tokens: set[str] = set()
    hero = sample.get("hero_name")
    if hero:
        tokens.add(f"hero:{_slug(hero)}")
    ability_names = sorted({_slug(x) for x in sample.get("abilities", []) if x and _slug(x)})
    item_names = set()
    for item in sample.get("items", []):
        if not item:
            continue
        name = _slug(item)
        if not name.startswith(("item_", "modifier_", "neutral_")):
            name = f"item_{name}"
        item_names.add(name)
    for ability in ability_names:
        tokens.add(f"ability:{ability}")
    item_names = sorted(item_names)
    for item in item_names:
        tokens.add(f"item:{item}")

    # Learn frequent ability-ability and ability-item interactions rather than
    # assuming that every effect is independent. Rare combinations are removed
    # later by the minimum-frequency feature filter.
    for i, left in enumerate(ability_names):
        for right in ability_names[i + 1:]:
            tokens.add(f"synergy:ability_pair:{left}+{right}")
        for item in item_names:
            tokens.add(f"synergy:ability_item:{left}+{item}")
    return tokens


def _sigmoid(values):
    values = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-values))


def _weighted_auc(probabilities, wins, losses) -> float:
    rows = sorted((float(p), float(w), float(l)) for p, w, l in zip(probabilities, wins, losses)
                  if w > 0 or l > 0)
    total_pos = sum(w for _, w, _ in rows)
    total_neg = sum(l for _, _, l in rows)
    if total_pos <= 0 or total_neg <= 0:
        return 0.5
    concordant = 0.0
    cumulative_negative = 0.0
    index = 0
    while index < len(rows):
        score = rows[index][0]
        group_positive = 0.0
        group_negative = 0.0
        while index < len(rows) and rows[index][0] == score:
            group_positive += rows[index][1]
            group_negative += rows[index][2]
            index += 1
        concordant += group_positive * (cumulative_negative + 0.5 * group_negative)
        cumulative_negative += group_negative
    return concordant / (total_pos * total_neg)


@dataclass
class DuelPrediction:
    probability_a: float
    probability_b: float
    score_a: float
    score_b: float
    coverage_a: float
    coverage_b: float
    confidence: float
    model_quality: str
    note: str
    factors_a: list[str]
    factors_b: list[str]


class HistoricalDuelModel:
    def __init__(self, data: dict):
        self.data = data
        self.feature_names = list(data.get("feature_names", []))
        self.weights = np.asarray(data.get("weights", []), dtype=np.float64)
        self.intercept = float(data.get("intercept", 0.0))
        self.rating_mean = float(data.get("rating_mean", 0.0))
        self.rating_std = max(1.0, float(data.get("rating_std", 1.0)))
        self.wave_mean = float(data.get("wave_mean", 0.0))
        self.wave_std = max(1.0, float(data.get("wave_std", 1.0)))
        self.metrics = data.get("metrics", {})
        self.ready = bool(data.get("ready", False)) and len(self.weights) == len(self.feature_names)
        self.index = {name: i for i, name in enumerate(self.feature_names)}

    @classmethod
    def load(cls, path: str | Path) -> "HistoricalDuelModel | None":
        path = Path(path)
        if not path.exists():
            return None
        try:
            return cls(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            return None

    def score_player(self, player: dict) -> tuple[float, float, list[str]]:
        tokens = sample_tokens(player)
        matched = [token for token in tokens if token in self.index]
        coverage = len(matched) / max(1, len(tokens))
        vector = np.zeros(len(self.feature_names), dtype=np.float64)
        for token in matched:
            vector[self.index[token]] = 1.0
        if "numeric:rating" in self.index:
            rating = float(player.get("rating") or self.rating_mean)
            vector[self.index["numeric:rating"]] = (rating - self.rating_mean) / self.rating_std
        if "numeric:wave" in self.index:
            wave = float(player.get("wave") or self.wave_mean)
            vector[self.index["numeric:wave"]] = (wave - self.wave_mean) / self.wave_std
        if "numeric:ability_count" in self.index:
            vector[self.index["numeric:ability_count"]] = float(player.get("ability_count", len(player.get("abilities", [])))) / 7.0
        if "numeric:item_count" in self.index:
            vector[self.index["numeric:item_count"]] = float(player.get("item_count", len(player.get("items", [])))) / 9.0
        contributions = []
        for i, value in enumerate(vector):
            if value == 0:
                continue
            contribution = float(value * self.weights[i])
            if abs(contribution) < 0.015:
                continue
            name = self.feature_names[i]
            if name.startswith("ability:"):
                label = "способность " + name.split(":", 1)[1]
            elif name.startswith("item:"):
                label = "предмет " + name.split(":", 1)[1].removeprefix("item_")
            elif name.startswith("hero:"):
                label = "герой " + name.split(":", 1)[1]
            elif name.startswith("synergy:"):
                label = "связка " + name.split(":", 2)[-1].replace("+", " + ").replace("_", " ")
            elif name == "numeric:rating":
                label = "рейтинг"
            elif name == "numeric:ability_count":
                label = "число способностей"
            elif name == "numeric:item_count":
                label = "число предметов"
            else:
                label = name
            contributions.append((contribution, label))
        contributions.sort(key=lambda x: abs(x[0]), reverse=True)
        factors = [f"{label} ({value:+.2f})" for value, label in contributions[:4]]
        return float(self.intercept + vector @ self.weights), coverage, factors

    def predict(self, player_a: dict, player_b: dict) -> DuelPrediction | None:
        if not self.ready:
            return None
        score_a, coverage_a, factors_a = self.score_player(player_a)
        score_b, coverage_b, factors_b = self.score_player(player_b)
        # Bradley–Terry comparison of the two predicted duel-strength logits.
        probability_a = float(_sigmoid(np.asarray([(score_a - score_b)]))[0])
        probability_b = 1.0 - probability_a
        auc = float(self.metrics.get("test_auc", 0.5))
        samples = int(self.metrics.get("samples", 0))
        coverage = min(coverage_a, coverage_b)
        build_lift = float(self.metrics.get("build_lift", 0.0))
        build_signal = max(0.0, min(1.0, (build_lift + 0.02) / 0.05))
        confidence = min(1.0, samples / 500.0) * max(0.0, min(1.0, (auc - 0.5) / 0.18)) * coverage * build_signal
        quality = "experimental" if auc < 0.64 or samples < 700 else "usable"
        note = "Оценка по историческим результатам дуэлей и распознанным билдам; это не симуляция боя."
        if coverage < 0.45:
            note += " Мало распознанных признаков билда — вероятность особенно ненадёжна."
        return DuelPrediction(probability_a, probability_b, score_a, score_b, coverage_a, coverage_b, confidence, quality, note, factors_a, factors_b)


def load_jsonl(path: str | Path) -> list[dict]:
    rows = []
    path = Path(path)
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            if int(row.get("duel_wins", 0)) + int(row.get("duel_losses", 0)) > 0:
                rows.append(row)
        except Exception:
            continue
    return rows


def train_model(samples: list[dict], min_feature_count: int = 5, max_features: int = 500) -> dict:
    if not samples:
        return {"ready": False, "reason": "no_duel_samples", "metrics": {"samples": 0, "duels": 0}}

    matches = sorted({str(x.get("match_id", "")) for x in samples})
    rng = np.random.default_rng(42)
    rng.shuffle(matches)
    test_count = max(1, int(round(len(matches) * 0.2))) if len(matches) > 1 else 0
    test_matches = set(matches[:test_count])
    train = [x for x in samples if str(x.get("match_id", "")) not in test_matches]
    test = [x for x in samples if str(x.get("match_id", "")) in test_matches]
    if not train:
        train, test = samples, samples

    token_counts: dict[str, int] = {}
    for row in train:
        for token in sample_tokens(row):
            token_counts[token] = token_counts.get(token, 0) + 1
    tokens = [k for k, count in sorted(token_counts.items(), key=lambda x: (-x[1], x[0])) if count >= min_feature_count][:max_features]
    feature_names = ["numeric:rating", "numeric:wave", "numeric:ability_count", "numeric:item_count"] + tokens
    index = {name: i for i, name in enumerate(feature_names)}

    rating_values = [float(x.get("rating") or 0) for x in train if x.get("rating") is not None]
    wave_values = [float(x.get("wave") or 0) for x in train if x.get("wave") is not None]
    rating_mean = float(np.mean(rating_values)) if rating_values else 0.0
    rating_std = float(np.std(rating_values)) if rating_values else 1.0
    wave_mean = float(np.mean(wave_values)) if wave_values else 0.0
    wave_std = float(np.std(wave_values)) if wave_values else 1.0
    rating_std = max(1.0, rating_std)
    wave_std = max(1.0, wave_std)

    def matrix(rows):
        X = np.zeros((len(rows), len(feature_names)), dtype=np.float64)
        wins = np.zeros(len(rows), dtype=np.float64)
        losses = np.zeros(len(rows), dtype=np.float64)
        for i, row in enumerate(rows):
            rating = float(row.get("rating") or rating_mean)
            wave = float(row.get("wave") or wave_mean)
            X[i, index["numeric:rating"]] = (rating - rating_mean) / rating_std
            X[i, index["numeric:wave"]] = (wave - wave_mean) / wave_std
            X[i, index["numeric:ability_count"]] = len(row.get("ability_ids", [])) / 7.0
            X[i, index["numeric:item_count"]] = len(row.get("items", [])) / 9.0
            for token in sample_tokens(row):
                j = index.get(token)
                if j is not None:
                    X[i, j] = 1.0
            wins[i] = max(0, int(row.get("duel_wins", 0)))
            losses[i] = max(0, int(row.get("duel_losses", 0)))
        return X, wins, losses

    X_train, wins_train, losses_train = matrix(train)
    X_test, wins_test, losses_test = matrix(test)
    totals = wins_train + losses_train
    if float(totals.sum()) <= 0:
        return {"ready": False, "reason": "no_duel_outcomes", "metrics": {"samples": len(samples), "duels": 0}}

    learning_rate = 0.15
    regularization = 0.035

    def fit_logistic(X, wins, losses):
        model_weights = np.zeros(X.shape[1], dtype=np.float64)
        model_intercept = 0.0
        row_totals = wins + losses
        denom_fit = max(1.0, float(row_totals.sum()))
        for _ in range(1600):
            logits = model_intercept + X @ model_weights
            probabilities = _sigmoid(logits)
            residual = row_totals * probabilities - wins
            grad = (X.T @ residual) / denom_fit + regularization * model_weights
            grad_intercept = float(residual.sum() / denom_fit)
            model_weights -= learning_rate * grad
            model_intercept -= learning_rate * grad_intercept
        return model_weights, model_intercept

    weights, intercept = fit_logistic(X_train, wins_train, losses_train)
    baseline_weights, baseline_intercept = fit_logistic(X_train[:, :4], wins_train, losses_train)

    test_totals = wins_test + losses_test
    if len(test) == 0 or float(test_totals.sum()) <= 0:
        X_eval, w_eval, l_eval = X_train, wins_train, losses_train
    else:
        X_eval, w_eval, l_eval = X_test, wins_test, losses_test
    n_eval = w_eval + l_eval
    pred = _sigmoid(intercept + X_eval @ weights)
    baseline_pred = _sigmoid(baseline_intercept + X_eval[:, :4] @ baseline_weights)
    safe_p = np.clip(pred, 1e-8, 1 - 1e-8)
    denom_eval = max(1.0, float(n_eval.sum()))
    logloss = float(-np.sum(w_eval * np.log(safe_p) + l_eval * np.log(1 - safe_p)) / denom_eval)
    brier = float(np.sum(n_eval * (pred - (w_eval / np.maximum(1, n_eval))) ** 2) / denom_eval)
    auc = _weighted_auc(pred, w_eval, l_eval)
    baseline_auc = _weighted_auc(baseline_pred, w_eval, l_eval)
    build_lift = auc - baseline_auc
    duel_count = int(sum(int(x.get("duel_wins", 0)) + int(x.get("duel_losses", 0)) for x in samples))
    metrics = {
        "samples": len(samples),
        "train_samples": len(train),
        "test_samples": len(test),
        "duels": duel_count,
        "test_auc": auc,
        "numeric_baseline_auc": baseline_auc,
        "build_lift": build_lift,
        "test_logloss": logloss,
        "test_brier": brier,
        "features": len(feature_names),
        "matches": len(matches),
        "test_matches": len(test_matches),
    }
    ready = len(samples) >= 150 and duel_count >= 300 and len(matches) >= 20 and len(test) >= 30 and auc >= 0.60 and brier <= 0.24 and build_lift >= -0.01
    return {
        "model_version": 1,
        "ready": ready,
        "reason": None if ready else "validation_gate_not_met",
        "feature_names": feature_names,
        "weights": [float(x) for x in weights],
        "intercept": float(intercept),
        "rating_mean": rating_mean,
        "rating_std": rating_std,
        "wave_mean": wave_mean,
        "wave_std": wave_std,
        "metrics": metrics,
        "target": "player_aggregated_duel_win_rate",
        "comparison": "Bradley-Terry relative logit difference",
        "warning": "Experimental population-based estimate; not a direct replay simulation.",
    }


def train_file(input_path: str | Path, output_path: str | Path) -> dict:
    samples = load_jsonl(input_path)
    model = train_model(samples)
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if model.get("ready"):
        target.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
        model["saved_path"] = str(target)
    else:
        # Never destroy a previously validated model because a later collection
        # was incomplete or failed validation.
        candidate = target.with_name(target.stem + "_candidate" + target.suffix)
        candidate.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
        model["saved_path"] = str(candidate)
        model["previous_valid_model_preserved"] = target.exists()
    return model
