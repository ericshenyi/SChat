import html
import io
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Optional

from chat_organizer import format_output

try:
    from PIL import Image
except Exception:  # pragma: no cover - optional dependency
    Image = None

try:
    import pytesseract
except Exception:  # pragma: no cover - optional dependency
    pytesseract = None


def esc(text: str) -> str:
    return html.escape(text or "")


def ocr_runtime_status() -> str:
    issues = []
    if Image is None:
        issues.append("Pillow not importable")
    if pytesseract is None:
        issues.append("pytesseract not importable")
    configured = configure_tesseract_path()
    if pytesseract is not None and not configured:
        issues.append("tesseract.exe path not auto-detected")
    if not issues:
        return f"OCR runtime: ready (Python: {sys.executable})"
    return f"OCR runtime: {'; '.join(issues)} (Python: {sys.executable})"


def configure_tesseract_path() -> Optional[str]:
    if pytesseract is None:
        return None
    conda_candidate = str(Path(sys.prefix) / "Library" / "bin" / "tesseract.exe")
    candidate_paths = [
        os.environ.get("TESSERACT_CMD", ""),
        conda_candidate,
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        str(Path.home() / r"AppData\Local\Programs\Tesseract-OCR\tesseract.exe"),
    ]
    for path in candidate_paths:
        if path and Path(path).exists():
            pytesseract.pytesseract.tesseract_cmd = path
            return path
    return None


def extract_text_from_image(image_bytes: bytes) -> tuple[Optional[str], Optional[str]]:
    if not image_bytes:
        return None, "No image data received."
    if Image is None or pytesseract is None:
        return None, "Missing Python OCR dependencies (Pillow or pytesseract)."
    configure_tesseract_path()
    try:
        img = Image.open(io.BytesIO(image_bytes))
        text = pytesseract.image_to_string(img)
        cleaned = text.strip()
        if not cleaned:
            return None, "OCR ran but found no readable text."
        return cleaned, None
    except Exception as exc:
        return None, str(exc)


def render_result(data: dict) -> str:
    summary = esc(data.get("one_sentence_summary", ""))
    decisions = data.get("key_decisions", []) or []
    actions = data.get("action_items", []) or []
    timeline = data.get("timeline", []) or []
    mind_map = data.get("mind_map", {}) or {}
    subtopics = mind_map.get("subtopics", {}) or {}

    decision_html = "".join(f"<li>{esc(item)}</li>" for item in decisions) or "<li>None mentioned.</li>"

    if actions:
        action_html = "".join(
            "<li>"
            f"{esc(item.get('person', 'Unknown'))} | "
            f"{esc(item.get('task', ''))} | "
            f"Deadline: {esc(item.get('deadline') or 'Not mentioned')}"
            "</li>"
            for item in actions
        )
    else:
        action_html = "<li>None mentioned.</li>"

    timeline_html = "".join(f"<li>{esc(item)}</li>" for item in timeline) or "<li>None available.</li>"

    mind_parts = [f"<li><strong>Main Topic:</strong> {esc(str(mind_map.get('main_topic', 'Unknown')))}</li>"]
    for name, points in subtopics.items():
        points = points or []
        points_html = "".join(f"<li>{esc(p)}</li>" for p in points) or "<li>None mentioned.</li>"
        mind_parts.append(f"<li><strong>{esc(str(name))}</strong><ul>{points_html}</ul></li>")
    mind_html = "".join(mind_parts)

    return f"""
<section class="result">
  <h2>Structured Result</h2>
  <h3>1. One-sentence summary</h3>
  <p>{summary}</p>

  <h3>2. Key Decisions</h3>
  <ul>{decision_html}</ul>

  <h3>3. Action Items</h3>
  <ul>{action_html}</ul>

  <h3>4. Timeline</h3>
  <ul>{timeline_html}</ul>

  <h3>5. Mind Map Structure</h3>
  <ul>{mind_html}</ul>
</section>
"""


def render_page(chat_text: str = "", result_html: str = "") -> bytes:
    status = esc(ocr_runtime_status())
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Chat Organizer Assistant</title>
  <style>
    body {{
      font-family: Arial, sans-serif;
      max-width: 900px;
      margin: 24px auto;
      padding: 0 12px;
      line-height: 1.4;
      color: #111;
    }}
    h1 {{ margin-bottom: 8px; }}
    .note {{ color: #555; margin-top: 0; }}
    .hint {{ color: #444; font-size: 13px; }}
    .status {{ color: #333; font-size: 12px; margin-top: 4px; }}
    textarea {{
      width: 100%;
      min-height: 260px;
      font-family: Consolas, monospace;
      font-size: 13px;
      padding: 10px;
      box-sizing: border-box;
    }}
    button {{
      margin-top: 10px;
      padding: 10px 14px;
      border: 1px solid #666;
      background: #f7f7f7;
      cursor: pointer;
    }}
    .result {{
      margin-top: 24px;
      padding: 14px;
      border: 1px solid #ddd;
      background: #fcfcfc;
    }}
    ul {{ margin-top: 8px; }}
    li {{ margin-bottom: 6px; }}
    .dropzone {{
      margin-top: 12px;
      border: 1px dashed #999;
      padding: 10px;
      background: #fafafa;
      font-size: 13px;
    }}
    .preview {{
      margin-top: 8px;
      max-width: 100%;
      border: 1px solid #ddd;
      display: none;
    }}
  </style>
</head>
<body>
  <h1>Chat Organizer Assistant</h1>
  <p class="note">Paste raw chat text or a chat screenshot (Ctrl+V), then organize it. <strong>Image upload enabled.</strong></p>
  <p class="status">{status}</p>
  <form method="post" action="/" enctype="multipart/form-data">
    <label for="chat"><strong>Raw chat log</strong></label><br />
    <textarea id="chat" name="chat" placeholder="Alice: ...&#10;Bob: ...">{esc(chat_text)}</textarea><br />
    <label for="chat_image"><strong>Chat screenshot (optional)</strong></label><br />
    <input id="chat_image" name="chat_image" type="file" accept="image/*" />
    <div class="dropzone">
      You can also click here and paste an image with Ctrl+V.
      <img id="image_preview" class="preview" alt="Pasted preview" />
    </div>
    <p class="hint">If both text and image are provided, typed text takes priority.</p>
    <button type="submit">Organize Chat</button>
  </form>
  {result_html}
  <script>
    (() => {{
      const fileInput = document.getElementById("chat_image");
      const dropzone = document.querySelector(".dropzone");
      const preview = document.getElementById("image_preview");
      const attachImageFile = (file) => {{
        if (!file) return false;
        const dt = new DataTransfer();
        dt.items.add(file);
        fileInput.files = dt.files;
        preview.src = URL.createObjectURL(file);
        preview.style.display = "block";
        return true;
      }};
      const handlePaste = (event) => {{
        const items = event.clipboardData && event.clipboardData.items;
        if (!items) return;
        for (const item of items) {{
          if (item.type && item.type.startsWith("image/")) {{
            const file = item.getAsFile();
            if (!file) continue;
            if (attachImageFile(file)) {{
              event.preventDefault();
              break;
            }}
          }}
        }}
      }};
      dropzone.tabIndex = 0;
      dropzone.addEventListener("paste", handlePaste);
      document.addEventListener("paste", handlePaste);
      fileInput.addEventListener("change", () => {{
        const file = fileInput.files && fileInput.files[0];
        if (!file) {{
          preview.style.display = "none";
          preview.removeAttribute("src");
          return;
        }}
        preview.src = URL.createObjectURL(file);
        preview.style.display = "block";
      }});
    }})();
  </script>
</body>
</html>
"""
    return page.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = render_page()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        content_type = self.headers.get("Content-Type", "")
        chat_text = ""
        image_bytes = b""

        if "multipart/form-data" in content_type:
            import cgi

            form = cgi.FieldStorage(
                fp=self.rfile,
                headers=self.headers,
                environ={
                    "REQUEST_METHOD": "POST",
                    "CONTENT_TYPE": content_type,
                },
            )
            chat_text = (form.getfirst("chat", "") or "").strip()
            image_field = form["chat_image"] if "chat_image" in form else None
            if image_field is not None and getattr(image_field, "file", None):
                image_bytes = image_field.file.read() or b""
        else:
            length = int(self.headers.get("Content-Length", "0"))
            payload = self.rfile.read(length).decode("utf-8", errors="replace")
            from urllib.parse import parse_qs

            data = parse_qs(payload)
            chat_text = (data.get("chat", [""])[0] or "").strip()

        used_text = chat_text
        source_note = ""
        if not used_text and image_bytes:
            ocr_text, ocr_error = extract_text_from_image(image_bytes)
            if ocr_text:
                used_text = ocr_text
                chat_text = ocr_text
                source_note = "<p class='hint'><strong>Source:</strong> Extracted from image via OCR.</p>"
            else:
                source_note = (
                    "<p class='hint'>Could not extract text from image. "
                    f"{esc(ocr_error or 'Unknown OCR error.')} "
                    "Install OCR deps with: <code>pip install pillow pytesseract</code>, "
                    "install Tesseract OCR engine, and ensure <code>tesseract.exe</code> is in PATH "
                    "or set <code>TESSERACT_CMD</code>.</p>"
                )

        if used_text.strip():
            structured = format_output(used_text)
            result_html = source_note + render_result(structured)
        else:
            result_html = (
                source_note
                + "<section class='result'><p>Please paste a chat log or paste/upload a chat image first.</p></section>"
            )

        body = render_page(chat_text=chat_text, result_html=result_html)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # silence default server logs
        return


def main() -> None:
    host, port = "127.0.0.1", 8000
    server = HTTPServer((host, port), Handler)
    print(f"Open http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
