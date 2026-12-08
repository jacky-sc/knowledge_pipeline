import re
import json
from pathlib import Path
from typing import Optional

def slugify(text: str) -> str:
    """Return a filesystem-safe slug.

    Lowercases, strips non-alphanumerics, hyphenates whitespace and
    truncates to 60 characters.
    """
    if not text:
        return "untitled"
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", "", text).strip()
    cleaned = re.sub(r"\s+", "-", cleaned).lower()
    return cleaned[:60].rstrip("-") or "untitled"

def normalize_text(text: Optional[str]) -> str:
    """Clean up whitespace and normalize the text for the .md file."""
    if not text:
        return ""
    text = re.sub(r"\n{3,}", "\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()

def extract_code_blocks(text: str) -> tuple[str, list[dict]]:
    """Extract fenced code blocks from text. Returns cleaned text and block metadata."""
    blocks = []

    def replacer(match):
        info = match.group(1).strip()
        body = match.group(2)
        lang = info.split()[0] if info else None
        # Preserve the leading newline before the first line of code
        blocks.append({"lang": lang, "content": "\n" + body})
        return "[code block]"

    # The closing fence must sit at the start of its own line, so a literal
    # ``` inside the code body (e.g. x = "```") cannot terminate the block.
    cleaned = re.sub(
        r"```([^\n]*)\n(.*?)^```[ \t]*$",
        replacer,
        text,
        flags=re.DOTALL | re.MULTILINE,
    )
    return cleaned, blocks

def atomic_write(path: Path, content: str) -> None:
    """Write to a temp file and rename to ensure atomic output."""
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(content, encoding="utf-8")
    temp_path.replace(path)

def yaml_quote(value) -> str:
    """Quote a value so it is safe to embed as a YAML double-quoted scalar.

    JSON string syntax is a valid subset of YAML flow scalars, so this
    prevents frontmatter breakage from titles containing ':', '#',
    newlines, or leading YAML indicator characters.
    """
    return json.dumps(str(value), ensure_ascii=False)

