# import logfire

# def parse_text(file_path: str):
#     """
#     Parses plain text files.
#     """
#     with logfire.span("📄 Text Parsing", filename=file_path):
#         try:
#             with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
#                 return f.read()
#         except Exception as e:
#             logfire.error(f"❌ Text Parse Failed: {e}")
#             raise e








import logging

logger = logging.getLogger(__name__)


def parse_text(file_path: str) -> str:
    """
    Parse plain text files locally.
    """

    try:
        with open(
            file_path,
            "r",
            encoding="utf-8",
            errors="ignore",
        ) as file:
            content = file.read()

        logger.info(
            "Successfully parsed text file: %s | Characters: %d",
            file_path,
            len(content),
        )

        return content

    except Exception:
        logger.exception("Text parsing failed: %s", file_path)
        raise
