import os
import re
from collections import defaultdict
from pathlib import Path

FILE_EXTENSIONS = {
    ".lua", ".js", ".ts", ".jsx", ".tsx", ".json", ".cfg", ".config", ".txt", ".md",
    ".env", ".xml", ".yml", ".yaml", ".ini", ".toml",
}
SKIP_FOLDERS = {"node_modules", ".git", "__pycache__", "cache", ".idea", ".vscode"}
WEBHOOK_PATTERN = re.compile(
    rb"https?://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d{17,20})/([\w-]{50,})",
    re.IGNORECASE,
)


def webhook_id(url):
    return int(re.search(r"/webhooks/(\d+)/", url).group(1))


def resource_name(base, path):
    parts = list(path.relative_to(base).parts[:-1])
    if "resources" in parts:
        parts = parts[parts.index("resources") + 1:]
    for part in parts:
        if not (part.startswith("[") and part.endswith("]")):
            return part
    return parts[-1].strip("[]") if parts else "server"


def scan(base):
    """Returns {resource: {url: [files]}} and the number of files that were read."""
    base = Path(base).resolve()
    found = defaultdict(lambda: defaultdict(list))
    files_read = 0
    for root, folders, files in os.walk(base):
        folders[:] = [name for name in folders if name.lower() not in SKIP_FOLDERS]
        for name in files:
            path = Path(root) / name
            if path.suffix.lower() not in FILE_EXTENSIONS and name.lower() != ".env":
                continue
            try:
                content = path.read_bytes()
            except OSError as error:
                print(f"Could not read {path}: {error}")
                continue
            files_read += 1
            for url in {match.group(0).decode("ascii") for match in WEBHOOK_PATTERN.finditer(content)}:
                found[resource_name(base, path)][url].append(path)
    return {resource: dict(urls) for resource, urls in found.items()}, files_read


def replace_webhooks(base, path, new_urls, backup_folder):
    """Swaps the URLs in one file and keeps a copy of the original. Returns the number of replacements."""
    # Bytes, not text: FiveM scripts come in every encoding, and re-encoding would damage them.
    original = path.read_bytes()
    count = 0

    def swap(match):
        nonlocal count
        new = new_urls.get(match.group(0).decode("ascii"))
        if new is None:
            return match.group(0)
        count += 1
        return new.encode("ascii")

    changed = WEBHOOK_PATTERN.sub(swap, original)
    if count:
        backup = Path(backup_folder) / path.relative_to(Path(base).resolve())
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(original)
        path.write_bytes(changed)
    return count


def channel_name(resource):
    name = re.sub(r"[\s_]+", "-", resource.lower())
    name = re.sub(r"[^a-z0-9-]", "", name)
    # Discord rejects webhook names that contain these two words.
    name = name.replace("discord", "disc").replace("clyde", "assistant")
    name = re.sub(r"-+", "-", name).strip("-")
    return f"{name[:90] or 'resource'}-logs"
