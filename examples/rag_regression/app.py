"""Two versions of the Tidewater help assistant, for comparing retrievers.

v1 ranks articles by how many question words appear in the title.
v2 ranks by BM25 over title and body.
Both answer with the best-matching sentence of the top article and cite it.
"""

import math
import re
from collections import Counter
from typing import Any

from examples.rag_regression.corpus import ARTICLES

TOP_K = 3
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "my",
        "of",
        "on",
        "or",
        "the",
        "to",
        "what",
        "when",
        "where",
        "which",
        "with",
        "you",
        "your",
    ]
)


def words(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOPWORDS]


def title_overlap(question: str) -> list[tuple[str, float]]:
    query = set(words(question))
    scores = [(doc_id, float(len(query & set(words(title))))) for doc_id, (title, _) in ARTICLES.items()]
    return sorted(scores, key=lambda pair: -pair[1])


def bm25(question: str, k1: float = 1.5, b: float = 0.75) -> list[tuple[str, float]]:
    documents = {doc_id: words(f"{title} {body}") for doc_id, (title, body) in ARTICLES.items()}
    average = sum(len(tokens) for tokens in documents.values()) / len(documents)
    frequency = Counter(word for tokens in documents.values() for word in set(tokens))
    scores = []
    for doc_id, tokens in documents.items():
        counts = Counter(tokens)
        score = 0.0
        for word in set(words(question)):
            if word not in counts:
                continue
            idf = math.log(1 + (len(documents) - frequency[word] + 0.5) / (frequency[word] + 0.5))
            tf = counts[word]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(tokens) / average))
        scores.append((doc_id, score))
    return sorted(scores, key=lambda pair: -pair[1])


def best_sentence(question: str, doc_id: str) -> str:
    sentences = re.split(r"(?<=\.)\s+", ARTICLES[doc_id][1])
    query = set(words(question))
    return max(sentences, key=lambda sentence: len(query & set(words(sentence))))


def respond(question: str, ranking: list[tuple[str, float]]) -> dict[str, Any]:
    top = [(doc_id, score) for doc_id, score in ranking[:TOP_K] if score > 0]
    retrieved = [{"document_id": d, "score": round(s, 4), "text": ARTICLES[d][1]} for d, s in top]
    if not top:
        return {"answer": "I could not find this in the help centre.", "retrieved": [], "citations": []}
    doc_id = top[0][0]
    return {"answer": f"{best_sentence(question, doc_id)} [{doc_id}]", "retrieved": retrieved, "citations": [doc_id]}


def answer_v1(case_input: dict[str, Any]) -> dict[str, Any]:
    return respond(case_input["question"], title_overlap(case_input["question"]))


def answer_v2(case_input: dict[str, Any]) -> dict[str, Any]:
    return respond(case_input["question"], bm25(case_input["question"]))
