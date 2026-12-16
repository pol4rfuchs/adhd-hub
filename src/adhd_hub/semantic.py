"""Optional, network-free word vector hints for explicit overlap searches."""

import logging
import math
from array import array
from functools import lru_cache
from itertools import islice
from pathlib import Path

from adhd_hub.overlap import tokenize


@lru_cache(maxsize=1)
def _load(path: Path):
    """Read a bounded prefix of a text word2vec file, never executable models."""
    vectors = {}
    try:
        with path.open(encoding="utf-8") as source:
            count, width = map(int, next(source).split())
            if not (1 <= width <= 512 and count > 0):
                raise ValueError("Invalid vocabulary size")
            for line in islice(source, min(count, 50000)):
                word, *values = line.split()
                if len(values) != width:
                    raise ValueError("Unexpected vector dimension")
                vector = array("f", map(float, values))
                norm = math.hypot(*vector)
                if math.isfinite(norm) and norm:
                    vectors[word.casefold()] = array("f", (v / norm for v in vector))
    except (OSError, StopIteration, ValueError, OverflowError):
        logging.getLogger(__name__).warning("Cannot read overlap vectors. Using lexical matches.")
        return {}
    return vectors


def semantic_scores(path, query, threads):
    if not path:
        return {}
    vectors = _load(path)
    if not vectors:
        return {}

    def centroid(text):
        words = tokenize(text)
        known = [vectors[word] for word in sorted(words) if word in vectors]
        if len(known) < 2 or len(known) * 2 < len(words):
            return ()
        total = [sum(column) for column in zip(*known, strict=True)]
        length = math.hypot(*total)
        return tuple(v / length for v in total) if length else ()

    target = centroid(query)
    if not target:
        return {}
    scores = {}
    for thread in threads:
        candidate = centroid(thread.goal or thread.summary)
        if candidate:
            score = math.sumprod(target, candidate)
            if score >= 0.8:
                scores[thread.id] = score
    return scores
