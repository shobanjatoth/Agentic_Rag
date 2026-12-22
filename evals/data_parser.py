# """
# Parses true_data (all files) and noisy_data (pptx/docx/txt only) into tagged chunks.
# Uses python-docx and python-pptx directly — bypasses unstructured to avoid segfaults.
# Reuses parse_text, parse_html, and chunk_text from the main app.
# """

# import os
# import sys
# import logging

# logger = logging.getLogger(__name__)
# from fastapi import logger

# sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# import docx as python_docx
# from pptx import Presentation

# from app.ingestion.loaders.text import parse_text
# from app.ingestion.loaders.html import parse_html
# from app.ingestion.chunking.splitter import chunk_text

# TRUE_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "true_data")
# NOISY_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "noisy_data")
# NOISY_ALLOWED_EXTS = {".pptx", ".docx", ".txt"}


# def _parse_docx(file_path: str) -> str:
#     doc = python_docx.Document(file_path)
#     return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


# def _parse_pptx(file_path: str) -> str:
#     prs = Presentation(file_path)
#     texts = []
#     for slide in prs.slides:
#         for shape in slide.shapes:
#             if hasattr(shape, "text") and shape.text.strip():
#                 texts.append(shape.text.strip())
#     return "\n".join(texts)


# def parse_file(file_path: str) -> str:
#     ext = os.path.splitext(file_path)[1].lower()
#     try:
#         if ext == ".docx":
#             return _parse_docx(file_path)
#         elif ext == ".pptx":
#             return _parse_pptx(file_path)
#         elif ext in (".txt", ".md"):
#             return parse_text(file_path)
#         elif ext in (".html", ".htm"):
#             return parse_html(file_path)
#     except Exception:
#         logger.exception("Failed to parse file: %s", file_path)
#         return ""   
    


# def load_all_chunks() -> list[dict]:
#     """
#     Returns all chunks tagged with source filename and whether they are noise.
#     Used by the eval pipeline to understand what context the RAG system draws from.
#     """
#     results = []

#     for fname in sorted(os.listdir(TRUE_DATA_DIR)):
#         fpath = os.path.join(TRUE_DATA_DIR, fname)
#         if not os.path.isfile(fpath):
#             continue
#         text = parse_file(fpath)
#         if text:
#             for chunk in chunk_text(text):
#                 results.append({"text": chunk, "source": fname, "is_noise": False})

#     for fname in sorted(os.listdir(NOISY_DATA_DIR)):
#         ext = os.path.splitext(fname)[1].lower()
#         if ext not in NOISY_ALLOWED_EXTS:
#             continue
#         fpath = os.path.join(NOISY_DATA_DIR, fname)
#         if not os.path.isfile(fpath):
#             continue
#         text = parse_file(fpath)
#         if text:
#             for chunk in chunk_text(text):
#                 results.append({"text": chunk, "source": fname, "is_noise": True})

#     return results

































# """
# Parses true_data (all files) and noisy_data (pptx/docx/txt only) into tagged chunks.
# Uses python-docx and python-pptx directly — bypasses unstructured to avoid segfaults.
# Reuses parse_text, parse_html, and chunk_text from the main app.
# """

# import logging
# import os
# import sys
# from pathlib import Path
# from typing import Any, Dict, List

# PROJECT_ROOT = Path(__file__).resolve().parent.parent
# if str(PROJECT_ROOT) not in sys.path:
#     sys.path.insert(0, str(PROJECT_ROOT))

# import docx as python_docx
# from pptx import Presentation

# from app.ingestion.chunking.splitter import chunk_text
# from app.ingestion.loaders.html import parse_html
# from app.ingestion.loaders.text import parse_text

# logger = logging.getLogger(__name__)

# TRUE_DATA_DIR = PROJECT_ROOT / "data" / "true_data"
# NOISY_DATA_DIR = PROJECT_ROOT / "data" / "noisy_data"
# NOISY_ALLOWED_EXTS = {".pptx", ".docx", ".txt"}


# def _parse_docx(file_path: Path) -> str:
#     doc = python_docx.Document(str(file_path))
#     parts: List[str] = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]

#     for table in doc.tables:
#         for row in table.rows:
#             cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
#             if cells:
#                 parts.append(" | ".join(cells))

#     return "\n".join(parts)


# def _parse_pptx(file_path: Path) -> str:
#     prs = Presentation(str(file_path))
#     texts: List[str] = []

#     for slide in prs.slides:
#         for shape in slide.shapes:
#             if getattr(shape, "has_text_frame", False) and shape.text_frame:
#                 text = shape.text_frame.text.strip()
#                 if text:
#                     texts.append(text)
#             elif hasattr(shape, "text") and isinstance(shape.text, str) and shape.text.strip():
#                 texts.append(shape.text.strip())

#             if getattr(shape, "has_table", False) and shape.table:
#                 for row in shape.table.rows:
#                     cells = [
#                         cell.text.strip()
#                         for cell in row.cells
#                         if cell.text and cell.text.strip()
#                     ]
#                     if cells:
#                         texts.append(" | ".join(cells))

#     return "\n".join(texts)


# def parse_file(file_path: str | Path) -> str:
#     path = Path(file_path)
#     ext = path.suffix.lower()

#     try:
#         if ext == ".docx":
#             return _parse_docx(path)
#         if ext == ".pptx":
#             return _parse_pptx(path)
#         if ext in {".txt", ".md"}:
#             return parse_text(str(path))
#         if ext in {".html", ".htm"}:
#             return parse_html(str(path))

#         logger.debug("Unsupported file extension '%s' for %s; skipping.", ext, path)
#         return ""
#     except Exception:
#         logger.exception("Failed to parse file: %s", path)
#         return ""


# def _collect_dir_chunks(directory: Path, is_noise: bool, allowed_exts: set[str] | None = None) -> List[Dict[str, Any]]:
#     if not directory.exists() or not directory.is_dir():
#         logger.warning("Data directory does not exist, skipping: %s", directory)
#         return []

#     collected: List[Dict[str, Any]] = []
#     for entry in sorted(directory.iterdir(), key=lambda p: p.name):
#         if not entry.is_file():
#             continue
#         if allowed_exts is not None and entry.suffix.lower() not in allowed_exts:
#             continue

#         text = parse_file(entry)
#         if not text or not text.strip():
#             continue

#         for chunk in chunk_text(text):
#             collected.append({
#                 "text": chunk,
#                 "source": entry.name,
#                 "is_noise": is_noise,
#             })

#     return collected


# def load_all_chunks() -> List[Dict[str, Any]]:
#     """
#     Return all chunks tagged with source filename and whether they are noise.
#     Used by the eval pipeline to understand what context the RAG system draws from.
#     """
#     results: List[Dict[str, Any]] = []
#     results.extend(_collect_dir_chunks(TRUE_DATA_DIR, is_noise=False, allowed_exts=None))
#     results.extend(_collect_dir_chunks(NOISY_DATA_DIR, is_noise=True, allowed_exts=NOISY_ALLOWED_EXTS))
#     return results