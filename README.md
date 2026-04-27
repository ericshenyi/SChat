# Chat Organizer Assistant

Small AI-style assistant for turning messy chat logs into a concise, structured result.

## Input

- A raw chat log in plain text (`.txt`)

## Output

The tool outputs exactly these sections:

1. One-sentence summary
2. Key Decisions (if any)
3. Action Items (Person + Task + Deadline if mentioned)
4. Timeline (chronological key messages)
5. Mind Map Structure (Main Topic -> Subtopics -> Key points)

It uses an extract-only approach:

- No invented names, deadlines, or decisions
- If information is not explicitly present, it is reported as "None mentioned" or "Not mentioned"

## Run

```bash
python chat_organizer.py --input sample_chat.txt --format markdown
```

JSON output:

```bash
python chat_organizer.py --input sample_chat.txt --format json
```

Save to file:

```bash
python chat_organizer.py --input sample_chat.txt --format markdown --save output.md
```

## Tiny Web UI

Run:

```bash
python web_app.py
```

Then open:

- `http://127.0.0.1:8000`

Paste your chat log, or paste/upload a chat screenshot image, then click **Organize Chat**.

### Image OCR support

For image-to-text extraction, install:

```bash
pip install pillow pytesseract
```

Also install Tesseract OCR engine on your system and make sure it is available in PATH.
