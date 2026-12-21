#!/usr/bin/env python3
"""APINebula image CLI: gpt-image tasks, image2-4k and nanobanana. Python 3.10+, macOS and Windows."""
import argparse
import base64
import getpass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urljoin
from html.parser import HTMLParser
from contextlib import closing, contextmanager
from time import monotonic, sleep

BASE = "https://apinebula.cc"
IMAGE_BASE = "https://img-api.apinebula.cc"
API = BASE + "/v1/image-tasks"
MODELS_API = BASE + "/v1/models"
GEMINI_API = IMAGE_BASE + "/v1beta/models/"
IMAGES_API = IMAGE_BASE + "/v1/images/"
FOUR_K_SIZE = (3840, 2160)
SYNC_GROUPS = ("nanobanana", "image2-4k")
CONFIG = Path.home() / ".config" / "codex-imagegen"
KEY_FILE = CONFIG / "apinebula-api-key"
NANOBANANA_KEY_FILE = CONFIG / "apinebula-nanobanana-key"
STORAGE_FILE = CONFIG / "apinebula-storage.json"
MAX_IMAGE_BYTES = 20 * 1024 * 1024
IS_WINDOWS = os.name == "nt"

# Keep independent key slots even when the user has a multi-group Auto token.
GROUPS = {
    "gpt-image": {"env": "APINEBULA_API_KEY", "file": KEY_FILE, "default_alias": "gpt-image"},
    "image2-4k": {"env": "APINEBULA_IMAGE2_4K_API_KEY", "file": CONFIG / "apinebula-image2-4k-key",
                  "default_alias": "image2-4k"},
    "nanobanana": {"env": "APINEBULA_NANOBANANA_API_KEY", "file": NANOBANANA_KEY_FILE,
                   "default_alias": "nanobanana"},
}

# Model aliases resolve to the newest model of a family that the key can call
# (GET /v1/models), so a provider upgrade such as gpt-image-2.5 -> 2.6 needs no
# code change. A family is the model name with its version number replaced by
# {v}; "fallback" is used only when the model list cannot be read.
ALIASES = {
    "gpt-image": {"group": "gpt-image", "family": "gpt-image-{v}"},
    "image2-4k": {"group": "image2-4k", "family": "gpt-image-{v}-flare"},
    "nanobanana": {"group": "nanobanana", "family": "gemini-{v}-flash-image",
                   "fallback": "gemini-3.1-flash-image"},
    "nanobanana-pro": {"group": "nanobanana", "family": "gemini-{v}-pro-image",
                       "fallback": "gemini-3-pro-image-preview"},
}
ALIAS_SYNONYMS = {"gpt": "gpt-image", "gpt-image-2-1k": "gpt-image", "gpt-image-4k": "image2-4k",
                  "gemini": "nanobanana", "gemini-flash": "nanobanana",
                  "nano-banana": "nanobanana", "gemini-pro": "nanobanana-pro",
                  "nano-banana-pro": "nanobanana-pro"}
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
PREVIEW_SUFFIX = re.compile(r"-(?:preview|exp|experimental|beta)(?:-[a-z0-9.]+)*$")
ASPECT_RATIOS = ("1:1", "1:4", "1:8", "2:3", "3:2", "3:4", "4:1", "4:3", "4:5", "5:4",
                 "8:1", "9:16", "16:9", "21:9")
IMAGE_SIZES = ("1K", "2K", "4K")
MIME_EXT = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"),
            "WEBP": ("image/webp", ".webp")}


class UserError(Exception):
    """Only deliberately sanitized messages may use this exception."""


class SyncOutcomeUnknown(UserError):
    """A synchronous request may already have run; record only safe diagnostics."""

    def __init__(self, message, diagnostic, path):
        super().__init__(message + "; outcome unknown. synchronous generation has no task ID. "
                         "Keep state.json and check provider usage before resubmitting. No request retried.")
        self.diagnostic = diagnostic
        self.state_file = str(path.resolve())


class TemporaryQueryError(UserError):
    """A read-only task lookup failed transiently."""


class RejectedError(UserError):
    """HTTP 4xx: the provider or a gateway refused the request, so no task was created."""


# Terminals in bracketed-paste mode wrap pasted text in ESC[200~ ... ESC[201~.
# Saved into a key file, those bytes make Cloudflare answer every request with
# an empty HTTP 400 before it reaches APINebula.
PASTE_MARKERS = re.compile(r"\x1b?\[20[01]~")


def clean_key(raw, group="gpt-image", source="input"):
    """Return (key, cleaned) after dropping paste markers and BOM; refuse any other odd character."""
    value = PASTE_MARKERS.sub("", raw).replace("\ufeff", "").strip()
    cleaned = value != raw.strip()
    if not value:
        raise UserError(f"{group} API key is empty ({source}); run configure-key --group {group}")
    bad = [c for c in value if not "\x21" <= c <= "\x7e"]
    if bad:
        codes = ", ".join(sorted({f"U+{ord(c):04X}" for c in bad}))
        raise UserError(f"{group} API key from {source} contains {len(bad)} invisible, space or non-ASCII "
                        f"character(s) ({codes}); paste it again with configure-key --group {group}. "
                        "The key itself is not shown")
    return value, cleaned


def refused(status):
    """4xx means the request was refused and no task exists; 408 (timeout) may still have been received."""
    return 400 <= status < 500 and status != 408


def gateway_message(code):
    return (f"HTTP {code} with an empty or non-JSON body: the request may have been rejected by the gateway. "
            "Check for invisible characters in the key or a proxy altering the request. No task was created.")


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def save(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def private_file(path, content):
    """Apply permissions before writing a secret, including on Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise UserError("Secret path must not be a symbolic link")
    temp = path.parent / (".secret-" + uuid.uuid4().hex)
    try:
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        if IS_WINDOWS:
            identity = subprocess.check_output(["whoami"], text=True).strip()
            subprocess.run(
                ["icacls", str(temp), "/inheritance:r", "/grant:r", identity + ":(F)"],
                check=True, capture_output=True,
            )
        else:
            os.chmod(temp, 0o600)
        temp.write_text(content, encoding="utf-8")
        temp.replace(path)
    finally:
        if temp.exists():
            temp.unlink()


def get_key(group="gpt-image"):
    spec = GROUPS[group]
    value, source = os.environ.get(spec["env"]), "environment variable " + spec["env"]
    if not value and spec["file"].exists():
        value, source = spec["file"].read_text(encoding="utf-8"), "file " + str(spec["file"])
    if not (value or "").strip():
        raise UserError(f"{group} API key missing; run configure-key --group {group} in your terminal")
    key, cleaned = clean_key(value, group, source)
    if cleaned:
        sys.stderr.write(f"[apinebula] ignored paste markers in the {group} key ({source}); "
                         f"run configure-key --group {group} to rewrite it\n")
    return key


def has_key(group):
    spec = GROUPS[group]
    return bool(os.environ.get(spec["env"], "").strip()) or spec["file"].exists()


def canonical_alias(name):
    name = (name or "").strip().lower()
    name = ALIAS_SYNONYMS.get(name, name)
    return name if name in ALIASES else None


def group_for(model):
    """Keep the documented Flare and legacy 4K families out of the ordinary async route."""
    alias = canonical_alias(model)
    if alias:
        return ALIASES[alias]["group"]
    info = model_family(model)
    if info and info[0] in ("gpt-image-{v}-flare", "gpt-image-{v}-4k"):
        return "image2-4k"
    return "nanobanana" if model.lower().startswith("gemini-") else "gpt-image"


def model_family(name):
    """Split a model id into (family, version tuple, is_stable); None without a version number."""
    n = name.lower()
    stable = True
    suffix = PREVIEW_SUFFIX.search(n)
    if suffix:
        stable = False
        n = n[:suffix.start()]
    found = re.search(r"\d+(?:\.\d+)*", n)
    if not found:
        return None
    family = n[:found.start()] + "{v}" + n[found.end():]
    return family, tuple(int(x) for x in found.group(0).split(".")), stable


def newest_in_family(family, available):
    """Highest version wins; a stable release is preferred over any preview."""
    ranked = []
    for model in available:
        info = model_family(model)
        if info and info[0] == family:
            ranked.append(((info[2], info[1]), model))
    return max(ranked)[1] if ranked else None


def requested_model(model=None):
    """Explicit model or alias, then APINEBULA_DEFAULT_MODEL, then the configured group's alias."""
    model = (model or os.environ.get("APINEBULA_DEFAULT_MODEL") or "").strip()
    if not model:
        group = next((g for g in ("gpt-image", "nanobanana", "image2-4k") if has_key(g)), "gpt-image")
        model = GROUPS[group]["default_alias"]
    if not MODEL_ID.fullmatch(model):
        raise UserError("Model name may contain only letters, digits, dot, underscore and hyphen")
    return canonical_alias(model) or model


def model_ids(data):
    return sorted({m["id"] for m in data["data"] if isinstance(m, dict)
                   and isinstance(m.get("id"), str) and MODEL_ID.fullmatch(m["id"])})


def latest_for_alias(alias, available):
    chosen = newest_in_family(ALIASES[alias]["family"], available)
    if alias == "image2-4k" and not chosen:
        return newest_in_family("gpt-image-{v}-4k", available)
    return chosen


def list_models(group, direct=False):
    """Model ids this group's key can call, or None when the list cannot be read."""
    from requests.exceptions import ConnectionError, Timeout

    key = get_key(group)
    # Retry only the read-only lookup, never a generation or reference upload.
    for attempt in range(2):
        try:
            with session(direct) as s:
                r = s.get(MODELS_API, headers={"Authorization": "Bearer " + key},
                          timeout=(5, 10), allow_redirects=False)
                status = r.status_code
                try:
                    data = r.json()
                except ValueError:
                    data = None
        except (ConnectionError, Timeout):
            if attempt:
                return None
            continue
        if status != 408 and status < 500:
            break
    if data is None and refused(status):
        # The same key would be refused for the paid request too; stop before it.
        raise UserError(gateway_message(status))
    if refused(status):
        raise UserError(f"HTTP {status}: check the key, quota and model permissions (models --group {group}). "
                        "No generation request sent.")
    if not 200 <= status < 300:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return None
    return model_ids(data)


def resolve_model(requested, available, strict=False):
    """Choose the model to call; returns (model, resolution, note).

    resolution: "exact" (as requested), "latest" (alias resolved), "substituted"
    (requested id is gone, newest of the same family used), "unchecked" (model
    list unavailable, request sent as-is or with the alias fallback).
    """
    alias = canonical_alias(requested)
    if available is None:
        if alias:
            fallback = ALIASES[alias].get("fallback")
            if fallback is None:
                raise UserError(f"Cannot resolve {alias}: model list unavailable. "
                                f"Run models --group {ALIASES[alias]['group']} and retry. No image request sent.")
            return fallback, "unchecked", f"model list unavailable; using fallback {fallback} for {alias}"
        return requested, "unchecked", "model list unavailable; model not verified"
    if alias:
        chosen = latest_for_alias(alias, available)
        if not chosen:
            raise UserError(f"No {alias} model is available to this key; available: {', '.join(available) or 'none'}")
        return chosen, "latest", None
    if requested in available:
        return requested, "exact", None
    info = model_family(requested)
    chosen = newest_in_family(info[0], available) if info else None
    if not chosen and info and info[0] == "gpt-image-{v}-4k":
        chosen = latest_for_alias("image2-4k", available)
    if chosen and not strict:
        return chosen, "substituted", f"{requested} is not available to this key; using {chosen} in the same group"
    hint = f" Closest available: {chosen}." if chosen else ""
    raise UserError(f"Model {requested} is not available to this key.{hint} Available: {', '.join(available) or 'none'}. No request sent.")


def https_url(value):
    u = urlsplit(value)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise UserError("An absolute HTTPS URL without embedded credentials is required")
    return value


def safe_code(data):
    """Pick a short error identifier; never echo provider bodies (prompts, URLs, secrets)."""
    candidates = []
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            candidates += [err.get("status"), err.get("code"), err.get("type")]
        candidates.append(data.get("code"))
    for value in candidates:
        if isinstance(value, (str, int)) and not isinstance(value, bool) \
                and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(value)):
            return str(value)
    return "api_error"


def image_info(data):
    """Validate image bytes; return (mime, ext, size)."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt, size = im.format, im.size
            im.verify()
    except Exception:
        raise UserError("Data is not a readable PNG, JPEG or WebP image") from None
    if fmt not in MIME_EXT:
        raise UserError("Use PNG, JPEG or WebP")
    return MIME_EXT[fmt][0], MIME_EXT[fmt][1], size


def session(direct=False):
    import requests
    s = requests.Session()
    s.trust_env = not direct
    # Retain proxy/CA environment support without adopting unrelated .netrc credentials.
    s.auth = lambda request: request
    # requests' default adapter does not retry failed POSTs.
    return s


def api_call(method, endpoint, key, direct=False, payload=None):
    with session(direct) as s:
        r = s.request(method, API + endpoint, json=payload,
                      headers={"Authorization": "Bearer " + key},
                      timeout=(15, 90), allow_redirects=False)
        status = r.status_code
        if method == "GET" and (status == 408 or status >= 500):
            raise TemporaryQueryError(f"HTTP {status}: task lookup interrupted. Keep the ID and retry status.")
        try:
            data = r.json()
        except ValueError:
            if method == "GET":
                raise UserError(f"HTTP {status}: invalid task response. Keep the task ID and check status again") from None
            if refused(status):
                raise RejectedError(gateway_message(status)) from None
            raise UserError(f"HTTP {status}: non-JSON response; outcome may be unknown") from None
        if not 200 <= status < 300:
            # Do not echo server bodies: they can include prompts, URLs or credentials.
            code = safe_code(data)
            if method == "GET":
                raise UserError(f"HTTP {status}: {code}. Keep the task ID and check status with its original key")
            hint = ""
            if status in (400, 401, 403) and method == "POST":
                hint = "; if this key belongs to another group, run models --group gpt-image to list its models"
            if refused(status):
                raise RejectedError(f"HTTP {status}: {code}; the request was refused and no task was created{hint}")
            raise UserError(f"HTTP {status}: {code}; check provider task/usage records{hint}")
        if not isinstance(data, dict):
            raise UserError("Unexpected response shape; outcome may be unknown")
        return data


def storage():
    if not STORAGE_FILE.exists():
        raise UserError("Local images require private storage: run configure-storage")
    data = json.loads(STORAGE_FILE.read_text(encoding="utf-8"))
    https_url(data["endpoint"])
    return data


def storage_client(config, direct=False):
    import boto3
    from botocore.config import Config
    options = {"signature_version": "s3v4", "retries": {"max_attempts": 1},
               "connect_timeout": 15, "read_timeout": 60,
               "s3": {"addressing_style": "path"}}
    if direct:
        options["proxies"] = {}
    return boto3.client("s3", endpoint_url=config["endpoint"], region_name=config["region"],
                        aws_access_key_id=config["access_key_id"],
                        aws_secret_access_key=config["secret_access_key"],
                        config=Config(**options))


def inspect_image(path):
    from PIL import Image
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise UserError("Image exceeds this helper's 20 MiB limit; resize a copy first")
    with Image.open(path) as im:
        fmt, size = im.format, im.size
        im.verify()
    if fmt not in MIME_EXT:
        raise UserError("Use PNG, JPEG or WebP")
    return MIME_EXT[fmt], size


def session_path(explicit=None):
    """Scope selection to this chat, never the newest file across workspaces."""
    if explicit:
        return Path(explicit).resolve()
    # Codex (CLI and ChatGPT desktop) exports CODEX_THREAD_ID to shell commands;
    # Claude Code exports CLAUDE_CODE_SESSION_ID to its Bash tool.
    thread = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not thread:
        return None
    name = hashlib.sha256(thread.encode("utf-8")).hexdigest()[:24]
    return Path.cwd() / ".apinebula" / "sessions" / (name + ".json")


def remember_result(path, state):
    selected = state.get("session_file")
    if not selected:
        return
    if not state.get("completed_at"):
        state["completed_at"] = datetime.now(timezone.utc).isoformat()
        save(path, state)
    target = Path(selected)
    old = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    if old.get("completed_at", "") > state["completed_at"]:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    save(target, {"latest_state": str(path.resolve()), "completed_at": state["completed_at"]})


def parent_state(args, selected):
    previous = getattr(args, "from_state", None)
    continuing = getattr(args, "continue_latest", False)
    if previous and continuing:
        raise UserError("Choose --continue or --from-state")
    if (previous or continuing) and (args.image or args.image_url):
        raise UserError("Choose an explicit reference or a previous task, not both")
    if continuing:
        if not selected or not selected.exists():
            raise UserError("No completed image selected in this chat; use --from-state for its known task")
        previous = json.loads(selected.read_text(encoding="utf-8")).get("latest_state")
        if not previous:
            raise UserError("This chat has no latest completed task")
    if not previous:
        return None
    path = Path(previous).resolve()
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("phase") != "completed":
        raise UserError("The selected parent task is not completed")
    if state.get("provider") in SYNC_GROUPS:
        # Synchronous results have no provider task; the local file is the source.
        if not state.get("output"):
            raise UserError("The selected parent has no downloaded image")
    elif not re.fullmatch(r"task_[A-Za-z0-9_-]+", state.get("task_id", "")):
        raise UserError("The selected parent task is not completed")
    return path, state


def parent_local_image(parent):
    """Return a verified local copy of a completed parent image."""
    path, state = parent
    image = path.parent / state.get("output", "")
    if not state.get("output") or not image.is_file():
        raise UserError("Parent image file is missing locally; locate it and pass --image explicitly")
    inspect_image(image)
    return image


def parent_image_url(state, key, direct):
    result = api_call("GET", "/" + state["task_id"] + "?detail=true", key, direct)
    items = result.get("detail", {}).get("data", [])
    if result.get("status") != "completed" or len(items) != 1 or not items[0].get("download_url"):
        raise UserError("Parent download URL unavailable; keep its local image and do not silently start a text-only generation")
    return https_url(items[0]["download_url"])


def tmpfiles_direct_url(value):
    u = urlsplit(value)
    if (u.scheme not in ("http", "https") or u.netloc != "tmpfiles.org"
            or u.query or u.fragment
            or not re.fullmatch(r"/(?:dl/)?[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+/[A-Za-z0-9_-]+)?/[A-Za-z0-9_.-]+", u.path)
            or any(part in (".", "..") for part in u.path.split("/"))):
        raise UserError("Unexpected temporary upload URL")
    path = u.path
    # Numeric legacy pages have a deterministic /dl/ counterpart. New opaque
    # page IDs require the download link actually served by the provider.
    if not path.startswith("/dl/") and path.split("/")[1].isdigit():
        path = "/dl" + path
    return "https://tmpfiles.org" + path


class DownloadLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.extend(value for key, value in attrs if key == "href" and value)


def verify_tmpfiles(client, value, image):
    url = tmpfiles_direct_url(value)
    identity = urlsplit(value).path.removeprefix("/dl/").strip("/").split("/")[-2:]
    for attempt in range(2):
        with client.get(url, stream=True, timeout=(15, 30), allow_redirects=False) as check:
            check.raise_for_status()
            if check.is_redirect:
                raise UserError("Temporary reference redirected unexpectedly")
            body = bytearray()
            for block in check.iter_content(65536):
                body.extend(block)
                if len(body) > MAX_IMAGE_BYTES:
                    raise UserError("Temporary reference exceeds the image limit")
        if hashlib.sha256(body).digest() == hashlib.sha256(image.read_bytes()).digest():
            return url
        if attempt or len(body) > 1024 * 1024:
            break
        parser = DownloadLinks()
        parser.feed(body.decode("utf-8", errors="replace"))
        candidates = []
        for link in parser.links:
            try:
                candidate = tmpfiles_direct_url(urljoin(url, link))
            except (UserError, ValueError):
                continue
            parts = urlsplit(candidate).path.split("/")
            if parts[1] == "dl" and parts[-2:] == identity:
                candidates.append(candidate)
        if not candidates:
            break
        url = candidates[0]
    raise UserError("Temporary URL does not return the original image; no image task submitted")


def upload_tmpfiles(image, mime, ext, direct=False, *, cached=None, checkpoint=None):
    """Reuse a known upload page; verify its bytes before any generation POST."""
    with session(direct) as s:
        if cached:
            value = cached["page"]
            metadata = {"provider": "tmpfiles", "expires_at": cached["expires_at"]}
            if datetime.fromisoformat(metadata["expires_at"]) <= datetime.now(timezone.utc):
                raise UserError("Cached reference expired; no image task submitted")
        else:
            with image.open("rb") as f:
                r = s.post("https://tmpfiles.org/api/v1/upload",
                           files={"file": (uuid.uuid4().hex + ext, f, mime)},
                           data={"expire": "3600"}, timeout=(15, 90), allow_redirects=False)
            r.raise_for_status()
            data = r.json()
            if data.get("status") != "success":
                raise UserError("Temporary upload failed; no image task submitted")
            value = data.get("data", {}).get("url", "")
            tmpfiles_direct_url(value)
            metadata = {"provider": "tmpfiles", "expires_at": (datetime.now(timezone.utc)
                        + timedelta(hours=1)).isoformat()}
            if checkpoint:
                checkpoint({"page": value, "expires_at": metadata["expires_at"]})
        return verify_tmpfiles(s, value, image), metadata


def remember_requested(state, args):
    requested = getattr(args, "model_requested", None)
    if requested and requested != args.model:
        state["model_requested"] = requested


def choose_model(args):
    """Turn --model (id, alias or nothing) into a model this key can call, before any paid request."""
    requested = getattr(args, "model", None)
    if not requested and (getattr(args, "continue_latest", False) or getattr(args, "from_state", None)):
        # Follow-up edits stay on the parent's model (or its successor) unless one is chosen.
        parent = parent_state(args, session_path(getattr(args, "session_file", None)))
        if parent and parent[1].get("model"):
            requested = parent[1]["model"]
    requested = requested_model(requested)
    group = group_for(requested)
    get_key(group)  # missing or malformed keys stop here, before anything is sent
    available = list_models(group, getattr(args, "direct", False))
    model, resolution, note = resolve_model(requested, available, getattr(args, "strict_model", False))
    if group_for(model) != group:
        raise UserError(f"Model {model} does not belong to the {group} group")
    args.model = model
    args.model_requested = requested
    if resolution != "exact":
        info = {"model": model, "requested": requested, "resolution": resolution}
        if note:
            info["note"] = note
        emit(**info)


def submit(args):
    choose_model(args)
    group = group_for(args.model)
    if group in SYNC_GROUPS:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        with task_lock(args.out_dir):
            submit_sync_locked(args, group)
        return
    if getattr(args, "aspect_ratio", None) or getattr(args, "image_size", None):
        raise UserError("--aspect-ratio and --image-size apply to nanobanana (gemini-*) models only")
    if not getattr(args, "quality", None):
        args.quality = "high"
    # Validate the storage choice before reserving an output directory.
    if getattr(args, "upload_provider", "tmpfiles") == "s3" and args.image:
        storage()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with task_lock(args.out_dir):
        phase = submit_locked(args)
    if getattr(args, "wait", 0) and phase != "failed":
        status(argparse.Namespace(state=args.out_dir / "state.json", direct=args.direct, wait=args.wait))


def submit_locked(args):
    key = get_key("gpt-image")
    prompt = args.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise UserError("Prompt file is empty")
    urls = [https_url(u) for u in args.image_url]
    images = [(p, inspect_image(p)[0]) for p in args.image]
    provider = getattr(args, "upload_provider", None) or "tmpfiles"
    cfg = storage() if images and provider == "s3" else None
    selected = session_path(getattr(args, "session_file", None))
    parent = parent_state(args, selected)
    if parent and parent[1].get("provider") in SYNC_GROUPS:
        # No APINebula task URL exists; uploading the local copy needs the
        # user's tmpfiles consent, so make the agent choose it explicitly.
        image = parent[0].parent / parent[1].get("output", "")
        raise UserError(f"Parent has no async task URL. Keep its synchronous model, or pass --image \"{image}\" (uploads to tmpfiles.org; needs user consent)")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir / "state.json"
    state = {"version": 2, "provider": "gpt-image", "phase": "preparing", "model": args.model, "uploads": []}
    remember_requested(state, args)
    if selected:
        state["session_file"] = str(selected.resolve())
    if parent:
        state["parent_state"] = str(parent[0])
    # Reservation remains after an uncertain failure, preventing duplicate billing.
    with path.open("x", encoding="utf-8") as f:
        json.dump(state, f)
    (args.out_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    recovery_path = args.out_dir / "resume.json"
    recovery = {"quality": args.quality, "images": [str(p.resolve()) for p, _ in images],
                "sha256": [hashlib.sha256(p.read_bytes()).hexdigest() for p, _ in images],
                "cached": {}}
    if images and provider == "tmpfiles" and not urls and not parent:
        private_file(recovery_path, json.dumps(recovery))
    if parent:
        urls.append(parent_image_url(parent[1], key, args.direct))
    if images and provider == "tmpfiles":
        state["phase"] = "reference_uploading"
        save(path, state)
        for index, (image, (mime, ext)) in enumerate(images):
            if recovery_path.exists():
                def checkpoint(item, index=index):
                    recovery["cached"][str(index)] = item
                    private_file(recovery_path, json.dumps(recovery))
                url, upload = upload_tmpfiles(image, mime, ext, args.direct, checkpoint=checkpoint)
            else:
                url, upload = upload_tmpfiles(image, mime, ext, args.direct)
            urls.append(url)
            state["uploads"].append(upload)
            save(path, state)
    elif images:
        client = storage_client(cfg, args.direct)
        for image, (mime, ext) in images:
            object_key = "codex-image-reference/" + uuid.uuid4().hex + ext
            upload = {"endpoint": cfg["endpoint"], "bucket": cfg["bucket"], "key": object_key}
            state["uploads"].append(upload)
            save(path, state)
            with image.open("rb") as f:
                client.put_object(Bucket=cfg["bucket"], Key=object_key, Body=f, ContentType=mime)
            url = client.generate_presigned_url("get_object", Params={"Bucket": cfg["bucket"],
                                               "Key": object_key}, ExpiresIn=86400)
            urls.append(https_url(url))
    return submit_ready(path, state, prompt, args.quality, urls, key, args.direct)


def task_phase(result, default="unknown"):
    phase = result.get("status", default)
    return phase if phase in ("queued", "in_progress", "completed", "failed") else "unknown"


def submit_ready(path, state, prompt, quality, urls, key, direct):
    payload = {"model": state["model"], "prompt": prompt, "quality": quality,
               "response_format": "url"}
    if urls:
        payload["images"] = [{"image_url": u} for u in urls]
    state.update(phase="submission_outcome_unknown", submission_started_at=datetime.now(timezone.utc).isoformat())
    save(path, state)
    recovery = path.parent / "resume.json"
    if recovery.exists():
        recovery.unlink()
    try:
        result = api_call("POST", "/edits" if urls else "/generations", key, direct, payload)
    except RejectedError as exc:
        # A 4xx refusal creates no task, so the outcome is known: record it as failed.
        state.update(phase="failed", error=str(exc)[:400])
        save(path, state)
        raise
    task = result.get("task_id") or result.get("id")
    if not isinstance(task, str) or not re.fullmatch(r"task_[A-Za-z0-9_-]+", task):
        raise UserError("No valid task ID; keep state and check provider records before resubmitting")
    state.update(task_id=task, phase=task_phase(result, "queued"))
    save(path, state)
    emit(task_id=task, status=state["phase"], model=state["model"], state_file=str(path.resolve()))
    return state["phase"]


def fetch_reference(url, direct=False):
    """Download an online reference for synchronous input; no credentials are sent."""
    url = https_url(url)
    with session(direct) as s:
        for _ in range(6):
            r = s.get(url, stream=True, timeout=(15, 60), allow_redirects=False)
            if r.is_redirect:
                url = https_url(urljoin(url, r.headers["Location"]))
                r.close()
                continue
            r.raise_for_status()
            body = bytearray()
            with r:
                for block in r.iter_content(65536):
                    body.extend(block)
                    if len(body) > MAX_IMAGE_BYTES:
                        raise UserError("Online reference exceeds the 20 MiB limit")
            break
        else:
            raise UserError("Too many reference redirects")
    data = bytes(body)
    return data, image_info(data)[0]


def local_reference(path, keep_format=False):
    """Optionally optimize a local reference in memory, without touching the original."""
    from PIL import Image

    with path.open("rb") as f:
        data = f.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise UserError("Image exceeds this helper's 20 MiB limit; resize a copy first")
    mime, _, (width, height) = image_info(data)
    # Byte 24 of a validated PNG is the IHDR bit depth. Pillow can expose
    # 16-bit truecolor PNGs as RGB, so checking the Pillow mode alone is insufficient.
    if keep_format or mime != "image/png" or data[24] != 8 or width * height > 4096 ** 2:
        return data, mime
    try:
        with Image.open(io.BytesIO(data)) as im:
            if (im.mode not in ("RGB", "L") or im.get_format_mimetype() != "image/png"
                    or any(key in im.info for key in ("transparency", "icc_profile", "gamma", "chromaticity", "exif"))):
                return data, mime
            with io.BytesIO() as buf:
                im.save(buf, "JPEG", quality=92, subsampling=0, optimize=True)
                if buf.tell() < len(data):
                    return buf.getvalue(), "image/jpeg"
    except (OSError, ValueError):
        # Compression is optional; keep the validated source on codec errors.
        pass
    return data, mime


def sync_hint(status_code, group):
    if status_code in (401, 403):
        return f"; check the {group} group and token model allowlist (models --group {group})"
    if status_code in (400, 404):
        return f"; the model may be unavailable for this key (models --group {group})"
    if status_code == 429:
        return "; rate limit or quota reached, check the provider console"
    return ""


def sync_unknown(path, state, started, stage, reason, message, http_status=None):
    diagnostic = {"stage": stage, "reason": reason, "elapsed_seconds": round(monotonic() - started, 2)}
    if http_status is not None:
        diagnostic["http_status"] = http_status
    state["diagnostic"] = diagnostic
    save(path, state)
    return SyncOutcomeUnknown(message, diagnostic, path)


def sync_transport_failure(exc):
    from requests import exceptions
    from urllib3.exceptions import ReadTimeoutError

    if isinstance(exc, exceptions.ProxyError):
        return "proxy_error", "Proxy connection failed"
    if isinstance(exc, exceptions.SSLError):
        return "tls_error", "TLS connection failed"
    if isinstance(exc, exceptions.ConnectTimeout):
        return "connect_timeout", "Connection setup timed out"
    # Requests wraps urllib3 timeouts while consuming the body in ConnectionError.
    if isinstance(exc, exceptions.ReadTimeout) or any(isinstance(arg, ReadTimeoutError) for arg in exc.args):
        return "read_timeout", "Timed out waiting for response data"
    if isinstance(exc, exceptions.ChunkedEncodingError):
        return "incomplete_response", "Response body was interrupted"
    if isinstance(exc, exceptions.ConnectionError):
        return "connection_error", "Connection interrupted"
    return "request_error", "Request interrupted"


def submit_sync_locked(args, group):
    """Both synchronous APIs return the image in a single, non-retryable POST."""
    ratio = getattr(args, "aspect_ratio", None)
    size = getattr(args, "image_size", None)
    quality = getattr(args, "quality", None)
    if getattr(args, "upload_provider", None):
        raise UserError(f"{group} sends references directly; omit --upload-provider")
    if group == "image2-4k":
        if quality not in (None, "high") or ratio or size:
            raise UserError("image2-4k uses 3840x2160 and high quality; omit --aspect-ratio and --image-size")
    else:
        if quality:
            raise UserError("--quality applies to GPT models; nanobanana uses --image-size 1K|2K|4K")
        if ratio and ratio not in ASPECT_RATIOS:
            raise UserError("Unsupported --aspect-ratio")
        if size and size not in IMAGE_SIZES:
            raise UserError("Use --image-size 1K, 2K or 4K")
    key = get_key(group)
    prompt = args.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise UserError("Prompt file is empty")
    path = args.out_dir / "state.json"
    if path.exists():
        raise FileExistsError(str(path))
    selected = session_path(getattr(args, "session_file", None))
    parent = parent_state(args, selected)
    keep_format = group == "image2-4k" or getattr(args, "keep_reference_format", False)
    refs = []
    for image in args.image:
        refs.append(local_reference(image, keep_format))
    for url in args.image_url:
        refs.append(fetch_reference(url, args.direct))
    if parent:
        refs.append(local_reference(parent_local_image(parent), keep_format))
    image_config = {}
    if ratio:
        image_config["aspectRatio"] = ratio
    if size:
        image_config["imageSize"] = size
    state = {"version": 2, "provider": group, "phase": "preparing", "model": args.model,
             "uploads": [], "references": len(refs)}
    remember_requested(state, args)
    if group == "image2-4k":
        state["requested_size"] = list(FOUR_K_SIZE)
    elif image_config:
        state["image_config"] = image_config
    if selected:
        state["session_file"] = str(selected.resolve())
    if parent:
        state["parent_state"] = str(parent[0])
    with path.open("x", encoding="utf-8") as f:
        json.dump(state, f)
    (args.out_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    if group == "image2-4k":
        submit_4k(args, path, state, prompt, key, refs)
        return
    parts = [{"text": prompt}] + [
        {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode("ascii")}}
        for data, mime in refs]
    config = {"responseModalities": ["IMAGE"]}
    if image_config:
        config["imageConfig"] = image_config
    payload = {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}
    data = sync_post(args, path, state, key, GEMINI_API + args.model + ":generateContent", 300, json=payload)
    finish_gemini(path, state, data)


def sync_post(args, path, state, key, url, timeout, **body):
    from requests.exceptions import RequestException

    state.update(phase="submission_outcome_unknown", submission_started_at=datetime.now(timezone.utc).isoformat())
    save(path, state)
    started = monotonic()
    stage = "waiting_for_headers"
    code = None
    try:
        with session(args.direct) as s:
            # Keep the request synchronous but read headers separately from the image body.
            with closing(s.post(url, **body,
                                headers={"Authorization": "Bearer " + key},
                                timeout=(15, timeout), allow_redirects=False, stream=True)) as r:
                code = r.status_code
                stage = "reading_body"
                # A 408/5xx or unexpected HTTP status does not prove generation was rejected.
                # Do not consume or retain the body of these responses.
                if not (200 <= code < 300 or refused(code)):
                    raise sync_unknown(path, state, started, "http_response", "unexpected_http_status",
                                         f"HTTP {code} from generation endpoint", code)
                try:
                    data = r.json()
                except ValueError:
                    data = None
    except RequestException as exc:
        reason, message = sync_transport_failure(exc)
        raise sync_unknown(path, state, started, stage, reason, message, code) from None
    if refused(code):
        if data is None:
            state.update(phase="failed", error=f"HTTP {code}: gateway_rejected")
            save(path, state)
            raise UserError(gateway_message(code))
        state.update(phase="failed", error=f"HTTP {code}: {safe_code(data)}")
        save(path, state)
        raise UserError(state["error"] + sync_hint(code, state["provider"]) + ". No request resubmitted.")
    if not isinstance(data, dict):
        raise sync_unknown(path, state, started, "reading_body", "invalid_response",
                             "Invalid response from generation endpoint", code)
    return data


def submit_4k(args, path, state, prompt, key, refs):
    # Prefer inline results: a synchronous task has no ID to recover a lost CDN URL.
    payload = {"model": args.model, "prompt": prompt, "quality": "high", "size": "%dx%d" % FOUR_K_SIZE,
               "response_format": "b64_json"}
    if refs:
        payload["input_fidelity"] = "high"
        extensions = dict(MIME_EXT.values())
        files = [("image", (f"reference-{i}" + extensions[mime], raw, mime))
                 for i, (raw, mime) in enumerate(refs, 1)]
        data = sync_post(args, path, state, key, IMAGES_API + "edits", 1800, data=payload, files=files)
    else:
        data = sync_post(args, path, state, key, IMAGES_API + "generations", 1800, json=payload)
    items = data.get("data")
    item = items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else {}
    encoded, url = item.get("b64_json"), item.get("url")
    if isinstance(encoded, str) and encoded:
        output, size = save_inline_image(path, state, encoded)
    elif isinstance(url, str) and url:
        try:
            output, size = download(url, path.parent, args.direct)
        except Exception:
            state.update(phase="failed", error="download_failed")
            save(path, state)
            raise UserError("4K generation returned a URL but download failed. Check provider records. "
                            "The request may be billed. No request resubmitted.") from None
    else:
        state.update(phase="failed", error="no_image")
        save(path, state)
        raise UserError("No 4K image returned. Check provider usage. No request resubmitted.")
    if tuple(size) != FOUR_K_SIZE:
        state["warning"] = "Actual dimensions differ from the requested 3840x2160"
    complete_sync(path, state, output, size, len(items))


def finish_gemini(path, state, data):
    candidates = data.get("candidates") or []
    first = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
    parts = (first.get("content") or {}).get("parts") or []
    blobs = [p.get("inlineData") or p.get("inline_data") for p in parts if isinstance(p, dict)]
    blobs = [b for b in blobs if isinstance(b, dict) and isinstance(b.get("data"), str)]
    finish = safe_code({"code": first.get("finishReason")})
    usage = {k: v for k, v in (data.get("usageMetadata") or {}).items()
             if k in ("promptTokenCount", "candidatesTokenCount", "totalTokenCount") and isinstance(v, int)}
    if usage:
        state["usage"] = usage
    if not blobs:
        block = safe_code({"code": (data.get("promptFeedback") or {}).get("blockReason")})
        state.update(phase="failed", error="no_image", finish_reason=finish, block_reason=block)
        save(path, state)
        emit(status="failed", finish_reason=finish, block_reason=block,
             state_file=str(path.resolve()),
             message="The provider answered without an image (it may still be billed). No request resubmitted.")
        return
    output, size = save_inline_image(path, state, blobs[0]["data"])
    state["finish_reason"] = finish
    complete_sync(path, state, output, size, len(blobs))


def save_inline_image(path, state, encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        _, ext, size = image_info(raw)
    except (ValueError, UserError):
        state.update(phase="failed", error="invalid_image")
        save(path, state)
        raise UserError("Returned image data is invalid; no request resubmitted") from None
    output = path.parent / ("image" + ext)
    if output.exists():
        raise UserError("Output exists; inspect it before replacing")
    temp = path.parent / "download.part"
    temp.write_bytes(raw)
    temp.replace(output)
    return output, size


def complete_sync(path, state, output, size, count):
    state.update(phase="completed", output=output.name, size=list(size))
    save(path, state)
    remember_result(path, state)
    emit(status="completed", image=str(output.resolve()), size=list(size), model=state["model"],
         images_returned=count, state_file=str(path.resolve()), **sync_metadata(state))


def sync_metadata(state):
    return {k: state[k] for k in ("requested_size", "warning") if k in state}


def status_sync(args, state):
    """Synchronous results are final; nothing can be queried at the provider."""
    phase = state.get("phase")
    if phase == "completed" and state.get("output"):
        existing = args.state.parent / state["output"]
        if not existing.exists():
            raise UserError("Completed image is missing locally; synchronous results cannot be downloaded again")
        inspect_image(existing)
        remember_result(args.state, state)
        emit(status="completed", image=str(existing.resolve()), size=state.get("size"),
             model=state.get("model"), **sync_metadata(state))
        return "completed"
    if phase == "failed":
        emit(status="failed", error=state.get("error"), message="No new request submitted.")
        return "failed"
    raise UserError("Synchronous requests have no task ID, so this outcome is unknown; check provider usage records and do not resubmit blindly")


@contextmanager
def task_lock(directory):
    lock = directory / "resume.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise UserError("Submission or recovery already active or interrupted; check that no process is running before removing resume.lock") from None
    os.close(fd)
    try:
        yield
    finally:
        lock.unlink()


def resume(args):
    with task_lock(args.state.parent):
        resume_locked(args)


def resume_locked(args):
    state = json.loads(args.state.read_text(encoding="utf-8"))
    if state.get("provider") in SYNC_GROUPS:
        raise UserError("Resume applies only to asynchronous gpt-image tmpfiles uploads")
    if state.get("task_id") or state.get("phase") not in ("preparing", "reference_uploading"):
        raise UserError("Resume is only for confirmed pre-submission failures; use status for saved tasks")
    recovery_path = args.state.parent / "resume.json"
    if not recovery_path.exists():
        raise UserError("No resumable local-reference checkpoint; retain state and inspect the original failure")
    recovery = json.loads(recovery_path.read_text(encoding="utf-8"))
    images = [Path(p) for p in recovery["images"]]
    if [hashlib.sha256(p.read_bytes()).hexdigest() for p in images] != recovery["sha256"]:
        raise UserError("Reference image changed since original submission")
    urls, uploads = [], []
    for index, image in enumerate(images):
        mime, ext = inspect_image(image)[0]
        def checkpoint(item, index=index):
            recovery["cached"][str(index)] = item
            private_file(recovery_path, json.dumps(recovery))
        url, metadata = upload_tmpfiles(image, mime, ext, args.direct,
                                      cached=recovery["cached"].get(str(index)), checkpoint=checkpoint)
        urls.append(url)
        uploads.append(metadata)
    state["uploads"] = uploads
    save(args.state, state)
    prompt = (args.state.parent / "prompt.txt").read_text(encoding="utf-8")
    submit_ready(args.state, state, prompt, recovery["quality"], urls, get_key(), args.direct)


def download(url, directory, direct=False):
    """No API or storage credentials are sent to the image CDN."""
    from PIL import Image
    temp = directory / "download.part"
    https_url(url)
    with session(direct) as s:
        # Follow HTTPS redirects manually; every hop is validated.
        for _ in range(6):
            r = s.get(url, stream=True, timeout=(15, 90), allow_redirects=False)
            if r.is_redirect:
                from urllib.parse import urljoin
                url = https_url(urljoin(url, r.headers["Location"]))
                r.close()
                continue
            r.raise_for_status()
            with r, temp.open("wb") as f:
                total = 0
                for block in r.iter_content(65536):
                    total += len(block)
                    if total > 100 * 1024 * 1024:
                        raise UserError("Downloaded image exceeds 100 MiB")
                    f.write(block)
            break
        else:
            raise UserError("Too many image redirects")
    with Image.open(temp) as im:
        fmt, size = im.format, im.size
        im.verify()
    if fmt not in MIME_EXT:
        raise UserError("Unexpected image format; inspect download.part")
    output = directory / ("image" + MIME_EXT[fmt][1])
    if output.exists():
        raise UserError("Output exists; inspect it before replacing")
    temp.replace(output)
    return output, size


def status_once(args):
    state = json.loads(args.state.read_text(encoding="utf-8"))
    if state.get("provider") in SYNC_GROUPS:
        return status_sync(args, state)
    task = state.get("task_id", "")
    if not task and state.get("phase") == "failed":
        emit(status="failed", error=state.get("error"), message="The request was refused. Check the cause before considering a new submission.")
        return "failed"
    if not re.fullmatch(r"task_[A-Za-z0-9_-]+", task):
        raise UserError("No task ID saved; inspect provider task/usage records, do not resubmit blindly")
    if state.get("phase") == "completed" and state.get("output"):
        existing = args.state.parent / state["output"]
        if existing.exists():
            inspect_image(existing)
            remember_result(args.state, state)
            emit(status="completed", image=str(existing.resolve()), size=state.get("size"), model=state.get("model"))
            return "completed"
    result = api_call("GET", "/" + task + "?detail=true", get_key(), args.direct)
    state["phase"] = task_phase(result)
    save(args.state, state)
    if state["phase"] == "completed":
        if state.get("output"):
            existing = args.state.parent / state["output"]
            if existing.exists():
                remember_result(args.state, state)
                emit(status="completed", image=str(existing.resolve()), size=state.get("size"), model=state.get("model"))
                return "completed"
        items = result.get("detail", {}).get("data", [])
        if len(items) != 1 or not items[0].get("download_url"):
            raise UserError("Completed task lacks one download URL; retain ID and query again")
        output, size = download(items[0]["download_url"], args.state.parent, args.direct)
        state.update(output=output.name, size=list(size))
        save(args.state, state)
        remember_result(args.state, state)
        emit(status="completed", image=str(output.resolve()), size=size, model=state.get("model"))
    elif state["phase"] == "failed":
        emit(status="failed", task_id=task, message="Provider reported failure; check its task details. No new request submitted.")
    else:
        emit(status=state["phase"], task_id=task)

    return state["phase"]


def status(args):
    wait = getattr(args, "wait", 0)
    interval = getattr(args, "interval", 10)
    if not 0 <= wait <= 50 or not 5 <= interval <= 30:
        raise UserError("Use --wait 0..50 seconds and --interval 5..30 seconds")
    deadline = monotonic() + wait
    retried = False
    while True:
        try:
            phase = status_once(args)
        except TemporaryQueryError:
            if retried or monotonic() + interval > deadline:
                raise
            retried = True
            sleep(interval)
            continue
        remaining = deadline - monotonic()
        if phase in ("completed", "failed") or remaining <= 0:
            return
        sleep(min(interval, remaining))


def cleanup(args):
    state = json.loads(args.state.read_text(encoding="utf-8"))
    if state.get("phase") not in ("completed", "failed"):
        raise UserError("Keep references until the task is completed or failed")
    uploads = state.get("uploads", [])
    if not uploads:
        emit(deleted=0)
        return
    temporary = [u for u in uploads if u.get("provider") == "tmpfiles"]
    private = [u for u in uploads if u.get("provider", "s3") == "s3"]
    if len(temporary) + len(private) != len(uploads):
        raise UserError("Unknown upload provider in state")
    if not private:
        emit(deleted=0, temporary_references=len(temporary), message="Temporary files expire automatically; no immediate-delete API is available")
        return
    cfg = storage()
    for item in private:
        if (item["endpoint"], item["bucket"]) != (cfg["endpoint"], cfg["bucket"]):
            raise UserError("Storage configuration differs from this task; clean up in the original bucket")
        if not re.fullmatch(r"codex-image-reference/[0-9a-f]{32}\.(png|jpg|webp)", item["key"]):
            raise UserError("Unexpected object key in state")
    client = storage_client(cfg, args.direct)
    for item in private:
        client.delete_object(Bucket=item["bucket"], Key=item["key"])
    state["uploads"] = temporary
    save(args.state, state)
    emit(deleted=len(private), temporary_references=len(temporary))


def configure_key(group="gpt-image"):
    raw = getpass.getpass(f"APINebula {group} group API Key (hidden): ")
    key, cleaned = clean_key(raw, group, "the pasted text")
    target = GROUPS[group]["file"]
    private_file(target, key + "\n")
    result = {"configured": True, "group": group, "file": str(target), "length": len(key)}
    if cleaned:
        result["removed"] = "terminal paste markers"
    if os.environ.get(GROUPS[group]["env"]):
        result["warning"] = f"{GROUPS[group]['env']} is set and overrides this file"
    emit(**result)


def ping(args):
    """Connectivity check without any key; creates nothing."""
    result = {}
    with session(args.direct) as s:
        for host in (BASE, IMAGE_BASE):
            try:
                result[host] = s.get(host, timeout=(5, 10), allow_redirects=False).status_code
            except Exception as exc:
                result[host] = type(exc).__name__
    emit(reachable={k: isinstance(v, int) for k, v in result.items()}, detail=result)


def models(args):
    """List the models this group's key can call; read-only, creates no task."""
    key = get_key(args.group)
    with session(args.direct) as s:
        r = s.get(MODELS_API, headers={"Authorization": "Bearer " + key},
                  timeout=(15, 60), allow_redirects=False)
        code = r.status_code
        try:
            data = r.json()
        except ValueError:
            data = None
    if data is None:
        if refused(code):
            raise UserError(gateway_message(code))
        raise UserError(f"HTTP {code}: non-JSON response")
    if not 200 <= code < 300:
        hint = "; the key is invalid or revoked" if code == 401 else ""
        raise UserError(f"HTTP {code}: {safe_code(data)}{hint}")
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise UserError("Invalid model list")
    ids = model_ids(data)
    latest = {alias: latest_for_alias(alias, ids)
              for alias, spec in ALIASES.items() if spec["group"] == args.group}
    default_alias = GROUPS[args.group]["default_alias"]
    emit(group=args.group, models=ids, latest=latest, default_alias=default_alias,
         default_model=latest.get(default_alias), default_available=bool(latest.get(default_alias)))


def configure_storage():
    cfg = {"endpoint": https_url(input("S3-compatible HTTPS endpoint: ").strip()),
           "region": input("Region (e.g. auto for R2): ").strip(),
           "bucket": input("Private bucket name: ").strip(),
           "access_key_id": getpass.getpass("Storage access key ID (hidden): ").strip(),
           "secret_access_key": getpass.getpass("Storage secret access key (hidden): ").strip()}
    if not all(cfg.values()):
        raise UserError("All storage fields are required")
    private_file(STORAGE_FILE, json.dumps(cfg))
    emit(configured=True, file=str(STORAGE_FILE))


def cli_group(value):
    # Preserve the existing key file, environment variable and CLI spelling.
    return "gpt-image" if value == "gpt-image-2-1k" else value


def main_with_args(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    k = sub.add_parser("configure-key")
    sub.add_parser("configure-storage")
    g = sub.add_parser("models", help="List models available to a group's key (read-only)")
    for command in (k, g):
        command.add_argument("--group", type=cli_group, choices=sorted(GROUPS), default="gpt-image",
                             help="gpt-image also accepts gpt-image-2-1k")
    g.add_argument("--direct", action="store_true")
    n = sub.add_parser("ping", help="Check network reachability without a key")
    n.add_argument("--direct", action="store_true")
    s = sub.add_parser("submit")
    s.add_argument("--prompt-file", type=Path, required=True)
    s.add_argument("--out-dir", type=Path, required=True)
    s.add_argument("--model", help="Alias gpt-image | image2-4k | nanobanana | nanobanana-pro (newest available "
                   "model of that family) or an exact model id; default: APINEBULA_DEFAULT_MODEL, "
                   "else the configured group's alias")
    s.add_argument("--wait", type=int, choices=range(51), default=0, metavar="0..50",
                   help="After saving an async task ID, poll and download for up to this many seconds")
    s.add_argument("--strict-model", action="store_true",
                   help="Fail instead of using the newest same-family model when the exact id is gone")
    s.add_argument("--quality", choices=["low", "medium", "high", "auto"],
                   help="gpt-image (default high), image2-4k requires high")
    s.add_argument("--aspect-ratio", choices=ASPECT_RATIOS, help="nanobanana only")
    s.add_argument("--image-size", choices=IMAGE_SIZES, help="nanobanana only")
    s.add_argument("--image", type=Path, action="append", default=[])
    s.add_argument("--image-url", action="append", default=[])
    s.add_argument("--keep-reference-format", action="store_true",
                   help="Send local nanobanana references unchanged; disable PNG-to-JPEG optimization")
    s.add_argument("--upload-provider", choices=["s3", "tmpfiles"],
                   help="Async GPT references only (default: tmpfiles, expires after 1 hour)")
    previous = s.add_mutually_exclusive_group()
    previous.add_argument("--continue", dest="continue_latest", action="store_true")
    previous.add_argument("--from-state", type=Path)
    s.add_argument("--session-file", type=Path)
    s.add_argument("--direct", action="store_true")
    for name in ("status", "cleanup", "resume"):
        s = sub.add_parser(name)
        s.add_argument("--state", type=Path, required=True)
        s.add_argument("--direct", action="store_true")
        if name == "status":
            s.add_argument("--wait", type=int, default=0, help="Poll for up to 50 seconds; never resubmits")
            s.add_argument("--interval", type=int, default=10)
    args = p.parse_args(argv)
    try:
        if args.command == "configure-key":
            configure_key(args.group)
        elif args.command == "configure-storage":
            configure_storage()
        else:
            globals()[args.command](args)
        return 0
    except SyncOutcomeUnknown as exc:
        emit(error=str(exc), diagnostic=exc.diagnostic, state_file=exc.state_file)
        return 1
    except UserError as exc:
        # Controlled messages contain no provider response bodies or secrets.
        emit(error=str(exc))
        return 1
    except Exception as exc:
        # Network exceptions may embed signed URLs. Report only the class.
        emit(error=type(exc).__name__, message="Operation interrupted. Keep state.json; use status for saved tasks. Check local setup/network; do not blindly submit again.")
        return 1


def main():
    return main_with_args()


if __name__ == "__main__":
    sys.exit(main())
