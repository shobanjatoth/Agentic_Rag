# """
# Ingestion service — dual-mode:
#   CLI mode  : python -m app.ingestion.processor DATA/ [--wipe]
#               Reads local files, uploads to RAW bucket, then processes.
#   Cloud mode: uvicorn app.ingestion.processor:app --port 8080
#               Receives Eventarc webhook (GCS object.finalized), downloads file
#               from GCS, and processes WITHOUT re-uploading to RAW bucket.

# Loop-proofing (critical for Eventarc):
#   The Eventarc trigger watches the RAW bucket. The service MUST NOT write back
#   to the RAW bucket in cloud mode — that would re-trigger the event infinitely.
#   Bucket isolation: RAW bucket → triggers ingestion → writes only to PROCESSED bucket.
# """

# import os
# import sys
# import uuid
# import json
# import tempfile
# import logfire
# import vertexai

# from typing import List
# from fastapi import FastAPI, Request, BackgroundTasks
# from google.cloud import storage
# from qdrant_client import QdrantClient
# from qdrant_client.http import models

# from app.config import settings
# from app.services.retrieval.embedding import embed_texts
# from app.ingestion.loaders.pdf import parse_pdf
# from app.ingestion.loaders.html import parse_html
# from app.ingestion.loaders.text import parse_text
# from app.ingestion.chunking.splitter import chunk_text

# logfire.configure(service_name="enterprise-ingestion-service")

# vertexai.init(project=settings.PROJECT_ID, location=settings.LOCATION)

# storage_client = storage.Client(project=settings.PROJECT_ID)

# qdrant_client = QdrantClient(
#     url=settings.QDRANT_URL,
#     api_key=settings.QDRANT_API_KEY,
# )

# # ── FastAPI app (used in Cloud Run / Eventarc webhook mode) ──────────────────

# app = FastAPI(title="RAG Ingestion Service")


# @app.get("/")
# def health():
#     return {"status": "ok", "service": "RAG Ingestion", "mode": "cloud"}


# @app.post("/ingest")
# async def ingest_webhook(request: Request, background_tasks: BackgroundTasks):
#     """
#     Eventarc endpoint — receives GCS object.finalized events.
#     Downloads the file from GCS (already in RAW bucket) and processes it
#     WITHOUT uploading back to RAW (that would cause an infinite event loop).
#     """
#     body = await request.json()

#     # Eventarc delivers the GCS object metadata directly in the request body.
#     # Handle both direct payload and wrapped {"data": {...}} format.
#     data = body.get("data", body)
#     bucket_name = data.get("bucket")
#     object_name = data.get("name")   # e.g. "true/my_document.pdf"

#     if not bucket_name or not object_name:
#         logfire.warning("⚠️ Webhook received invalid payload", body=str(body)[:200])
#         return {"status": "error", "message": "Missing bucket or name in payload"}

#     # Infer source_type from the GCS path prefix (e.g. "true/doc.pdf" → "true")
#     parts = object_name.split("/")
#     source_type = parts[0] if len(parts) > 1 else "general"
#     filename    = parts[-1]

#     logfire.info(f"📥 Webhook received: gs://{bucket_name}/{object_name}")

#     # Process in background — return 200 immediately so Eventarc doesn't retry
#     background_tasks.add_task(_process_from_gcs, bucket_name, object_name, filename, source_type)

#     return {"status": "accepted", "file": object_name}


# # ── Core processing functions ────────────────────────────────────────────────

# def upload_to_gcs(data, bucket_name: str, destination_blob_name: str, is_json: bool = False):
#     with logfire.span("☁️ GCS Upload", bucket=bucket_name, blob=destination_blob_name):
#         try:
#             bucket = storage_client.bucket(bucket_name)
#             blob   = bucket.blob(destination_blob_name)
#             if is_json:
#                 blob.upload_from_string(json.dumps(data), content_type="application/json")
#             else:
#                 blob.upload_from_filename(data)
#             logfire.info(f"✅ Uploaded to {bucket_name}/{destination_blob_name}")
#         except Exception as e:
#             logfire.error(f"❌ GCS Upload Failed: {e}")
#             raise


# def _ensure_collection():
#     if not qdrant_client.collection_exists(settings.QDRANT_COLLECTION):
#         qdrant_client.create_collection(
#             collection_name=settings.QDRANT_COLLECTION,
#             vectors_config=models.VectorParams(size=768, distance=models.Distance.COSINE),
#         )
#         logfire.info(f"🆕 Created Qdrant collection '{settings.QDRANT_COLLECTION}'")


# def process_file(file_path: str, filename: str, source_type: str, skip_raw_upload: bool = False):
#     """
#     Orchestrates parse → chunk → embed → index for a single file.

#     skip_raw_upload=True  : Cloud/webhook mode — file is already in RAW bucket.
#                             Skipping re-upload prevents the Eventarc feedback loop.
#     skip_raw_upload=False : CLI mode — upload the local file to RAW bucket first.
#     """
#     with logfire.span("🚀 Processing File", file=filename, source=source_type,
#                       cloud_mode=skip_raw_upload):
#         try:
#             _ensure_collection()

#             # Step 1: Upload RAW file to GCS (CLI mode only)
#             raw_gcs_path = f"{source_type}/{filename}"
#             if not skip_raw_upload:
#                 upload_to_gcs(file_path, settings.RAW_BUCKET, raw_gcs_path)
#             else:
#                 logfire.info(f"⏩ Skipping RAW upload (cloud mode) — file already at gs://{settings.RAW_BUCKET}/{raw_gcs_path}")

#             # Step 2: Extract text
#             ext = filename.lower().split(".")[-1]
#             if ext == "pdf":
#                 full_text = parse_pdf(file_path)
#             elif ext in ("html", "htm"):
#                 full_text = parse_html(file_path)
#             elif ext == "txt":
#                 full_text = parse_text(file_path)
#             elif ext in ("docx", "pptx"):
#                 from app.ingestion.loaders.office import parse_office
#                 full_text = parse_office(file_path)
#             else:
#                 logfire.warning(f"⏩ Skipping unsupported file type: {filename}")
#                 return

#             if not full_text or not full_text.strip():
#                 logfire.warning(f"⚠️ No text extracted from {filename}")
#                 return

#             # Step 3: Chunk
#             chunks = chunk_text(full_text)
#             if not chunks:
#                 return

#             # Step 4: Upload PROCESSED metadata to GCS (PROCESSED bucket — safe, no loop risk)
#             processed_data     = {"filename": filename, "chunks": chunks, "source_type": source_type}
#             processed_gcs_path = f"{source_type}/{filename}.json"
#             upload_to_gcs(processed_data, settings.PROCESSED_BUCKET, processed_gcs_path, is_json=True)

#             # Step 5: Embed and index in Qdrant
#             with logfire.span("🧠 Vectorizing & Indexing"):
#                 embeddings = embed_texts(chunks)
#                 points = [
#                     models.PointStruct(
#                         id=str(uuid.uuid4()),
#                         vector=vector,
#                         payload={
#                             "text": chunk,
#                             "source": filename,
#                             "source_type": source_type,
#                             "raw_gcs_path": f"gs://{settings.RAW_BUCKET}/{raw_gcs_path}",
#                         },
#                     )
#                     for chunk, vector in zip(chunks, embeddings)
#                 ]
#                 qdrant_client.upsert(
#                     collection_name=settings.QDRANT_COLLECTION,
#                     points=points,
#                 )
#                 logfire.info(f"✨ Indexed {len(points)} points to Qdrant from '{filename}'")

#         except Exception as e:
#             logfire.error(f"💥 Failed to process {filename}: {e}")


# def _process_from_gcs(bucket_name: str, object_name: str, filename: str, source_type: str):
#     """
#     Cloud/webhook helper: downloads file from GCS to a temp path, then processes it.
#     skip_raw_upload=True ensures we never write back to the RAW bucket.
#     """
#     with logfire.span("☁️ Cloud Mode: Download & Process", file=object_name):
#         try:
#             ext = filename.lower().split(".")[-1]
#             with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tmp:
#                 tmp_path = tmp.name

#             bucket = storage_client.bucket(bucket_name)
#             blob   = bucket.blob(object_name)
#             blob.download_to_filename(tmp_path)
#             logfire.info(f"⬇️ Downloaded gs://{bucket_name}/{object_name} → {tmp_path}")

#             process_file(tmp_path, filename, source_type, skip_raw_upload=True)

#         except Exception as e:
#             logfire.error(f"❌ Cloud processing failed for {object_name}: {e}")
#         finally:
#             try:
#                 os.unlink(tmp_path)
#             except Exception:
#                 pass


# # ── CLI mode ─────────────────────────────────────────────────────────────────

# def run_universal_ingestion(base_dir: str, explicit_source_type: str = None, wipe: bool = False):
#     """
#     CLI entry point — scans a local directory, uploads files to RAW bucket, then processes.
#     """
#     with logfire.span("🌍 Universal Ingestion Started", base_directory=base_dir):
#         if wipe:
#             with logfire.span("🧹 Wiping Collection"):
#                 if qdrant_client.collection_exists(settings.QDRANT_COLLECTION):
#                     qdrant_client.delete_collection(settings.QDRANT_COLLECTION)
#                     logfire.info(f"🗑️ Collection '{settings.QDRANT_COLLECTION}' deleted")

#         _ensure_collection()

#         subdirs = [d for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))]

#         if not subdirs:
#             if explicit_source_type:
#                 source_type = explicit_source_type
#             else:
#                 base_name   = os.path.basename(os.path.normpath(base_dir)).lower()
#                 source_type = "true" if "true" in base_name else "noisy" if "noisy" in base_name else "general"
#             logfire.info(f"📂 No subdirectories — processing {base_dir} as '{source_type}'")
#             _process_directory(base_dir, source_type)
#         else:
#             for subdir in subdirs:
#                 source_type = "true" if "true" in subdir.lower() else "noisy" if "noisy" in subdir.lower() else subdir
#                 _process_directory(os.path.join(base_dir, subdir), source_type)


# def _process_directory(dir_path: str, source_type: str):
#     with logfire.span("📁 Scanning Directory", path=dir_path, source=source_type):
#         files = [f for f in os.listdir(dir_path) if os.path.isfile(os.path.join(dir_path, f))]
#         logfire.info(f"🔍 Found {len(files)} files")
#         for filename in files:
#             process_file(os.path.join(dir_path, filename), filename, source_type, skip_raw_upload=False)


# if __name__ == "__main__":
#     wipe_requested = "--wipe" in sys.argv
#     clean_args     = [a for a in sys.argv if a != "--wipe"]
#     target_dir     = clean_args[1] if len(clean_args) > 1 else "DATA"
#     explicit_type  = clean_args[2] if len(clean_args) > 2 else None

#     if not os.path.exists(target_dir):
#         print(f"Error: Path {target_dir} does not exist.")
#         sys.exit(1)

#     run_universal_ingestion(target_dir, explicit_source_type=explicit_type, wipe=wipe_requested)
#     logfire.info("🏁 Universal Ingestion Job Completed")

















import os
import sys
import json
import uuid
import shutil
import logging
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, HTTPException
from qdrant_client import QdrantClient
from qdrant_client.http import models

from app.config import settings
from app.services.retrieval.embedding import embed_texts
from app.ingestion.loaders.pdf import parse_pdf
from app.ingestion.loaders.html import parse_html
from app.ingestion.loaders.text import parse_text
from app.ingestion.chunking.splitter import chunk_text


# --------------------------------------------------
# LOGGING
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)

logger = logging.getLogger(__name__)


# --------------------------------------------------
# STORAGE DIRECTORIES
# --------------------------------------------------

STORAGE_DIR = Path(settings.LOCAL_STORAGE_DIR)

RAW_DIR = STORAGE_DIR / "raw"
PROCESSED_DIR = STORAGE_DIR / "processed"

RAW_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------
# QDRANT CLOUD CLIENT
# --------------------------------------------------

qdrant_client = QdrantClient(
    url=settings.QDRANT_URL,
    api_key=settings.QDRANT_API_KEY,
)


# --------------------------------------------------
# FASTAPI APPLICATION
# --------------------------------------------------

app = FastAPI(title="Enterprise RAG Ingestion Service")


@app.get("/")
def health():
    return {
        "status": "ok",
        "service": "Enterprise RAG Ingestion",
        "mode": "local-storage",
    }


# --------------------------------------------------
# COLLECTION MANAGEMENT
# --------------------------------------------------

def ensure_collection():
    collection_name = settings.QDRANT_COLLECTION

    if not qdrant_client.collection_exists(collection_name):
        qdrant_client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=settings.COHERE_EMBEDDING_DIMENSION,
                distance=models.Distance.COSINE,
            ),
        )

        logger.info("Created Qdrant collection: %s", collection_name)


# --------------------------------------------------
# DOCUMENT PARSING
# --------------------------------------------------

def extract_text(file_path: str, filename: str) -> str:
    extension = Path(filename).suffix.lower()

    if extension == ".pdf":
        return parse_pdf(file_path)

    if extension in (".html", ".htm"):
        return parse_html(file_path)

    if extension == ".txt":
        return parse_text(file_path)

    if extension in (".docx", ".pptx"):
        from app.ingestion.loaders.office import parse_office
        return parse_office(file_path)

    raise ValueError(f"Unsupported file type: {extension}")


# --------------------------------------------------
# LOCAL STORAGE
# --------------------------------------------------

def save_raw_file(
    file_path: str,
    filename: str,
    source_type: str,
) -> Path:
    source_dir = RAW_DIR / source_type
    source_dir.mkdir(parents=True, exist_ok=True)

    destination = source_dir / filename

    if Path(file_path).resolve() != destination.resolve():
        shutil.copy2(file_path, destination)

    return destination


def save_processed_metadata(
    filename: str,
    source_type: str,
    chunks: list[str],
) -> Path:
    processed_dir = PROCESSED_DIR / source_type
    processed_dir.mkdir(parents=True, exist_ok=True)

    output_path = processed_dir / f"{filename}.json"

    metadata = {
        "filename": filename,
        "source_type": source_type,
        "chunks": chunks,
        "chunk_count": len(chunks),
    }

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)

    return output_path


# --------------------------------------------------
# CORE INGESTION PIPELINE
# --------------------------------------------------

def process_file(
    file_path: str,
    filename: str,
    source_type: str = "general",
    skip_raw_copy: bool = False,
):
    """
    Document ingestion pipeline:

    1. Save original document locally.
    2. Extract document text.
    3. Split text into chunks.
    4. Save processed metadata locally.
    5. Generate Cohere embeddings.
    6. Index vectors in Qdrant Cloud.
    """

    logger.info("Starting ingestion: %s", filename)

    try:
        ensure_collection()

        # Step 1: Save original document
        if skip_raw_copy:
            raw_path = Path(file_path)
        else:
            raw_path = save_raw_file(
                file_path,
                filename,
                source_type,
            )

        # Step 2: Extract text
        full_text = extract_text(str(raw_path), filename)

        if not full_text or not full_text.strip():
            logger.warning("No text extracted from %s", filename)
            return

        # Step 3: Chunk document
        chunks = chunk_text(full_text)

        if not chunks:
            logger.warning("No chunks generated for %s", filename)
            return

        logger.info("Generated %d chunks", len(chunks))

        # Step 4: Save processed metadata
        processed_path = save_processed_metadata(
            filename,
            source_type,
            chunks,
        )

        # Step 5: Generate Cohere embeddings
        embeddings = embed_texts(chunks)

        if len(embeddings) != len(chunks):
            raise ValueError(
                "Embedding count does not match the number of chunks."
            )

        # Validate vector dimensions
        expected_dimension = settings.COHERE_EMBEDDING_DIMENSION

        for vector in embeddings:
            if len(vector) != expected_dimension:
                raise ValueError(
                    f"Expected {expected_dimension} dimensions, "
                    f"received {len(vector)}."
                )

        # Step 6: Prepare Qdrant points
        points = []

        for index, (chunk, vector) in enumerate(zip(chunks, embeddings)):
            points.append(
                models.PointStruct(
                    id=str(uuid.uuid4()),
                    vector=vector,
                    payload={
                        "text": chunk,
                        "source": filename,
                        "source_type": source_type,
                        "chunk_index": index,
                        "processed_path": str(processed_path),
                    },
                )
            )

        # Step 7: Index in Qdrant Cloud
        qdrant_client.upsert(
            collection_name=settings.QDRANT_COLLECTION,
            points=points,
            wait=True,
        )

        logger.info(
            "Successfully indexed %d chunks from %s",
            len(points),
            filename,
        )

    except Exception:
        logger.exception("Ingestion failed for %s", filename)
        raise


# --------------------------------------------------
# FASTAPI DOCUMENT UPLOAD
# --------------------------------------------------

@app.post("/ingest")
async def ingest_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    source_type: str = Form("general"),
):
    filename = Path(file.filename or "").name

    if not filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    allowed_extensions = {
        ".pdf", ".txt", ".html", ".htm", ".docx", ".pptx"
    }

    if Path(filename).suffix.lower() not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Unsupported document format",
        )

    safe_source = Path(source_type).name or "general"

    upload_dir = RAW_DIR / safe_source
    upload_dir.mkdir(parents=True, exist_ok=True)

    destination = upload_dir / filename

    try:
        with open(destination, "wb") as output:
            shutil.copyfileobj(file.file, output)

        background_tasks.add_task(
            process_file,
            str(destination),
            filename,
            safe_source,
            True,
        )

        return {
            "status": "accepted",
            "filename": filename,
            "source_type": safe_source,
        }

    except Exception as exc:
        logger.exception("Document upload failed")
        raise HTTPException(
            status_code=500,
            detail="Document upload failed",
        ) from exc

    finally:
        await file.close()


# --------------------------------------------------
# CLI INGESTION
# --------------------------------------------------

def run_universal_ingestion(
    base_dir: str,
    explicit_source_type: str = None,
    wipe: bool = False,
):
    base_path = Path(base_dir)

    if not base_path.exists() or not base_path.is_dir():
        raise ValueError(f"Directory does not exist: {base_dir}")

    if wipe:
        logger.warning(
            "Deleting Qdrant collection: %s",
            settings.QDRANT_COLLECTION,
        )

        if qdrant_client.collection_exists(settings.QDRANT_COLLECTION):
            qdrant_client.delete_collection(
                settings.QDRANT_COLLECTION
            )

    ensure_collection()

    subdirs = [
        directory
        for directory in base_path.iterdir()
        if directory.is_dir()
    ]

    if not subdirs:
        if explicit_source_type:
            source_type = explicit_source_type
        else:
            base_name = base_path.name.lower()

            source_type = (
                "true" if "true" in base_name
                else "noisy" if "noisy" in base_name
                else "general"
            )

        process_directory(base_path, source_type)

    else:
        for directory in subdirs:
            name = directory.name.lower()

            source_type = (
                "true" if "true" in name
                else "noisy" if "noisy" in name
                else directory.name
            )

            process_directory(directory, source_type)


def process_directory(
    directory: Path,
    source_type: str,
):
    files = [
        path for path in directory.iterdir()
        if path.is_file()
    ]

    logger.info(
        "Found %d files in %s",
        len(files),
        directory,
    )

    for file_path in files:
        try:
            process_file(
                str(file_path),
                file_path.name,
                source_type,
            )
        except Exception:
            logger.exception(
                "Skipping failed file: %s",
                file_path.name,
            )


# --------------------------------------------------
# MAIN
# --------------------------------------------------

if __name__ == "__main__":
    wipe_requested = "--wipe" in sys.argv

    clean_args = [
        arg for arg in sys.argv
        if arg != "--wipe"
    ]

    target_dir = clean_args[1] if len(clean_args) > 1 else "DATA"

    explicit_type = (
        clean_args[2]
        if len(clean_args) > 2
        else None
    )

    if not os.path.exists(target_dir):
        print(f"Error: Path {target_dir} does not exist.")
        sys.exit(1)

    run_universal_ingestion(
        target_dir,
        explicit_source_type=explicit_type,
        wipe=wipe_requested,
    )

    logger.info("Ingestion job completed")

