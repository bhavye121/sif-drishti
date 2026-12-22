"""Turn report text into sentence embeddings using the local all-MiniLM-L6-v2 copy.

An embedding is a list of 384 numbers that captures what a sentence MEANS, so two reports
with different words but the same meaning end up with similar numbers.
Loads only from models/ (never the internet). Run `python -m engine.download_embedder` first.
"""
import os

from engine.download_embedder import MODEL_DIR

_model = None


def load():
    global _model
    if _model is None:
        if not os.path.isdir(MODEL_DIR):
            raise SystemExit(f"Embedding model not found in {MODEL_DIR}. Run: python -m engine.download_embedder")
        os.environ["HF_HUB_OFFLINE"] = "1"   # never touch the internet at run time
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(MODEL_DIR, device="cpu")
    return _model


def embed(texts):
    """Return a (number of texts x 384) array. Same text always gives the same numbers."""
    return load().encode(list(texts), batch_size=32, show_progress_bar=False, normalize_embeddings=True)
