"""Travel-guide retrieval (RAG): guide sections are vectorised with TF-IDF and searched with a FAISS index."""

from functools import lru_cache
from pathlib import Path

import faiss
from sklearn.feature_extraction.text import TfidfVectorizer

GUIDES = Path(__file__).resolve().parent.parent / "data" / "guides"


def _chunks() -> list[dict]:
    """Split every guide into one chunk per '## ' section."""
    chunks = []
    for path in sorted(GUIDES.glob("*.md")):
        title, *sections = path.read_text(encoding="utf-8").split("\n## ")
        destination = title.removeprefix("# ").strip()
        for section in sections:
            heading, _, body = section.partition("\n")
            chunks.append({"destination": destination, "section": heading.strip(), "text": body.strip()})
    return chunks


@lru_cache(maxsize=1)
def _index():
    chunks = _chunks()
    texts = [f"{c['destination']} {c['section']} {c['text']}" for c in chunks]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True).fit(
        texts
    )  # character n-grams also match plurals and typos
    vectors = vectorizer.transform(texts).toarray().astype("float32")
    faiss.normalize_L2(vectors)  # inner product of unit vectors = cosine similarity
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    return vectorizer, index, chunks


def destinations() -> list[str]:
    return sorted({c["destination"] for c in _index()[2]})


def search(query: str, k: int = 4, destination: str | None = None) -> list[dict]:
    """Top-k guide sections for the query. With a destination, only that destination's sections are returned."""
    vectorizer, index, chunks = _index()
    q = vectorizer.transform([query]).toarray().astype("float32")
    if not q.any():
        return []
    faiss.normalize_L2(q)
    scores, ids = index.search(q, len(chunks))
    hits = []
    for score, i in zip(scores[0], ids[0]):
        c = chunks[i]
        if (
            destination
            and c["destination"].lower() not in destination.lower()
            and destination.lower() not in c["destination"].lower()
        ):
            continue
        if score >= 0.1:  # below this the match is noise
            hits.append({**c, "score": round(float(score), 3)})
    return hits[:k]


def guide_text(destination: str) -> str | None:
    name = destination.strip().lower()
    if not name.isalpha():  # blocks path tricks like "../.env"
        return None
    path = GUIDES / f"{name}.md"
    return path.read_text(encoding="utf-8") if path.is_file() else None
