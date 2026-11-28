"""Private, signed job journal. Never stored in an editable reel directory."""
import hashlib
import hmac
import json
import os
import uuid
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


class Journal:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.chmod(0o700)
        key_path = self.path / ".receipt-key"
        try:
            fd = os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(os.urandom(32))
        self._key = key_path.read_bytes()
        if len(self._key) != 32:
            raise ValueError("Invalid private receipt key")

    def put(self, record):
        record = dict(record, id=uuid.uuid4().hex)
        body = canonical(record)
        envelope = {"record": record, "mac": hmac.new(self._key, body, hashlib.sha256).hexdigest()}
        atomic(self.path / "receipts" / (record["id"] + ".json"), envelope)
        return record

    def get(self, identifier):
        if not isinstance(identifier, str) or len(identifier) != 32 or any(c not in "0123456789abcdef" for c in identifier):
            raise ValueError("Invalid receipt ID")
        envelope = json.loads((self.path / "receipts" / (identifier + ".json")).read_text())
        expected = hmac.new(self._key, canonical(envelope["record"]), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, envelope.get("mac", "")):
            raise ValueError("Receipt was changed")
        if envelope["record"]["id"] != identifier:
            raise ValueError("Receipt ID mismatch")
        return envelope["record"]

    def all(self):
        return [self.get(p.stem) for p in sorted((self.path / "receipts").glob("*.json"))]

