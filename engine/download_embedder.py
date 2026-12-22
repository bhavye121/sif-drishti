"""Download the sentence-embedding model once, so the demo works without internet.

  python -m engine.download_embedder

Needs internet ONCE. It saves all-MiniLM-L6-v2 (about 91 MB) to models/all-MiniLM-L6-v2/.
The models/ folder is not in Git: every laptop runs this once (or copies the folder by USB).
"""
import os

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIR = os.path.join("models", "all-MiniLM-L6-v2")


def main():
    if os.path.isdir(MODEL_DIR) and os.listdir(MODEL_DIR):
        print(f"Already downloaded: {MODEL_DIR}")
        return
    from sentence_transformers import SentenceTransformer
    print(f"Downloading {MODEL_NAME} (about 91 MB, needs internet)...")
    SentenceTransformer(MODEL_NAME, device="cpu").save(MODEL_DIR)
    print(f"Saved to {MODEL_DIR}. From now on it loads from this folder with no internet.")


if __name__ == "__main__":
    main()
