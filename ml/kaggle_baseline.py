"""Evaluate a binary English text classifier using Kaggle dataset version 1."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline

FILES = {"legitimate": "English_NonScam.txt", "fraud": "English_Scam.txt"}
LABELS = list(FILES)
SOURCE = "https://www.kaggle.com/datasets/teeconnie/scam-and-non-scam-call-conversation-dataset"
FOLDS = 5
SEED = 42
SIMILARITY = 0.60


def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def read_examples(archive_path):
    records = {}
    raw_counts = Counter()
    with ZipFile(archive_path) as archive:
        for label, filename in FILES.items():
            content = archive.read(filename).decode("utf-8-sig")
            for block in re.split(r"\n\s*\n", content.strip()):
                if label == "fraud":
                    block = re.sub(r"^\s*\d+[.):]\s*", "", block, count=1)
                text = normalize(block)
                if not text:
                    continue
                raw_counts[label] += 1
                if text in records and records[text] != label:
                    raise ValueError("A normalized example appears with conflicting labels.")
                records[text] = label
    return list(records), list(records.values()), raw_counts


def group_variants(texts):
    # The grouping corpus only identifies which examples must stay together.
    # The classifier fits a separate vectorizer inside each training fold.
    features = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2).fit_transform(texts)
    scores = (features @ features.T).tocoo()
    parents = list(range(len(texts)))

    def root(index):
        while index != parents[index]:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for i, j, similarity in zip(scores.row, scores.col, scores.data):
        if i < j and similarity >= SIMILARITY:
            parents[root(j)] = root(i)
    return np.array([root(i) for i in range(len(texts))])


def evaluate(archive_path):
    texts, labels, raw_counts = read_examples(archive_path)
    groups = group_variants(texts)
    texts = np.array(texts)
    labels = np.array(labels)
    predicted = np.empty_like(labels)
    splitter = StratifiedGroupKFold(n_splits=FOLDS, shuffle=True, random_state=SEED)
    split_metrics = []
    for train, test in splitter.split(texts, labels, groups):
        if set(labels[train]) != set(LABELS) or set(labels[test]) != set(LABELS):
            raise ValueError("Each fold must include both classes in training and evaluation.")
        model = make_pipeline(
            TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
            LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED),
        )
        model.fit(texts[train], labels[train])
        predicted[test] = model.predict(texts[test])
        split_metrics.append({
            "train": len(train),
            "test": len(test),
            "macro_f1": round(f1_score(labels[test], predicted[test], average="macro"), 4),
        })

    group_sizes = Counter(groups)
    report = classification_report(labels, predicted, labels=LABELS, output_dict=True, zero_division=0)
    return {
        "source": SOURCE,
        "dataset_version": 1,
        "archive_sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
        "language": "en",
        "scikit_learn": sklearn.__version__,
        "raw_counts": dict(raw_counts),
        "unique_counts": dict(Counter(labels.tolist())),
        "grouping": {
            "character_ngram_cosine_threshold": SIMILARITY,
            "groups": len(group_sizes),
            "largest_group": max(group_sizes.values()),
        },
        "evaluation": {
            "method": "StratifiedGroupKFold out-of-fold",
            "seed": SEED,
            "fold_metrics": split_metrics,
            "confusion_matrix_label_order": LABELS,
            "confusion_matrix": confusion_matrix(labels, predicted, labels=LABELS).tolist(),
            "metrics": report,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Path to the original Kaggle ZIP file")
    parser.add_argument("--output", type=Path, help="Write only aggregate metrics as JSON")
    args = parser.parse_args()
    result = json.dumps(evaluate(args.archive), indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result, end="")
