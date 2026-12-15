"""Document-level retrieval metrics for ranked distinct filenames."""


def ranking(gold, ranked, k):
    hits = [i for i, name in enumerate(ranked[:k], 1) if name in gold]
    return {
        f"precision@{k}": len(hits) / k,
        f"recall@{k}": len(hits) / len(gold),
        f"hit@{k}": int(bool(hits)),
        f"mrr@{k}": 1 / hits[0] if hits else 0.0,
    }
