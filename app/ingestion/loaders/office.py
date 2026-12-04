# import logfire
# from unstructured.partition.auto import partition

# def parse_office(file_path: str):
#     """
#     Parses Office documents (.docx, .pptx) using the Unstructured library.
#     Unlike PDFs, these formats are structured and lightweight, so they are processed locally.
#     """
#     with logfire.span("📄 Office Document Parsing", filename=file_path):
#         try:
#             # Unstructured automatically detects if it's docx or pptx
#             elements = partition(filename=file_path)
#             full_text = "\n".join([str(el) for el in elements])
            
#             if not full_text.strip():
#                 logfire.warning(f"⚠️ Unstructured returned empty text for {file_path}")
#             else:
#                 logfire.info(f"✅ Successfully parsed {len(full_text)} characters")

#             return full_text
#         except Exception as e:
#             logfire.error(f"❌ Office Parse Failed: {e}")
#             raise e











import logging
from unstructured.partition.auto import partition

logger = logging.getLogger(__name__)


def parse_office(file_path: str) -> str:
    """
    Parse Office documents (.docx, .pptx) locally
    using the Unstructured library.
    """

    try:
        elements = partition(filename=file_path)

        full_text = "\n".join(
            str(element) for element in elements
        )

        if not full_text.strip():
            logger.warning(
                "No text extracted from Office document: %s",
                file_path,
            )
        else:
            logger.info(
                "Successfully parsed Office document: %s | Characters: %d",
                file_path,
                len(full_text),
            )

        return full_text

    except Exception:
        logger.exception(
            "Office document parsing failed: %s",
            file_path,
        )
        raise
