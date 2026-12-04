# from bs4 import BeautifulSoup 
# import logfire

# def parse_html(file_path: str):
#     """
#     Parses HTML content using BeautifulSoup.
#     Cleans scripts, styles, and extracts readable text for RAG.
#     """
#     with logfire.span("📄 HTML Parsing", filename=file_path):
#         try:
#             with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
#                 content = f.read()
            
#             soup = BeautifulSoup(content, "html.parser")
            
#             # 1. Remove Junk (Scripts, Styles, Metadata)
#             for script in soup(["script", "style", "meta", "noscript"]):
#                 script.decompose()
                
#             # 2. Extract Text
#             text = soup.get_text(separator="\n")
            
#             # 3. Clean Whitespace (Collapse multiple newlines)
#             lines = (line.strip() for line in text.splitlines())
#             chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
#             text_clean = '\n'.join(chunk for chunk in chunks if chunk)
            
#             return text_clean
#         except Exception as e:
#             logfire.error(f"❌ HTML Parse Failed: {e}")
#             raise e




# from typing import List
# import logfire

# def chunk_text(text: str, chunk_size: int = 1500) -> List[str]:
#     """
#     Simple semantic-ish chunker that splits by paragraphs.
#     Ensures chunks do not exceed the specified size.
#     """
#     with logfire.span("✂️ Text Chunking", text_length=len(text)):
#         if not text.strip(): 
#             return []
            
#         paragraphs = text.split("\n\n")
#         chunks = []
#         current_chunk = ""
        
#         for p in paragraphs:
#             if len(current_chunk) + len(p) < chunk_size:
#                 current_chunk += p + "\n\n"
#             else:
#                 if current_chunk.strip():
#                     chunks.append(current_chunk.strip())
#                 current_chunk = p + "\n\n"
        
#         if current_chunk.strip():
#             chunks.append(current_chunk.strip())
            
#         valid_chunks = [c for c in chunks if c.strip()]
#         logfire.info(f"✅ Generated {len(valid_chunks)} chunks")
#         return valid_chunks





import logging
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def parse_html(file_path: str) -> str:
    """Extract clean text from an HTML file."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as file:
            html_content = file.read()

        soup = BeautifulSoup(html_content, "html.parser")

        for element in soup([
            "script", "style", "meta", "noscript", "head"
        ]):
            element.decompose()

        text = soup.get_text(separator=" ", strip=True)
        text = " ".join(text.split())

        logger.info("HTML parsing completed: %s", file_path)

        return text

    except Exception:
        logger.exception("HTML parsing failed: %s", file_path)
        raise
