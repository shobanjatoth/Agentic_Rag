# import io
# import logfire
# from pypdf import PdfReader, PdfWriter
# from google.cloud import documentai
# from app.config import settings

# client = documentai.DocumentProcessorServiceClient()
# MAX_PAGES_PER_REQUEST = 15

# def parse_pdf(file_path: str):
#     """
#     Parses PDF using Google Cloud Document AI.
#     Automatically splits large PDFs into 15-page chunks to bypass synchronous API limits.
#     """
#     with logfire.span("📄 Document AI Parsing", filename=file_path):
#         try:
#             reader = PdfReader(file_path)
#             total_pages = len(reader.pages)
#             logfire.info(f"Total pages: {total_pages}")

#             name = client.processor_path(
#                 settings.PROJECT_ID, 
#                 settings.GCP_DOC_AI_LOCATION, 
#                 settings.GCP_DOC_AI_PROCESSOR_ID
#             )

#             full_text = ""

#             # If small enough, process entirely
#             if total_pages <= MAX_PAGES_PER_REQUEST:
#                 with open(file_path, "rb") as f:
#                     image_content = f.read()
#                 full_text = process_document_chunk(image_content, name)
#             else:
#                 # Split into chunks of MAX_PAGES_PER_REQUEST
#                 logfire.info(f"PDF exceeds {MAX_PAGES_PER_REQUEST} pages. Splitting into chunks...")
                
#                 for i in range(0, total_pages, MAX_PAGES_PER_REQUEST):
#                     writer = PdfWriter()
#                     chunk_end = min(i + MAX_PAGES_PER_REQUEST, total_pages)
                    
#                     for page_num in range(i, chunk_end):
#                         writer.add_page(reader.pages[page_num])
                    
#                     # Write chunk to bytes
#                     with io.BytesIO() as bytes_stream:
#                         writer.write(bytes_stream)
#                         chunk_bytes = bytes_stream.getvalue()
                        
#                     with logfire.span(f"Processing pages {i+1} to {chunk_end}"):
#                         chunk_text = process_document_chunk(chunk_bytes, name)
#                         full_text += chunk_text + "\n"

#             if not full_text.strip():
#                 logfire.warning(f"⚠️ Document AI returned empty text for {file_path}")
#             else:
#                 logfire.info(f"✅ Document AI successfully parsed {len(full_text)} characters")

#             return full_text

#         except Exception as e:
#             logfire.error(f"❌ Document AI Parse Failed: {e}")
#             logfire.info("💡 Ensure the Processor ID is correct and the API is enabled.")
#             raise e


# def process_document_chunk(image_content: bytes, name: str) -> str:
#     """Helper function to send a specific byte chunk to Document AI"""
#     raw_document = documentai.RawDocument(
#         content=image_content, 
#         mime_type="application/pdf"
#     )

#     request = documentai.ProcessRequest(
#         name=name, 
#         raw_document=raw_document
#     )

#     result = client.process_document(request=request)
#     return result.document.text













import logging

from pypdf import PdfReader

logger = logging.getLogger(__name__)

# Process PDFs in batches to avoid loading the entire document
# into memory unnecessarily.
MAX_PAGES_PER_BATCH = 50


def parse_pdf(file_path: str) -> str:
    """
    Extract text from a PDF using pypdf.

    Supports large PDFs by processing pages in batches.
    No Google Cloud Document AI dependency.
    """

    try:
        reader = PdfReader(file_path)
        total_pages = len(reader.pages)

        logger.info(
            "Starting PDF extraction: %s | Pages: %d",
            file_path,
            total_pages,
        )

        full_text = []

        for start in range(0, total_pages, MAX_PAGES_PER_BATCH):
            end = min(start + MAX_PAGES_PER_BATCH, total_pages)

            batch_text = []

            for page_num in range(start, end):
                page = reader.pages[page_num]
                page_text = page.extract_text()

                if page_text and page_text.strip():
                    batch_text.append(page_text)

            full_text.extend(batch_text)

            logger.info(
                "Extracted pages %d to %d",
                start + 1,
                end,
            )

        extracted_text = "\n\n".join(full_text)

        if not extracted_text.strip():
            logger.warning(
                "No extractable text found in PDF: %s. "
                "The PDF may contain scanned images and require OCR.",
                file_path,
            )
        else:
            logger.info(
                "Successfully extracted %d characters from %s",
                len(extracted_text),
                file_path,
            )

        return extracted_text

    except Exception:
        logger.exception("PDF extraction failed: %s", file_path)
        raise















# import logging
# from pathlib import Path
# from typing import List

# from pypdf import PdfReader

# logger = logging.getLogger(__name__)

# # Process PDFs in batches to keep logging and memory usage predictable.
# MAX_PAGES_PER_BATCH = 50


# def parse_pdf(file_path: str) -> str:
#     """
#     Extract text from a PDF using pypdf.

#     Processes pages in batches without any Google Cloud Document AI dependency.
#     """
#     path = Path(file_path)
#     if not path.exists():
#         raise FileNotFoundError(f"PDF file not found: {file_path}")
#     if not path.is_file():
#         raise ValueError(f"Expected a file path, got directory or non-file: {file_path}")

#     try:
#         reader = PdfReader(str(path))
#         total_pages = len(reader.pages)

#         logger.info(
#             "Starting PDF extraction: %s | Pages: %d",
#             path,
#             total_pages,
#         )

#         if total_pages == 0:
#             logger.warning("PDF has 0 pages: %s", path)
#             return ""

#         full_text: List[str] = []

#         for start in range(0, total_pages, MAX_PAGES_PER_BATCH):
#             end = min(start + MAX_PAGES_PER_BATCH, total_pages)
#             batch_text: List[str] = []

#             for page_num in range(start, end):
#                 page = reader.pages[page_num]
#                 try:
#                     page_text = page.extract_text()
#                 except Exception:
#                     logger.warning(
#                         "Failed to extract text from page %d in %s; skipping page.",
#                         page_num + 1,
#                         path,
#                         exc_info=True,
#                     )
#                     continue

#                 if page_text and page_text.strip():
#                     batch_text.append(page_text.strip())

#             full_text.extend(batch_text)

#             logger.info(
#                 "Extracted pages %d to %d from %s",
#                 start + 1,
#                 end,
#                 path,
#             )

#         extracted_text = "\n\n".join(full_text)

#         if not extracted_text.strip():
#             logger.warning(
#                 "No extractable text found in PDF: %s. "
#                 "The PDF may contain scanned images and require OCR.",
#                 path,
#             )
#         else:
#             logger.info(
#                 "Successfully extracted %d characters from %s",
#                 len(extracted_text),
#                 path,
#             )

#         return extracted_text

#     except Exception:
#         logger.exception("PDF extraction failed: %s", path)
#         raise