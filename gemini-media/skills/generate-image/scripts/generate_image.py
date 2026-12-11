#!/usr/bin/env python3
"""generate_image.py — Gemini image generation API client.

Replaces common.sh, generate.sh, and session.sh with a single Python script
that uses only the standard library (no pip dependencies).

Subcommands:
    generate    — text-to-image / image editing / multi-turn generation
    session     — multi-turn session lifecycle (create|append|read|reset|status|set-last-output)
"""

import argparse
import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

def log_info(msg):
    """Print an info message to stderr."""
    print(f"\u2139\ufe0f  {msg}", file=sys.stderr)

def log_error(msg):
    """Print an error message to stderr."""
    print(f"\u274c {msg}", file=sys.stderr)

def log_success(msg):
    """Print a success message to stderr."""
    print(f"\u2705 {msg}", file=sys.stderr)


def load_api_key():
    """Return GEMINI_API_KEY, loading from .env if necessary."""
    key = os.environ.get("GEMINI_API_KEY", "")
    if key:
        return key

    # Look for .env in the current working directory (where the user runs Claude Code)
    env_file = Path.cwd() / ".env"
    if env_file.is_file():
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    key = line.split("=", 1)[1].strip().strip("'\"")
                    os.environ["GEMINI_API_KEY"] = key
                    return key

    log_error("GEMINI_API_KEY environment variable is not set.")
    log_error("Run: export GEMINI_API_KEY='your-key-here'")
    log_error("Or add GEMINI_API_KEY=your-key to .env in the repo root.")
    sys.exit(10)


def get_session_dir():
    """Return the session directory path, creating it if needed."""
    d = Path(os.environ.get("CLAUDE_IMAGE_SESSION_DIR", Path.home() / ".cache" / "claude-generate-image"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def slugify(prompt):
    """Turn a prompt into a filesystem-safe slug, append unix timestamp."""
    slug = re.sub(r"[^a-z0-9 -]", "", prompt.lower())
    slug = re.sub(r"\s+", "-", slug.strip())
    slug = re.sub(r"-+", "-", slug).strip("-")

    if len(slug) > 50:
        slug = slug[:50]
        if "-" in slug:
            slug = slug.rsplit("-", 1)[0]

    ts = int(datetime.now(timezone.utc).timestamp())
    return f"{slug}-{ts}.png"


MIME_MAP = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}
VIDEO_MIME_MAP = {
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
    "mpeg": "video/mpeg",
    "avi": "video/x-msvideo",
}
EXT_FOR_MIME = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
VALID_BACKGROUNDS = {"auto", "transparent", "opaque"}

# Layer decomposition and dense perception (depth, surface normals, segmentation) on
# Nano Banana 3 have no request field: the prompt selects them. These are Google's
# documented prompts (2026-12); the user's --prompt is appended to steer them, e.g. by
# naming the layers.
LAYERS_PROMPT = (
    "Decompose this image into separate full-canvas registered layers, keeping every element "
    "at its EXACT original pixel coordinates and scale. Layer 0 is the background with all "
    "foreground subjects removed and the gaps filled in. Each further layer holds one "
    "foreground subject on a transparent background. Do not re-center, enlarge, or crop any layer."
)
DEPTH_PROMPT = (
    "Produce a metric depth map of this image using a continuous rainbow gradient: black at 0m, "
    "dark red at 0.38m, red at 0.80m, orange at 1.28m, yellow at 1.83m, yellow-green at 2.47m, "
    "green at 3.23m, aquamarine at 4.14m, cyan at 5.28m, sky blue at 6.73m, blue at 8.71m, "
    "violet at 11.6m, magenta at 16.5m, pink at 27.4m, pale pink at 50m, and white at infinity. "
    "Blend depth smoothly without original colors, textures, or shadows."
)
NORMALS_PROMPT = (
    "Produce a camera-space 3D surface normal map aligned 1:1 with every pixel of this image. "
    "Encode each unit normal (nx, ny, nz), with +x right, +y up and +z toward the viewer, as "
    "R = (1 - nx)/2 * 255, G = (1 + ny)/2 * 255, B = (1 + nz)/2 * 255, so that surfaces facing "
    "the camera are light blue (128,128,255), surfaces facing up are light green (128,255,128) "
    "and surfaces facing down are purple (128,0,128). Blend smoothly without original colors, "
    "textures, or shadows."
)
SEGMENT_PROMPT = (
    "Segment {target} in a distinct solid color, the other pixels will be solid black. "
    "No gradients, no borders, just solid colors."
)

# Perception mode -> (command-line flag, output name suffix)
PERCEPTION_MODES = {
    "layers": ("--layers", "layers"),
    "depth": ("--depth-map", "depth"),
    "normals": ("--normal-map", "normals"),
    "segment": ("--segment", "segments"),
}
MAX_INLINE_VIDEO_BYTES = 20 * 1024 * 1024

def detect_mime(filepath):
    """Return the MIME type for an image file based on its extension."""
    ext = Path(filepath).suffix.lstrip(".").lower()
    mime = MIME_MAP.get(ext)
    if not mime:
        log_error(f"Unsupported image format: .{ext} (supported: png, jpg, jpeg, webp, gif)")
        sys.exit(11)
    return mime


def encode_image(filepath):
    """Return a dict suitable for the Gemini inline_data part."""
    p = Path(filepath)
    if not p.is_file():
        log_error(f"Image file not found: {filepath}")
        sys.exit(11)
    mime = detect_mime(filepath)
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return {"inline_data": {"mime_type": mime, "data": data}}


def image_size(filepath):
    """Return (width, height) of a PNG or JPEG file, or None for other formats."""
    data = Path(filepath).read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                i += 1 if marker == 0xFF else 2
                continue
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + length
    return None


def write_box_mask(path, width, height, box):
    """Write a binary grayscale PNG mask: white inside box (pixel coords), black elsewhere."""
    x0, y0, x1, y1 = box
    row_in = b"\x00" + b"\x00" * x0 + b"\xff" * (x1 - x0) + b"\x00" * (width - x1)
    row_out = b"\x00" + b"\x00" * width
    raw = b"".join(row_in if y0 <= y < y1 else row_out for y in range(height))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    Path(path).write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def parse_mask_box(value):
    """Parse 'X0,Y0,X1,Y1' fractions of the image size (0-1). Returns a tuple or None."""
    try:
        box = tuple(float(v) for v in value.split(","))
    except ValueError:
        return None
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        return None
    return box


def encode_video(source):
    """Return a Gemini part for a video: a YouTube/HTTP URL or a local file sent inline."""
    if re.match(r"https?://", source):
        return {"file_data": {"file_uri": source}}
    p = Path(source)
    if not p.is_file():
        log_error(f"Video file not found: {source}")
        sys.exit(11)
    ext = p.suffix.lstrip(".").lower()
    mime = VIDEO_MIME_MAP.get(ext)
    if not mime:
        log_error(f"Unsupported video format: .{ext} (supported: {', '.join(sorted(VIDEO_MIME_MAP))})")
        sys.exit(11)
    if p.stat().st_size > MAX_INLINE_VIDEO_BYTES:
        log_error(f"Video too large to send inline: {p.stat().st_size} bytes (max {MAX_INLINE_VIDEO_BYTES})")
        sys.exit(11)
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return {"inline_data": {"mime_type": mime, "data": data}}


def open_image(filepath):
    """Best-effort open the image in the desktop viewer."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


VALID_RATIOS = {
    "1:1", "1:4", "1:8", "2:3", "3:2", "3:4",
    "4:1", "4:3", "4:5", "5:4", "8:1", "9:16", "16:9", "21:9",
}
VALID_RESOLUTIONS = {"512", "1K", "2K", "4K", "8K"}
RESOLUTION_ALIASES = {"512px": "512", "0.5K": "512", "1k": "1K", "2k": "2K", "4k": "4K", "8k": "8K"}
DEFAULT_MODEL = "gemini-nano-banana-2.1"

API_BASE = "https://generativelanguage.googleapis.com/v1/models"
# 8K output, imageConfig.background, imageConfig.task and image_metadata on parts (mask
# editing), all Nano Banana 3 only, exist only on the v1beta API; v1 rejects them as
# unknown fields. 8K also needs a client
# timeout of 300 s or more, and SVG layering runs several tool steps.
API_BASE_BETA = "https://generativelanguage.googleapis.com/v1beta/models"


def api_call(model, body, api_key, beta=False):
    """POST to Gemini generateContent endpoint. Returns parsed JSON response."""
    image_config = body.get("generationConfig", {}).get("imageConfig", {})
    beta = (
        beta
        or image_config.get("imageSize") == "8K"
        or "background" in image_config
        or "task" in image_config
        or any("image_metadata" in part for turn in body.get("contents", []) for part in turn.get("parts", []))
    )
    url = f"{API_BASE_BETA if beta else API_BASE}/{model}:generateContent"
    payload = json.dumps(body).encode("utf-8")
    req = Request(url, data=payload, method="POST", headers={
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    })

    try:
        with urlopen(req, timeout=600 if beta else 120) as resp:
            return json.loads(resp.read())
    except HTTPError as e:
        # Read error body
        error_body = ""
        try:
            error_body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass

        error_msg = "Unknown error"
        try:
            error_msg = json.loads(error_body).get("error", {}).get("message", error_body)
        except (json.JSONDecodeError, AttributeError):
            error_msg = error_body or str(e)

        code = e.code
        if code == 400:
            log_error(f"API error (400): {error_msg}")
            sys.exit(20)
        elif code in (401, 403):
            log_error(f"API auth error ({code}): {error_msg}")
            sys.exit(21)
        elif code == 429:
            log_error("Rate limited by Gemini API (429). Wait and retry.")
            sys.exit(22)
        elif code >= 500:
            log_error(f"API server error ({code}): {error_msg}")
            sys.exit(23)
        else:
            log_error(f"Unexpected HTTP status: {code}")
            log_error(error_msg)
            sys.exit(20)
    except URLError as e:
        log_error(f"Network error: {e.reason}")
        sys.exit(23)


def session_file_path():
    """Return the default session file path."""
    return get_session_dir() / ".session.json"


def resolve_refs(contents):
    """Replace inline_data_ref entries with real inline_data (base64-encoded)."""
    resolved = []
    for turn in contents:
        new_parts = []
        for part in turn.get("parts", []):
            ref = part.get("inline_data_ref")
            if ref:
                ref_path = ref["path"]
                ref_mime = ref["mime_type"]
                if Path(ref_path).is_file():
                    data = base64.b64encode(Path(ref_path).read_bytes()).decode("ascii")
                    new_part = {"inline_data": {"mime_type": ref_mime, "data": data}}
                    if ref.get("image_metadata"):
                        new_part["image_metadata"] = ref["image_metadata"]
                    if part.get("thoughtSignature"):
                        new_part["thoughtSignature"] = part["thoughtSignature"]
                    new_parts.append(new_part)
                else:
                    log_info(f"Reference image missing, skipping: {ref_path}")
            else:
                new_parts.append(part)
        resolved.append({"role": turn["role"], "parts": new_parts})
    return resolved


def cmd_session_create(args):
    """Create a new session file with the given model and optional config."""
    if not args.model:
        log_error("create requires --model")
        sys.exit(11)

    sf = session_file_path()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    config = {}
    if args.aspect_ratio:
        config["aspectRatio"] = args.aspect_ratio
    if args.resolution:
        config["resolution"] = RESOLUTION_ALIASES.get(args.resolution, args.resolution)

    session = {
        "version": 1,
        "model": args.model,
        "created_at": now,
        "updated_at": now,
        "turn_count": 0,
        "config": config,
        "last_output": None,
        "contents": [],
    }

    with open(sf, "w") as f:
        json.dump(session, f, indent=2)

    print(str(sf))


def _load_session(sf):
    """Read and parse a session JSON file."""
    with open(sf) as f:
        return json.load(f)


def _save_session(sf, session):
    """Write a session dict to a JSON file."""
    with open(sf, "w") as f:
        json.dump(session, f, indent=2)


def _append_turn(session, role, parts):
    """Append a turn to a session dict in-place and update metadata."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    session["contents"].append({"role": role, "parts": parts})
    session["turn_count"] = len(session["contents"])
    session["updated_at"] = now


def cmd_session_append(args):
    """Append a user or model turn to the session file."""
    if not args.session_file or not args.role or not args.content_json:
        log_error("append requires --session-file, --role, --content-json")
        sys.exit(11)

    sf = Path(args.session_file)
    if not sf.is_file():
        log_error(f"Session file not found: {sf}")
        sys.exit(11)

    session = _load_session(sf)
    try:
        content = json.loads(args.content_json)
    except json.JSONDecodeError as e:
        log_error(f"Invalid JSON in --content-json: {e}")
        sys.exit(11)
    _append_turn(session, args.role, content)
    _save_session(sf, session)


def cmd_session_read(args):
    """Read session contents, resolving inline_data_ref to base64 for the API."""
    if not args.session_file:
        log_error("read requires --session-file")
        sys.exit(11)

    sf = Path(args.session_file)
    if not sf.is_file():
        log_error(f"read requires --session-file pointing to an existing file")
        sys.exit(11)

    with open(sf) as f:
        session = json.load(f)

    resolved = resolve_refs(session["contents"])
    print(json.dumps(resolved))


def cmd_session_reset(_args):
    """Delete the active session file."""
    sf = session_file_path()
    if not sf.is_file():
        log_info("No active session to reset.")
        return
    sf.unlink()
    log_info(f"Deleted session: {sf}")


def cmd_session_status(_args):
    """Print session status as JSON (exists, model, turn count, etc.)."""
    sf = session_file_path()
    if not sf.is_file():
        print(json.dumps({"exists": False}))
        return

    with open(sf) as f:
        session = json.load(f)

    # Find last user prompt
    last_prompt = None
    for turn in session.get("contents", []):
        if turn.get("role") == "user":
            for part in turn.get("parts", []):
                if "text" in part:
                    last_prompt = part["text"]

    status = {
        "exists": True,
        "model": session.get("model"),
        "turn_count": session.get("turn_count", 0),
        "config": session.get("config", {}),
        "last_output": session.get("last_output"),
        "updated_at": session.get("updated_at"),
        "last_prompt": last_prompt,
    }
    print(json.dumps(status, indent=2))


def cmd_session_set_last_output(args):
    """Update the last_output filename in the session file."""
    if not args.session_file or not args.filename:
        log_error("set-last-output requires --session-file and --filename")
        sys.exit(11)

    sf = Path(args.session_file)
    if not sf.is_file():
        log_error(f"Session file not found: {sf}")
        sys.exit(11)

    session = _load_session(sf)
    session["last_output"] = args.filename
    _save_session(sf, session)


def _extract_text(parts):
    """Join all non-thought text fragments from a list of API response parts."""
    return "\n".join(p["text"] for p in parts if "text" in p and not p.get("thought"))


def _find_image_data(parts, mime_type=None):
    """Return the final image inline_data dict from response parts, or None.

    Interim "thought images" (parts with thought=true) are skipped. With
    mime_type, only that type matches; without it, any raster image does
    (an SVG is never the main image: SVG layering also returns a PNG preview).
    """
    for part in reversed(parts):
        if part.get("thought"):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if inline:
            mime = inline.get("mimeType") or inline.get("mime_type") or ""
            if mime == mime_type if mime_type else (mime.startswith("image/") and mime != "image/svg+xml"):
                return inline
    return None


def cmd_generate(args):
    """Generate or edit an image via the Gemini API."""
    chosen = [mode for mode, on in (("layers", args.layers), ("depth", args.depth_map),
                                    ("normals", args.normal_map), ("segment", args.segment)) if on]
    if len(chosen) > 1:
        log_error(f"Use only one of {', '.join(PERCEPTION_MODES[m][0] for m in chosen)}")
        sys.exit(11)
    perception = chosen[0] if chosen else None

    if not args.prompt and not (args.upscale or perception):
        log_error("--prompt is required (only --upscale, --layers, --depth-map, --normal-map and --segment work without one)")
        sys.exit(11)

    api_key = load_api_key()

    session_file = args.session_file or ""
    session = None
    if session_file and Path(session_file).is_file():
        session = _load_session(Path(session_file))
    session_config = (session or {}).get("config", {})

    # Explicit flags win; otherwise inherit from the session; otherwise API defaults.
    model = args.model or (session or {}).get("model") or DEFAULT_MODEL
    aspect_ratio = args.aspect_ratio or session_config.get("aspectRatio", "")
    resolution = args.resolution or session_config.get("resolution", "")
    resolution = RESOLUTION_ALIASES.get(resolution, resolution)
    layers = perception == "layers"
    thinking_level = args.thinking_level or "none"
    if perception and thinking_level == "none":
        thinking_level = "high"  # Google's samples use high for all of these
    grounding = args.grounding
    seed = args.seed
    temperature = args.temperature
    input_images = args.input_image or []
    input_videos = args.input_video or []
    output_dir = args.output_dir
    background = args.background
    svg_layers = args.svg_layers
    upscale = args.upscale
    mask = args.mask or ""
    mask_box = args.mask_box or ""

    # --- Validate ---

    if aspect_ratio and aspect_ratio not in VALID_RATIOS:
        log_error(f"Invalid aspect ratio: {aspect_ratio}")
        log_error(f"Valid: {' '.join(sorted(VALID_RATIOS))}")
        sys.exit(11)

    if resolution and resolution not in VALID_RESOLUTIONS:
        log_error(f"Invalid resolution: {resolution}")
        log_error(f"Valid: {' '.join(sorted(VALID_RESOLUTIONS))}")
        sys.exit(11)

    if background and background not in VALID_BACKGROUNDS:
        log_error(f"Invalid background: {background}")
        log_error(f"Valid: {' '.join(sorted(VALID_BACKGROUNDS))}")
        sys.exit(11)

    if temperature is not None and (temperature < 0.0 or temperature > 2.0):
        log_error(f"Invalid temperature: {temperature} (must be 0.0-2.0)")
        sys.exit(11)

    if len(input_images) > 14:
        log_error(f"Too many input images: {len(input_images)} (maximum 14)")
        sys.exit(11)

    for img in input_images:
        if not Path(img).is_file():
            log_error(f"Input image not found: {img}")
            sys.exit(11)

    if perception:
        flag = PERCEPTION_MODES[perception][0]
        if upscale or svg_layers or mask or mask_box or background:
            log_error(f"{flag} cannot be combined with --upscale, --svg-layers, --mask, --mask-box or --background")
            sys.exit(11)
        if len(input_images) != 1:
            log_error(f"{flag} needs exactly one --input-image")
            sys.exit(11)
        if session_file:
            log_error(f"{flag} cannot be used with --session-file: its output is not an edit to continue")
            sys.exit(11)

    if upscale and len(input_images) != 1:
        log_error("--upscale needs exactly one --input-image")
        sys.exit(11)

    if upscale and (svg_layers or mask or mask_box):
        log_error("--upscale cannot be combined with --svg-layers, --mask or --mask-box")
        sys.exit(11)

    if svg_layers and (mask or mask_box):
        log_error("--svg-layers cannot be combined with --mask or --mask-box")
        sys.exit(11)

    if mask and mask_box:
        log_error("Use either --mask or --mask-box, not both")
        sys.exit(11)

    if (mask or mask_box) and len(input_images) != 1:
        log_error("Mask editing needs exactly one --input-image: the image to edit")
        sys.exit(11)

    if mask and not Path(mask).is_file():
        log_error(f"Mask image not found: {mask}")
        sys.exit(11)

    box = None
    if mask_box:
        box = parse_mask_box(mask_box)
        if box is None:
            log_error(f"Invalid --mask-box: {mask_box} (want X0,Y0,X1,Y1 as fractions 0-1, X0<X1, Y0<Y1)")
            sys.exit(11)

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    suffix = PERCEPTION_MODES[perception][1] if perception else "upscaled"
    if perception or not args.prompt:
        # Name after the input image; add the suffix after slugify's 50-character cut so a
        # long input name cannot truncate it away.
        base, ts = slugify(Path(input_images[0]).stem)[:-len(".png")].rsplit("-", 1)
        stem = f"{base or 'image'}-{suffix}-{ts}"
    else:
        stem = slugify(args.prompt)[:-len(".png")]

    if box:
        size = image_size(input_images[0])
        if not size:
            log_error("--mask-box needs a PNG or JPEG input image; pass a ready mask with --mask instead")
            sys.exit(11)
        w, h = size
        pixels = (round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h))
        mask = str(Path(output_dir) / f"{stem}-mask.png")
        write_box_mask(mask, w, h, pixels)
        log_info(f"Mask written: {mask} (white = area to change)")

    # --- Build contents array ---

    contents = []

    if session is not None:
        log_info(f"Loading session from {session_file}")
        contents = resolve_refs(session["contents"])

    user_parts = []
    for vid in input_videos:
        log_info(f"Adding video: {vid}")
        user_parts.append(encode_video(vid))
    if perception:
        base_prompt = {
            "layers": LAYERS_PROMPT,
            "depth": DEPTH_PROMPT,
            "normals": NORMALS_PROMPT,
            "segment": SEGMENT_PROMPT.format(target=args.segment),
        }[perception]
        user_parts.append({"text": base_prompt + (f" {args.prompt}" if args.prompt else "")})
    elif args.prompt:
        user_parts.append({"text": args.prompt})
    for img in input_images:
        log_info(f"Encoding image: {img}")
        image_part = encode_image(img)
        if mask:
            image_part["image_metadata"] = {"reference_type": "BASE_IMAGE"}
        user_parts.append(image_part)
    if mask:
        log_info(f"Encoding mask: {mask}")
        mask_part = encode_image(mask)
        mask_part["image_metadata"] = {"reference_type": "MASK"}
        user_parts.append(mask_part)

    contents.append({"role": "user", "parts": user_parts})

    # --- Build generationConfig ---

    gen_config = {"responseModalities": ["TEXT", "IMAGE"]}

    image_config = {}
    if aspect_ratio:
        image_config["aspectRatio"] = aspect_ratio
    if resolution:
        image_config["imageSize"] = resolution
    if background:
        image_config["background"] = background
    if svg_layers:
        image_config["task"] = "SVG_LAYERING"
    if upscale:
        image_config["task"] = "UPSCALE"
    if image_config:
        gen_config["imageConfig"] = image_config

    if seed is not None:
        gen_config["seed"] = seed
    if temperature is not None:
        gen_config["temperature"] = temperature

    if thinking_level != "none":
        gen_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

    # --- Build request body ---

    body = {
        "contents": contents,
        "generationConfig": gen_config,
    }

    if grounding:
        body["tools"] = [{"google_search": {"searchTypes": {"webSearch": {}, "imageSearch": {}}}}]

    # --- API call ---

    log_info(f"Calling {model}...")
    response = api_call(model, body, api_key, beta=bool(perception))

    # --- Parse response ---

    candidates = response.get("candidates", [])
    if not candidates:
        log_error("No candidates in API response.")
        sys.exit(30)

    model_parts = candidates[0].get("content", {}).get("parts", [])
    image_data = _find_image_data(model_parts)

    if not image_data:
        text_response = _extract_text(model_parts)
        log_error("No image returned by the model.")
        if text_response:
            log_info(f"Model said: {text_response}")
        sys.exit(30)

    # Decode and save image(s). Layer decomposition returns one image per layer, in
    # z-order from the background up; every other mode returns one final image.
    if layers:
        layer_images = [
            inline for part in model_parts if not part.get("thought")
            for inline in [part.get("inlineData") or part.get("inline_data")]
            if inline and (inline.get("mimeType") or inline.get("mime_type") or "").startswith("image/")
        ]
    else:
        layer_images = [image_data]
    layer_paths = []
    for i, data in enumerate(layer_images):
        mime = data.get("mimeType") or data.get("mime_type") or "image/png"
        name = (f"{stem}-layer-{i}" if layers else stem) + EXT_FOR_MIME.get(mime, ".png")
        path = str(Path(output_dir) / name)
        Path(path).write_bytes(base64.b64decode(data.get("data")))
        log_success(f"{f'Layer {i}' if layers else 'Image'} saved: {path}")
        layer_paths.append(path)
    image_path = layer_paths[0]
    filename = Path(image_path).name
    img_mime = image_data.get("mimeType") or image_data.get("mime_type") or "image/png"

    svg_path = None
    if svg_layers:
        svg_data = _find_image_data(model_parts, "image/svg+xml")
        if svg_data:
            svg_path = str(Path(image_path).with_suffix(".svg"))
            Path(svg_path).write_bytes(base64.b64decode(svg_data.get("data")))
            log_success(f"Layered SVG saved: {svg_path}")
        else:
            log_error("The model returned no SVG; only the flattened image was saved.")

    text_response = _extract_text(model_parts)

    if not args.no_open:
        open_image(image_path)

    # --- Update session (single load → modify → save) ---

    if session_file:
        sf = Path(session_file)
        session = _load_session(sf) if sf.is_file() else {
            "version": 1, "model": model, "created_at": None, "turn_count": 0,
            "config": {}, "last_output": None, "contents": [],
        }

        # User turn: store refs to input images (not raw base64). Video URLs are
        # kept as-is; local videos are not replayed in later turns.
        user_session_parts = [
            {"file_data": {"file_uri": v}} for v in input_videos if re.match(r"https?://", v)
        ]
        if args.prompt:
            user_session_parts.append({"text": args.prompt})
        for img in input_images:
            ref = {"path": img, "mime_type": detect_mime(img)}
            if mask:
                ref["image_metadata"] = {"reference_type": "BASE_IMAGE"}
            user_session_parts.append({"inline_data_ref": ref})
        if mask:
            user_session_parts.append({"inline_data_ref": {
                "path": mask, "mime_type": detect_mime(mask),
                "image_metadata": {"reference_type": "MASK"},
            }})
        _append_turn(session, "user", user_session_parts)

        # Model turn: mirror the non-thought parts, keeping each thought
        # signature on the part it came with, and the image as a file ref.
        model_session_parts = []
        for part in model_parts:
            if part.get("thought"):
                continue
            sig = part.get("thoughtSignature") or part.get("thought_signature")
            if "text" in part:
                new_part = {"text": part["text"]}
            elif part is image_data or part.get("inlineData") is image_data or part.get("inline_data") is image_data:
                new_part = {"inline_data_ref": {"path": image_path, "mime_type": img_mime}}
            else:
                continue
            if sig:
                new_part["thoughtSignature"] = sig
            model_session_parts.append(new_part)
        _append_turn(session, "model", model_session_parts)

        session["last_output"] = filename
        _save_session(sf, session)

    # --- Output structured result ---

    result = {
        "status": "success",
        "image_path": image_path,
        "svg_path": svg_path,
        "layer_paths": layer_paths if layers else None,
        "text_response": text_response,
        "model": model,
        "session_file": session_file if session_file else None,
    }
    print(json.dumps(result, indent=2))



def build_parser():
    """Build the argparse parser with generate and session subcommands."""
    parser = argparse.ArgumentParser(
        description="Gemini image generation API client",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- generate ---
    gen = subparsers.add_parser("generate", help="Generate or edit an image")
    gen.add_argument("--prompt", default="", help="Generation or editing prompt (optional with --upscale)")
    gen.add_argument("--model", default="",
                     help=f"Model ID (default: the session's model, else {DEFAULT_MODEL})")
    gen.add_argument("--aspect-ratio", dest="aspect_ratio", default="", help="Aspect ratio")
    gen.add_argument("--resolution", default="", help="Image size: 512, 1K, 2K, 4K, 8K")
    gen.add_argument("--background", default="",
                     help="Background: transparent (PNG with alpha), opaque or auto; Nano Banana 3 only")
    gen.add_argument("--svg-layers", dest="svg_layers", action="store_true",
                     help="Also save a layered SVG next to the flattened image; Nano Banana 3 only")
    gen.add_argument("--upscale", action="store_true",
                     help="Upscale the one --input-image to --resolution (2K, 4K or 8K); Nano Banana 3 only")
    gen.add_argument("--mask", default="",
                     help="Mask image for the one --input-image: white = area to change, black = keep; Nano Banana 3 only")
    gen.add_argument("--mask-box", dest="mask_box", default="",
                     help="Rectangular mask X0,Y0,X1,Y1 as fractions (0-1) of the input image; Nano Banana 3 only")
    gen.add_argument("--layers", action="store_true",
                     help="Split the one --input-image into 3-6 full-canvas layers (background first); "
                          "--prompt can name them; Nano Banana 3 only")
    gen.add_argument("--depth-map", dest="depth_map", action="store_true",
                     help="Make a metric depth map of the one --input-image (black = 0 m, white = infinity); "
                          "Nano Banana 3 only")
    gen.add_argument("--normal-map", dest="normal_map", action="store_true",
                     help="Make a camera-space surface normal map of the one --input-image; Nano Banana 3 only")
    gen.add_argument("--segment", default="", metavar="TARGET",
                     help='Color each instance of TARGET (e.g. "each corn kernel") in the one --input-image '
                          "a distinct solid color on black; Nano Banana 3 only")
    gen.add_argument("--thinking-level", dest="thinking_level", default="none",
                     choices=["none", "minimal", "medium", "high"],
                     help="Thinking level (none = model default)")
    gen.add_argument("--grounding", action="store_true", help="Enable Google Search grounding")
    gen.add_argument("--seed", type=int, default=None,
                     help="Seed for deterministic generation")
    gen.add_argument("--temperature", type=float, default=None,
                     help="Temperature (0.0-2.0)")
    gen.add_argument("--input-image", dest="input_image", action="append", help="Input image (repeatable)")
    gen.add_argument("--input-video", dest="input_video", action="append",
                     help="Input video: YouTube URL or local file up to 20 MB (repeatable)")
    gen.add_argument("--session-file", dest="session_file", default="", help="Session file for multi-turn")
    gen.add_argument("--no-open", dest="no_open", action="store_true", help="Suppress opening the output file")
    gen.add_argument("--output-dir", dest="output_dir", default="./generated-images", help="Output directory")

    # --- session ---
    sess = subparsers.add_parser("session", help="Session lifecycle management")
    sess_sub = sess.add_subparsers(dest="session_command", required=True)

    # session create
    sc = sess_sub.add_parser("create", help="Create a new session")
    sc.add_argument("--model", required=True, help="Model ID")
    sc.add_argument("--aspect-ratio", dest="aspect_ratio", default="", help="Aspect ratio")
    sc.add_argument("--resolution", default="", help="Resolution: 512, 1K, 2K, 4K, 8K")

    # session append
    sa = sess_sub.add_parser("append", help="Append a turn to the session")
    sa.add_argument("--session-file", dest="session_file", required=True, help="Session file path")
    sa.add_argument("--role", required=True, choices=["user", "model"], help="Turn role")
    sa.add_argument("--content-json", dest="content_json", required=True, help="JSON array of parts")

    # session read
    sr = sess_sub.add_parser("read", help="Read session contents for API request")
    sr.add_argument("--session-file", dest="session_file", required=True, help="Session file path")

    # session reset
    sess_sub.add_parser("reset", help="Delete the active session")

    # session status
    sess_sub.add_parser("status", help="Show session status")

    # session set-last-output
    slo = sess_sub.add_parser("set-last-output", help="Update last output filename")
    slo.add_argument("--session-file", dest="session_file", required=True, help="Session file path")
    slo.add_argument("--filename", required=True, help="Output filename")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "generate":
        cmd_generate(args)
    elif args.command == "session":
        dispatch = {
            "create": cmd_session_create,
            "append": cmd_session_append,
            "read": cmd_session_read,
            "reset": cmd_session_reset,
            "status": cmd_session_status,
            "set-last-output": cmd_session_set_last_output,
        }
        dispatch[args.session_command](args)


if __name__ == "__main__":
    main()
