# File Processing

This document covers file validation, text extraction, downloads in web chat and room file pseudonym copies.

## Chat File Uploads

When a user uploads a file in the chat interface, the following pipeline runs:

### Flow

```
1. Upload     POST /api/v1/files/upload
               |
2. Validate    Check MIME type against allowed list + enforce size limit
               |
3. Classify    Determine file_type, such as "image", "docx", "hwp" or "hwpx"
               |
4. Parse       Extract text content (images skip this step)
               |
5. Store       Save the original with LocalFileStorage
               |
6. Record      Create ChatFile row in database
               |
7. Link        When message is sent, ChatFile is attached via message_id FK
               |
8. Display     Frontend shows images as thumbnails, documents as badges
```

### Supported File Types

| Category | MIME Types | Extensions | Processing |
|----------|-----------|------------|------------|
| **Images** | image/jpeg, image/png, image/webp, image/gif | .jpg, .png, .webp, .gif | Stored as-is. Sent as `BinaryContent` for vision when allowed by [PII settings](integration.md#personal-data-protection-optional). |
| **PDF** | application/pdf | .pdf | Extracts text using PyMuPDF when installed. |
| **Office** | Open XML Word, spreadsheet and presentation MIME types | .docx, .xlsx, .pptx | Extracts a text view with OfficeCLI. DOCX can fall back to `python-docx` when installed. |
| **Hancom** | application/x-hwp, application/hwp+zip and matching aliases | .hwp, .hwpx | Markdown extracted locally by kordoc and passed to the agent as attachment context. |
| **Text** | text/plain, text/markdown, text/csv, application/json and other supported text MIME types | .txt, .md, .csv, .json and others | UTF-8 decoded directly. |

Extracted text is passed to the agent as attachment context. If extraction is
unavailable or fails for an Office file or PDF, the original is stored without
extracted text. PyMuPDF and the DOCX fallback are optional dependencies.

### Hancom Attachments

The backend Docker image includes kordoc. For a local backend, use `make kordoc`
with Node.js 20 or newer and npm. The upload service accepts generic multipart
MIME types only for the matching `.hwp` and `.hwpx` extensions and stores the
original document under the user's account. The agent receives the extracted
Markdown through the same path as other text attachments. [Configuration](../ENV_VARS.md#kordoc-for-hwp-and-hwpx-uploads)

kordoc runs in offline mode in a private temporary directory. The runner checks
the actual file format, extracts text and tables with image extraction and OCR
disabled, and caps Markdown output at 256 KiB. The default extraction timeout is
30 seconds. An invalid document, a timeout or excess extracted text returns
`400`. A disabled or unavailable parser returns `503`. In both cases, the upload
is rejected before the original is saved.

### Size Limits

- The chat upload API accepts files up to **10 MiB** (`MAX_UPLOAD_SIZE`).
- The server enforces this limit after reading the content. The frontend's
  `NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB` setting only controls its precheck. The
  separate `OFFICE_MAX_FILE_MB` setting applies to document workspaces.

### Storage

`LocalFileStorage` saves originals under `MEDIA_DIR` (default `./media`). Each
stored filename has a unique prefix. The original filename remains in `ChatFile`.

```
media/
  {user_id}/
    <prefix>_document.pdf
    <prefix>_screenshot.png
    ...
```

### ChatFile Model

The `ChatFile` database model tracks uploaded files:

| Field | Type | Description |
|-------|------|-------------|
| `id` | UUID | Primary key |
| `user_id` | UUID/FK | Owner (used for access control) |
| `filename` | String | Original filename |
| `mime_type` | String | MIME type (e.g. `application/pdf`) |
| `size` | Integer | File size in bytes |
| `storage_path` | String | Relative path in storage |
| `file_type` | String | `image`, `pdf`, `docx`, `xlsx`, `pptx`, `hwp`, `hwpx` or `text` |
| `parsed_content` | Text | Extracted text when available |
| `message_id` | UUID/FK | Linked message (set when message is sent) |
| `created_at` | DateTime | Upload timestamp |

### Ownership & Access

- `GET /api/v1/files/{file_id}` serves the original inline to its authenticated
  owner. `?disposition=attachment` requests a download with the original filename.
- The file API returns `404` if the requester differs from the owner or if the
  file is missing. The same ownership check applies to admin accounts.
- Deleting a conversation removes its database records and generated-file
  workspace. Original attachments can remain on disk under `MEDIA_DIR`.
  [현재 사양](specs/README.md)

## Office file pseudonym copies

The room's file pseudonym operation opens and validates the allowed DOCX, XLSX
and HWPX package parts. The local NER scans logical document text, spreadsheet
strings and user metadata. The rules and room dictionary also check validated
package syntax. The operation masks detected values that can be edited safely
and rejects files with protected values in other locations. The verifier
reopens the output and applies the same checks before the copy can be saved.
[Protected runtime specification](specs/protected-runtime.md#파일-가명-사본과-복원)

The regression fixtures reproduce a subset of Excel and Word 365 Transitional
packages and Hancom HWPX. They include Office extension namespace declarations,
Excel worksheet UIDs and the selected Microsoft and Hancom fonts. Coverage is
limited to the tested package parts and fields. Additional parts and values
can still cause a file to be rejected.
[Schema references and fixture scope](adr/0008-file-pseudonym-copies.md#2026-11-30-office-구조와-개인정보-검사)
