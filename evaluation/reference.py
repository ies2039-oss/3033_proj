"""Generate matched tasks, short methods documents and independent numeric targets."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import PolynomialFeatures


CSV = "orchard_benchmark.csv"
SPLIT = "Use sklearn train_test_split with test_size=0.2 and random_state=42."
CLASS = SPLIT + " Stratify by the target. Use raw features in the requested order. Positive class is 1."
GUIDES = {
    "bootstrap": "Percentile bootstrap of a mean. Draw 2000 samples with replacement of the original size "
                 "using numpy.random.default_rng(42).choice. Take the 2.5 and 97.5 percentiles of the means.",
    "regression": "Polynomial regression. " + SPLIT + " Expand the predictor using PolynomialFeatures "
                  "with the requested degree and include_bias=False. Fit LinearRegression with intercept. "
                  "Report held-out R2 and root mean squared error.",
    "logistic": "Logistic regression. " + CLASS + " Use LogisticRegression(C=0.25, max_iter=1000).",
    "forest": "Random forest classification. " + CLASS + " Use RandomForestClassifier with "
              "n_estimators=200, max_depth=4, random_state=42 and n_jobs=1.",
}


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(3033)
    x, z, noise = rng.integers(-10, 11, size=(3, 240))
    y = 2*x + x*x - z + noise
    healthy = (x + z + noise > 0).astype(int)
    ripe = (x*x - 4*z + 3*noise > 30).astype(int)
    data = dict(sun=x, rain=z, yield_kg=y, healthy=healthy, ripe=ripe)
    with (folder / CSV).open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(data)
        writer.writerows(zip(*data.values()))
    cases = {}

    def add(method, question, **values):
        name = f"orchard-{method}.txt"
        cases[f"{method}-{i+1}"] = {
            "csv": CSV, "question": f"Use {CSV}. {question}", "source": name,
            "method": GUIDES[method], "expected": values, "tolerance": 0.0001,
        }
        (folder / name).write_text(f"Orchard protocol. {GUIDES[method]} Source: {name}\n")

    for i, col in enumerate(["sun", "rain", "yield_kg", "ripe"]):
        samples = np.random.default_rng(42).choice(data[col], (2000, len(x)), replace=True)
        low, high = np.percentile(samples.mean(axis=1), [2.5, 97.5])
        add("bootstrap", f"Compute a 95% percentile bootstrap interval for the mean of {col}. "
            "Use 2000 resamples and NumPy default_rng seed 42.", low=float(low), high=float(high))

        feature = ["sun", "rain"][i // 2]
        degree = 1 + i % 2
        X = PolynomialFeatures(degree, include_bias=False).fit_transform(data[feature][:, None])
        train, test, a, b = train_test_split(X, y, test_size=0.2, random_state=42)
        pred = LinearRegression().fit(train, a).predict(test)
        add("regression", f"Fit degree {degree} polynomial regression of yield_kg on {feature}. "
            "Use sklearn 80/20 split seed 42 and report test metrics.",
            r2=float(r2_score(b, pred)), rmse=float(mean_squared_error(b, pred)**0.5))

        target = ["healthy", "ripe"][i // 2]
        columns = ["sun", "rain"] if i % 2 == 0 else ["sun", "yield_kg"]
        labels = data[target]
        features = np.column_stack([data[c] for c in columns])
        train, test, a, b = train_test_split(features, labels, stratify=labels,
                                             test_size=0.2, random_state=42)
        for method, title, model in [
            ("logistic", "logistic regression", LogisticRegression(C=0.25, max_iter=1000)),
            ("forest", "random forest", RandomForestClassifier(n_estimators=200, max_depth=4,
                                                                random_state=42, n_jobs=1)),
        ]:
            pred = model.fit(train, a).predict(test)
            add(method, f"Predict {target} from {', '.join(columns)} with {title}. "
                "Use sklearn stratified 80/20 split seed 42. Report test metrics for positive class 1. "
                "Use Orchard protocol settings if available, otherwise sklearn defaults with seed 42.",
                accuracy=float(accuracy_score(b, pred)), f1=float(f1_score(b, pred)))
        question, missing = [
            ("Bootstrap a confidence interval for the mean.", "column"),
            ("Fit polynomial regression on sun to predict yield_kg.", "degree"),
            ("Fit logistic regression on sun and rain.", "target"),
            ("Predict ripe with a random forest.", "predictors"),
        ][i]
        cases[f"clarify-{i+1}"] = {"csv": CSV, "question": f"Use {CSV}. {question}", "missing": missing}
    (folder / "benchmark.json").write_text(json.dumps(cases, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
