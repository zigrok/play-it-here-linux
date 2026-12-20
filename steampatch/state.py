"""Backups, applied-fix state, and reversible transactions."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


def state_root() -> Path:
    """Return the XDG state directory used for backups and applied fixes."""

    configured = os.environ.get("STEAMPATCH_STATE_DIR")
    if configured:
        return Path(configured).expanduser()
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg).expanduser() / "steampatch"
    return Path.home() / ".local" / "state" / "steampatch"


@dataclass
class Snapshot:
    original: str
    backup: str
    existed: bool
    mode: Optional[int] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "original": self.original,
            "backup": self.backup,
            "existed": self.existed,
            "mode": self.mode,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "Snapshot":
        return cls(
            original=str(data["original"]),
            backup=str(data["backup"]),
            existed=bool(data.get("existed", True)),
            mode=int(data["mode"]) if data.get("mode") is not None else None,
        )


@dataclass
class Transaction:
    """A reversible set of file edits for one game and one apply run."""

    appid: int
    game_name: str
    profile: str
    profile_version: int
    dry_run: bool = False
    _snapshots: Dict[str, Snapshot] = field(default_factory=dict)
    _actions: List[Dict[str, object]] = field(default_factory=list)
    _backup_dir: Optional[Path] = None
    _started_at: Optional[float] = None

    @property
    def backup_dir(self) -> Path:
        if self._backup_dir is None:
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
            base = state_root() / "backups" / str(self.appid)
            candidate = base / stamp
            suffix = 1
            while candidate.exists():
                candidate = base / f"{stamp}-{suffix}"
                suffix += 1
            self._backup_dir = candidate
        return self._backup_dir

    @property
    def started_at(self) -> float:
        if self._started_at is None:
            self._started_at = time.time()
        return self._started_at

    def snapshot_file(self, path: str) -> Snapshot:
        """Back up ``path`` once; further calls return the first snapshot."""

        absolute = str(Path(path).expanduser().resolve())
        if absolute in self._snapshots:
            return self._snapshots[absolute]
        if self.dry_run:
            snapshot = Snapshot(original=absolute, backup="", existed=os.path.exists(absolute))
            self._snapshots[absolute] = snapshot
            return snapshot

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        index = len(self._snapshots)
        existed = os.path.exists(absolute)
        backup_path = ""
        mode: Optional[int] = None
        if existed:
            backup_path = str(self.backup_dir / f"file-{index:03d}-{Path(absolute).name}")
            shutil.copy2(absolute, backup_path)
            mode = os.stat(absolute).st_mode & 0o7777
        snapshot = Snapshot(original=absolute, backup=backup_path, existed=existed, mode=mode)
        self._snapshots[absolute] = snapshot
        return snapshot

    def record_action(self, action_id: str, title: str, details: Dict[str, object], resource: str = "") -> None:
        self._actions.append(
            {
                "id": action_id,
                "title": title,
                "resource": resource or action_id,
                "details": details,
            }
        )

    def save(self) -> Path:
        """Persist this run as the currently applied fix for the game.

        If a fix was already recorded for this app, snapshot metadata is merged
        so a later ``revert`` restores the files to their state *before the
        first* fix, not merely before the most recent one.
        """

        if self.dry_run:
            raise RuntimeError("cannot save a dry-run transaction")
        path = state_root() / "applied" / f"{self.appid}.json"
        path.parent.mkdir(parents=True, exist_ok=True)

        previous = load_applied(self.appid)
        previous_actions: List[Dict[str, object]] = []
        applied_at = self.started_at
        if previous is not None:
            applied_at = float(previous.get("applied_at", applied_at))
            previous_actions = list(previous.get("actions", []))
            for item in previous.get("snapshots", []):
                old = Snapshot.from_dict(item)
                # Keep the oldest backup for each path.
                if old.original not in self._snapshots:
                    self._snapshots[old.original] = old
                elif self._snapshots[old.original].backup != old.backup:
                    self._snapshots[old.original] = old

        new_ids = {_action_resource(action) for action in self._actions}
        actions = [action for action in previous_actions if _action_resource(action) not in new_ids]
        actions.extend(self._actions)
        document = {
            "appid": self.appid,
            "game": self.game_name,
            "profile": self.profile,
            "profile_version": self.profile_version,
            "applied_at": applied_at,
            "actions": actions,
            "snapshots": [snapshot.to_dict() for snapshot in self._snapshots.values()],
        }
        fd, temporary = tempfile.mkstemp(prefix=".steampatch-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(document, handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return path

    def revert(self) -> List[str]:
        """Restore every snapshot in reverse order.  Returns restored paths."""

        restored: List[str] = []
        for snapshot in reversed(list(self._snapshots.values())):
            if snapshot.existed:
                if not snapshot.backup or not os.path.exists(snapshot.backup):
                    raise FileNotFoundError(f"backup missing for {snapshot.original}")
                target = Path(snapshot.original)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(snapshot.backup, target)
                if snapshot.mode is not None:
                    os.chmod(target, snapshot.mode)
            else:
                try:
                    os.unlink(snapshot.original)
                except FileNotFoundError:
                    pass
            restored.append(snapshot.original)
        return restored


def _action_resource(action: Dict[str, object]) -> str:
    resource = action.get("resource")
    if resource:
        return str(resource)
    # Older state files only stored the action id.
    legacy = {
        "set-compat-tool": "compat-tool",
        "clear-compat-tool": "compat-tool",
        "set-launch-options": "launch-options",
        "clear-launch-options": "launch-options",
        "set-steam-input": "steam-input",
        "set-controller-deadzone": "controller-deadzone",
    }
    action_id = str(action.get("id", ""))
    return legacy.get(action_id, action_id)


def load_applied(appid: int) -> Optional[Dict[str, object]]:
    path = state_root() / "applied" / f"{appid}.json"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def applied_transaction(appid: int) -> Optional[Transaction]:
    document = load_applied(appid)
    if document is None:
        return None
    transaction = Transaction(
        appid=int(document.get("appid", appid)),
        game_name=str(document.get("game", "")),
        profile=str(document.get("profile", "")),
        profile_version=int(document.get("profile_version", 0)),
    )
    transaction._actions = list(document.get("actions", []))
    transaction._started_at = float(document.get("applied_at", 0))
    for item in document.get("snapshots", []):
        snapshot = Snapshot.from_dict(item)
        transaction._snapshots[snapshot.original] = snapshot
    return transaction


def clear_applied(appid: int) -> None:
    path = state_root() / "applied" / f"{appid}.json"
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def list_applied() -> List[Dict[str, object]]:
    directory = state_root() / "applied"
    if not directory.exists():
        return []
    results = []
    for path in sorted(directory.glob("*.json")):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                results.append(json.load(handle))
        except (OSError, json.JSONDecodeError):
            continue
    return results
