"""Command-line interface for steampatch."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from typing import List, Optional, Sequence

from . import __version__, profiles, state
from .actions import Action, ActionContext
from .steam import SteamGame, SteamInstall, executable_arch

PROGRAM = "steampatch"


# ---------------------------------------------------------------------------
# Terminal helpers
# ---------------------------------------------------------------------------


class Console:
    def __init__(self, color: Optional[bool] = None):
        if color is None:
            color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
        self.color = color

    def _paint(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def bold(self, text: str) -> str:
        return self._paint(text, "1")

    def green(self, text: str) -> str:
        return self._paint(text, "32")

    def yellow(self, text: str) -> str:
        return self._paint(text, "33")

    def red(self, text: str) -> str:
        return self._paint(text, "31")

    def cyan(self, text: str) -> str:
        return self._paint(text, "36")

    def dim(self, text: str) -> str:
        return self._paint(text, "2")

    def header(self, text: str) -> None:
        print(f"\n{self.bold(text)}")
        print(self.dim("─" * min(len(text), 72)))

    def info(self, text: str) -> None:
        print(f"  {text}")

    def field(self, label: str, value: object) -> None:
        print(f"  {self.cyan(label + ':'):<24} {value}")

    def success(self, text: str) -> None:
        print(f"{self.green('✓')} {text}")

    def warn(self, text: str) -> None:
        print(f"{self.yellow('!')} {text}")

    def error(self, text: str) -> None:
        print(f"{self.red('✗')} {text}", file=sys.stderr)

    def bullet(self, text: str) -> None:
        print(f"  • {text}")


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TiB"


def human_age(timestamp: int) -> str:
    if not timestamp:
        return "never"
    delta = max(0, int(time.time()) - timestamp)
    for unit, seconds in (("d", 86400), ("h", 3600), ("m", 60)):
        if delta >= seconds:
            return f"{delta // seconds}{unit} ago"
    return "just now"


def effective_launch(steam: SteamInstall, game: SteamGame, profile) -> str:
    tool = steam.compat_tool_for(game.appid)
    if tool and tool.get("name"):
        return f"Proton ({tool['name']})"
    return game.platform()


# ---------------------------------------------------------------------------
# Planning and execution
# ---------------------------------------------------------------------------


def _resolve(args) -> tuple[SteamInstall, SteamGame]:
    steam = SteamInstall(args.steam_root)
    game = steam.find_game(args.game)
    return steam, game


def _action_checks(steam: SteamInstall, game: SteamGame, actions: List[Action], dry_run: bool, force: bool, verbose: bool):
    tx = state.Transaction(
        appid=game.appid,
        game_name=game.name,
        profile=profiles.get(game.appid).slug if profiles.get(game.appid) else "manual",
        profile_version=profiles.get(game.appid).version if profiles.get(game.appid) else 0,
        dry_run=dry_run,
    )
    ctx = ActionContext(steam=steam, game=game, tx=tx, dry_run=dry_run, force=force, verbose=verbose)
    checks = [(action, action.check(ctx)) for action in actions]
    return tx, ctx, checks


def _print_checks(console: Console, checks, dry_run: bool) -> None:
    for action, result in checks:
        if result.status == "ready":
            marker = console.yellow("plan") if dry_run else console.cyan("plan")
        elif result.status == "applied":
            marker = console.green("done")
        elif result.status == "blocked":
            marker = console.red("stop")
        else:
            marker = console.dim(result.status)
        print(f"  [{marker}] {action.title}")
        if result.message:
            print(f"         {console.dim(result.message)}")


def _confirm(console: Console, prompt: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        console.error("refusing to continue without confirmation; re-run with --yes")
        return False
    try:
        answer = input(f"{prompt} [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("y", "yes")


def _steam_shutdown(steam: SteamInstall, console: Console, timeout: int = 30) -> bool:
    if not steam.steam_running():
        return True
    console.info("Asking Steam to shut down...")
    try:
        subprocess.run(["steam", "-shutdown"], check=False, timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not steam.steam_running():
            console.success("Steam is closed")
            return True
        time.sleep(1)
    return not steam.steam_running()


def _steam_start(console: Console) -> None:
    console.info("Starting Steam again...")
    try:
        subprocess.Popen(
            ["steam"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as error:
        console.warn(f"could not start Steam automatically: {error}")


def cmd_list(args, console: Console) -> int:
    steam = SteamInstall(args.steam_root)
    games = steam.games(include_missing=args.all)
    if args.sort == "size":
        games.sort(key=lambda game: game.size_on_disk, reverse=True)
    elif args.sort == "played":
        games.sort(key=lambda game: game.last_played, reverse=True)
    else:
        games.sort(key=lambda game: game.name.lower())

    if args.json:
        payload = []
        for game in games:
            profile = profiles.get(game.appid)
            payload.append(
                {
                    "appid": game.appid,
                    "name": game.name,
                    "installed": game.installed,
                    "install_path": game.install_path,
                    "library": str(game.library),
                    "platform": game.platform(),
                    "launch": effective_launch(steam, game, profile),
                    "size_on_disk": game.size_on_disk,
                    "build_id": game.build_id,
                    "last_played": game.last_played,
                    "profile": profile.slug if profile else None,
                }
            )
        print(json.dumps(payload, indent=2))
        return 0

    if not games:
        console.warn("No installed Steam games found.")
        return 1

    print()
    print(f"  {console.dim('APPID'):<10} {console.dim('GAME'):<38} {console.dim('PLATFORM'):<22} {console.dim('SIZE'):>9}  {console.dim('PATCH')}")
    for game in games:
        profile = profiles.get(game.appid)
        marker = console.green("yes") if profile else console.dim("—")
        name = game.name if len(game.name) <= 37 else game.name[:34] + "..."
        launch = effective_launch(steam, game, profile)
        if len(launch) > 21:
            launch = launch[:18] + "..."
        size = human_size(game.size_on_disk) if game.size_on_disk else "?"
        print(f"  {game.appid:<10} {name:<38} {launch:<22} {size:>9}  {marker}")
    print()
    console.info(f"{len(games)} game(s); add --json for scripts, or run `{PROGRAM} info <game>`.")
    return 0


def cmd_info(args, console: Console) -> int:
    steam, game = _resolve(args)
    profile = profiles.get(game.appid)
    current_tool = steam.compat_tool_for(game.appid)
    console.header(f"{game.name} ({game.appid})")
    console.field("Install path", game.install_path)
    console.field("Library", game.library)
    console.field("Installed", "yes" if game.installed else "no")
    console.field("Build ID", game.build_id or "unknown")
    console.field("Size on disk", human_size(game.size_on_disk) if game.size_on_disk else "unknown")
    console.field("Last played", human_age(game.last_played))
    console.field("Installed platform", game.platform())
    console.field("Configured launch", effective_launch(steam, game, profile))
    if current_tool:
        console.field("Compat mapping", json.dumps(current_tool, sort_keys=True))
    legacy_tool = steam.local_compat_tool_for(game.appid)
    if legacy_tool:
        console.warn(
            "a legacy CompatToolMapping exists in localconfig.vdf; Steam ignores it at launch "
            f"(run `{PROGRAM} fix {game.appid}` to migrate it to config.vdf)"
        )
    console.field("Proton prefix", game.proton_prefix if os.path.isdir(game.proton_prefix) else "not created")
    executables = game.executables()
    console.field("Executables", ", ".join(executables) if executables else "none detected")
    for name in executables[:6]:
        path = os.path.join(game.install_path, name)
        console.bullet(f"{name}: {executable_arch(path)}")
    launch_options = steam.launch_options_for(game.appid)
    if launch_options:
        console.field("Launch options", launch_options)
    steam_input = steam.app_value_for(game.appid, "UseSteamControllerConfig")
    steam_input_label = {"0": "disabled", "1": "enabled", "2": "enabled (default)"}.get(
        steam_input, "default"
    )
    console.field("Steam Input", steam_input_label)
    for preference in steam.controller_preferences():
        if "ps5" in preference.name.casefold() or "playstation 5" in preference.name.casefold():
            console.field(
                "Stick deadzone",
                f"{preference.name}: L={preference.left_deadzone or '?'} R={preference.right_deadzone or '?'}",
            )
    if profile:
        console.field("Profile", f"{profile.slug} (v{profile.version})")
        console.field("Fix summary", profile.summary)
        console.info(f"Documentation: {profile.doc}")
        console.info(f"Apply with: {PROGRAM} fix {game.appid}")
    else:
        console.field("Profile", "none — this game has no steampatch profile yet")
        console.info(f"See docs/adding-a-game.md to add one.")
    console.info(f"Run `{PROGRAM} detect {game.appid}` for a fuller diagnosis.")
    return 0


def cmd_detect(args, console: Console) -> int:
    steam, game = _resolve(args)
    profile = profiles.get(game.appid)
    console.header(f"Diagnosis: {game.name} ({game.appid})")

    console.bold("Steam")
    console.field("Root", steam.root)
    console.field("Libraries", ", ".join(str(path) for path in steam.libraries))
    console.field("User config", steam.localconfig_path or "not found")
    console.field("Steam running", "yes" if steam.steam_running() else "no")
    console.field("Game running", "yes" if steam.game_running(game) else "no")

    console.bold("Game")
    console.field("Manifest", game.manifest_path)
    console.field("Install path", game.install_path)
    console.field("Platform", game.platform())
    console.field("Build ID", game.build_id or "unknown")
    console.field("State flags", game.state_flags)
    executables = game.executables()
    if not executables:
        console.warn("No native or Windows executable found in the game root.")
    for name in executables:
        path = os.path.join(game.install_path, name)
        console.info(f"{name} — {executable_arch(path)}")

    console.bold("Steam Play")
    current = steam.compat_tool_for(game.appid)
    console.field("Per-app mapping", json.dumps(current, sort_keys=True) if current else "none (native/default)")
    legacy = steam.local_compat_tool_for(game.appid)
    if legacy:
        console.warn(
            "legacy mapping found in localconfig.vdf "
            f"({legacy.get('name')}); Steam ignores it — run `{PROGRAM} fix {game.appid}` to migrate"
        )
    console.field("Windows files present", "yes" if any(name.lower().endswith(".exe") for name in executables) else "no")
    prefix = game.proton_prefix
    console.field("Proton prefix", prefix if os.path.isdir(prefix) else "not created")
    tools = steam.compat_tools()
    console.field("Installed tools", ", ".join(tool.name for tool in tools) if tools else "none detected")
    for tool in tools:
        console.bullet(f"{tool.name} — {tool.display_name}" + (f" — {tool.version}" if tool.version else ""))
    steam_input = steam.app_value_for(game.appid, "UseSteamControllerConfig")
    console.field(
        "Steam Input",
        {"0": "disabled", "1": "enabled", "2": "enabled (default)"}.get(steam_input, "default"),
    )
    for preference in steam.controller_preferences():
        if "ps5" in preference.name.casefold() or "playstation 5" in preference.name.casefold():
            console.bullet(
                f"{preference.name}: deadzone L={preference.left_deadzone or '?'} "
                f"R={preference.right_deadzone or '?'}"
            )

    console.bold("Logs")
    log_paths = profile.log_paths(game) if profile else []
    if log_paths:
        for path in log_paths:
            console.bullet(path)
    else:
        console.info("No profile-specific logs. Try `steampatch logs <game>` after adding a profile.")

    console.bold("Patch profile")
    if profile:
        console.field("Profile", f"{profile.slug} (v{profile.version})")
        console.field("Summary", profile.summary)
        console.field("Variants", ", ".join(profile.variant_names()))
        console.info(f"Apply: {PROGRAM} fix {game.appid} --dry-run")
        for note in profile.notes:
            console.bullet(note)
    else:
        console.info("No profile registered for this app.")
    return 0


def cmd_fix(args, console: Console) -> int:
    steam, game = _resolve(args)
    profile = profiles.get(game.appid)
    if profile is None:
        console.error(f"no steampatch profile for {game.name} ({game.appid})")
        console.info("See docs/adding-a-game.md for how to add one.")
        return 2

    try:
        actions = profile.actions(args.variant)
    except KeyError as error:
        console.error(str(error))
        return 2

    tx, ctx, checks = _action_checks(steam, game, actions, args.dry_run, args.force, args.verbose)
    console.header(f"Fix plan: {game.name} ({game.appid})")
    console.info(f"Profile: {profile.slug} v{profile.version}" + (f" (variant: {args.variant or profile.default_variant})" if len(profile.variants) > 1 else ""))
    console.info(f"Install: {game.install_path}")
    print()
    _print_checks(console, checks, args.dry_run)

    blocked = [result for _, result in checks if result.status == "blocked"]
    if blocked:
        console.error("The plan cannot be applied:")
        for result in blocked:
            console.error(f"  {result.message}")
        return 1
    pending = [(action, result) for action, result in checks if result.status == "ready"]
    if not pending:
        console.success("Nothing to do — the profile is already applied.")
        return 0

    needs_closed = any(action.requires_steam_closed for action, _ in pending)
    steam_running = steam.steam_running()
    restart = False
    if needs_closed and steam_running:
        if args.dry_run:
            console.warn("Steam is running; a real apply would need Steam closed (or --restart-steam).")
        elif args.restart_steam:
            restart = True
        else:
            console.error("Steam is running. Close Steam first, or pass --restart-steam.")
            console.info("Steam rewrites its config on exit, so editing it while Steam is running is unsafe.")
            return 1

    if args.dry_run:
        console.info("Dry run: no files were changed.")
        return 0

    if not _confirm(console, f"Apply {len(pending)} change(s)?", args.yes):
        console.info("Cancelled.")
        return 1

    if restart and not _steam_shutdown(steam, console):
        console.error("Steam did not shut down; nothing was changed.")
        return 1

    # Re-read config after Steam exits; its last save may differ from the plan.
    tx, ctx, checks = _action_checks(steam, game, actions, False, args.force, args.verbose)
    blocked = [result for _, result in checks if result.status == "blocked"]
    if blocked:
        console.error("Conditions changed after closing Steam:")
        for result in blocked:
            console.error(f"  {result.message}")
        if restart:
            _steam_start(console)
        return 1

    applied = 0
    try:
        for action, result in checks:
            if result.status != "ready":
                if result.status == "applied":
                    console.info(f"Already applied: {action.title}")
                continue
            details = action.apply(ctx)
            tx.record_action(action.id, action.title, details, getattr(action, "resource", ""))
            applied += 1
            console.success(action.title)
    except Exception as error:
        console.error(f"apply failed: {error}")
        console.info("Rolling back the changes made in this run...")
        try:
            restored = tx.revert()
            console.success(f"Rolled back {len(restored)} file(s)")
        except Exception as rollback_error:
            console.error(f"rollback failed: {rollback_error}")
            console.error(f"Backups are in {tx.backup_dir}")
        if restart:
            _steam_start(console)
        return 1

    saved = tx.save()
    console.success(f"Applied {applied} change(s).")
    console.info(f"Backups: {tx.backup_dir}")
    console.info(f"State:   {saved}")
    if restart:
        _steam_start(console)
        console.info("Steam is starting; the next launch of the game may download additional files.")
    else:
        console.info("Start Steam (or restart it) before launching the game.")
    return 0


def cmd_revert(args, console: Console) -> int:
    steam, game = _resolve(args)
    tx = state.applied_transaction(game.appid)
    if tx is None:
        console.warn(f"no applied steampatch changes recorded for {game.name} ({game.appid})")
        return 1

    console.header(f"Revert: {game.name} ({game.appid})")
    console.info(f"Applied: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(tx.started_at))}")
    for action in tx._actions:
        console.bullet(str(action.get("title", action.get("id", "change"))))
    console.bold("Files to restore")
    for snapshot in tx._snapshots.values():
        if snapshot.existed:
            console.bullet(f"restore {snapshot.original}")
        else:
            console.bullet(f"remove  {snapshot.original}")

    if args.dry_run:
        console.info("Dry run: no files were changed.")
        return 0

    if steam.steam_running():
        if not args.restart_steam:
            console.error("Steam is running. Close Steam first, or pass --restart-steam.")
            return 1
        if not _steam_shutdown(steam, console):
            console.error("Steam did not shut down; nothing was changed.")
            return 1

    if not _confirm(console, "Restore the recorded backups?", args.yes):
        console.info("Cancelled.")
        return 1

    try:
        restored = tx.revert()
    except Exception as error:
        console.error(f"revert failed: {error}")
        return 1
    state.clear_applied(game.appid)
    console.success(f"Restored {len(restored)} file(s) and cleared the applied-fix record.")
    if args.restart_steam:
        _steam_start(console)
    return 0


def cmd_status(args, console: Console) -> int:
    if args.game:
        steam, game = _resolve(args)
        document = state.load_applied(game.appid)
        if args.json:
            print(json.dumps(document, indent=2) if document else "null")
            return 0
        console.header(f"Status: {game.name} ({game.appid})")
        if not document:
            console.info("No steampatch changes are currently recorded.")
            return 0
        console.field("Applied at", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(document.get("applied_at", 0))))
        console.field("Profile", f"{document.get('profile')} v{document.get('profile_version')}")
        for action in document.get("actions", []):
            console.bullet(str(action.get("title", action.get("id"))))
        console.info(f"Revert with: {PROGRAM} revert {game.appid}")
        return 0

    documents = state.list_applied()
    if args.json:
        print(json.dumps(documents, indent=2))
        return 0
    if not documents:
        console.info("No steampatch changes are currently recorded.")
        return 0
    print()
    for document in sorted(documents, key=lambda item: int(item.get("appid", 0))):
        console.info(
            f"{document.get('appid')}  {document.get('game')}  —  "
            f"{document.get('profile')} applied "
            f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(float(document.get('applied_at', 0))))}"
        )
    return 0


def cmd_profiles(args, console: Console) -> int:
    items = profiles.all_profiles()
    if not items:
        console.info("No game profiles are registered.")
        return 0
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "appid": profile.appid,
                        "slug": profile.slug,
                        "title": profile.title,
                        "summary": profile.summary,
                        "doc": profile.doc,
                        "version": profile.version,
                        "default_variant": profile.default_variant,
                        "variants": profile.variant_names(),
                    }
                    for profile in items
                ],
                indent=2,
            )
        )
        return 0
    for profile in items:
        console.header(f"{profile.title} ({profile.appid})")
        console.info(profile.summary)
        console.field("Profile", f"{profile.slug} v{profile.version}")
        console.field("Doc", profile.doc)
        if len(profile.variants) > 1:
            console.field("Variants", ", ".join(profile.variant_names()))
        try:
            actions = profile.actions()
        except Exception:
            actions = []
        for action in actions:
            console.bullet(action.describe())
    return 0


def cmd_logs(args, console: Console) -> int:
    steam, game = _resolve(args)
    profile = profiles.get(game.appid)
    paths = profile.log_paths(game) if profile else []
    if not paths:
        console.warn(f"no logs known for {game.name}")
        console.info("Add log locations to the game's profile (see docs/adding-a-game.md).")
        return 1
    for path in paths:
        console.header(os.path.basename(path) + f" — {path}")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                lines = handle.readlines()
        except OSError as error:
            console.warn(f"cannot read: {error}")
            continue
        if args.lines > 0:
            lines = lines[-args.lines :]
        sys.stdout.writelines(lines)
        if not lines or not lines[-1].endswith("\n"):
            print()
        if args.follow:
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(0, os.SEEK_END)
                    console.info("Following (Ctrl-C to stop)...")
                    while True:
                        chunk = handle.read()
                        if chunk:
                            sys.stdout.write(chunk)
                            sys.stdout.flush()
                        time.sleep(0.5)
            except KeyboardInterrupt:
                print()
                return 0
            except OSError as error:
                console.warn(f"follow stopped: {error}")
    return 0


def cmd_doctor(args, console: Console) -> int:
    console.header("Environment check")
    problems = 0
    try:
        steam = SteamInstall(args.steam_root)
        console.success(f"Steam root: {steam.root}")
        console.field("Libraries", ", ".join(str(path) for path in steam.libraries))
        games = steam.games()
        console.field("Installed games", len(games))
        console.field("Steam running", "yes" if steam.steam_running() else "no")
        if steam.localconfig_path:
            console.success(f"User config: {steam.localconfig_path}")
        else:
            console.error("User config (localconfig.vdf) not found")
            problems += 1
        tools = steam.compat_tools()
        if tools:
            console.success("Compatibility tools: " + ", ".join(tool.name for tool in tools))
        else:
            console.warn("No Proton/compatibility tools installed")
        writable = os.access(steam.root / "steamapps", os.W_OK)
        if writable:
            console.success("Steam library is writable")
        else:
            console.warn("Steam library is not writable by this user")
        console.info(f"State directory: {state.state_root()}")
        console.info(f"Profiles: {len(profiles.all_profiles())}")
    except Exception as error:
        console.error(str(error))
        problems += 1
    console.header("External commands")
    for command in ("steam", "steam-runtime-launcher-service"):
        location = shutil.which(command)
        if location:
            console.success(f"{command}: {location}")
        else:
            console.warn(f"{command}: not found in PATH")
    return 1 if problems else 0


def cmd_path(args, console: Console) -> int:
    _, game = _resolve(args)
    print(game.install_path)
    return 0


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    examples = """examples:
  steampatch list
  steampatch info 477160
  steampatch detect "Human Fall Flat"
  steampatch fix 477160 --dry-run
  steampatch fix 477160 --restart-steam
  steampatch logs 477160 --lines 80
  steampatch revert 477160

All changes are snapshotted under ~/.local/state/steampatch before they are
applied, and `steampatch revert <game>` restores those snapshots.
"""
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Reversible, per-game patcher for Steam games on Linux.",
        epilog=examples,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {__version__}")
    parser.add_argument("--steam-root", help="Steam root directory (default: auto-detect)")
    parser.add_argument("--no-color", action="store_true", help="disable colored output")
    parser.add_argument("-v", "--verbose", action="store_true", help="show extra details")

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    list_parser = subparsers.add_parser(
        "list",
        aliases=["ls"],
        help="list installed Steam games",
        description="List installed Steam games, their effective launch mode, and available profiles.",
    )
    list_parser.add_argument("--all", action="store_true", help="include games whose files are missing")
    list_parser.add_argument("--json", action="store_true", help="machine-readable output")
    list_parser.add_argument("--sort", choices=["name", "size", "played"], default="name", help="sort order")
    list_parser.set_defaults(func=cmd_list)

    info_parser = subparsers.add_parser(
        "info",
        help="show a game's install and profile summary",
        description="Show install location, build, platform, Proton mapping, and profile information for one game.",
    )
    info_parser.add_argument("game", help="game name or app ID")
    info_parser.set_defaults(func=cmd_info)

    detect_parser = subparsers.add_parser(
        "detect",
        aliases=["diagnose"],
        help="diagnose a game's Steam/Proton setup",
        description="Collect installation, launch-mode, Proton-prefix, tool, and log information for one game.",
    )
    detect_parser.add_argument("game", help="game name or app ID")
    detect_parser.set_defaults(func=cmd_detect)

    fix_parser = subparsers.add_parser(
        "fix",
        aliases=["apply", "patch"],
        help="apply a game's patch profile",
        description=(
            "Apply the registered patch profile for a game. Every change is reversible. "
            "Steam must be closed for config changes; use --restart-steam to let steampatch "
            "stop and restart it automatically."
        ),
    )
    fix_parser.add_argument("game", help="game name or app ID")
    fix_parser.add_argument("--variant", help="profile variant to apply (see `steampatch profiles`)")
    fix_parser.add_argument("--dry-run", action="store_true", help="show the plan without changing anything")
    fix_parser.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    fix_parser.add_argument("--force", action="store_true", help="allow binary patches when build/offset checks fail")
    fix_parser.add_argument("--restart-steam", action="store_true", help="stop Steam before applying and start it afterwards")
    fix_parser.set_defaults(func=cmd_fix)

    revert_parser = subparsers.add_parser(
        "revert",
        aliases=["undo", "restore"],
        help="restore the backups from the last fix",
        description="Restore every file recorded by the last `steampatch fix` for a game.",
    )
    revert_parser.add_argument("game", help="game name or app ID")
    revert_parser.add_argument("--dry-run", action="store_true", help="show what would be restored")
    revert_parser.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    revert_parser.add_argument("--restart-steam", action="store_true", help="stop Steam before reverting and start it afterwards")
    revert_parser.set_defaults(func=cmd_revert)

    status_parser = subparsers.add_parser(
        "status",
        help="show currently applied fixes",
        description="Show fixes recorded by steampatch, optionally for one game.",
    )
    status_parser.add_argument("game", nargs="?", help="game name or app ID (optional)")
    status_parser.add_argument("--json", action="store_true", help="machine-readable output")
    status_parser.set_defaults(func=cmd_status)

    profiles_parser = subparsers.add_parser(
        "profiles",
        help="list supported games and their actions",
        description="List all registered game profiles, variants, and the actions they would apply.",
    )
    profiles_parser.add_argument("--json", action="store_true", help="machine-readable output")
    profiles_parser.set_defaults(func=cmd_profiles)

    logs_parser = subparsers.add_parser(
        "logs",
        help="show known logs for a game",
        description="Print the log files a game profile knows about (native Unity log, Proton Unity log, etc.).",
    )
    logs_parser.add_argument("game", help="game name or app ID")
    logs_parser.add_argument("-n", "--lines", type=int, default=120, help="number of trailing lines (default: 120; 0 means all)")
    logs_parser.add_argument("-f", "--follow", action="store_true", help="keep printing new log output")
    logs_parser.set_defaults(func=cmd_logs)

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="check the Steam/Proton environment",
        description="Verify Steam discovery, user config, writability, Proton tools, and the state directory.",
    )
    doctor_parser.set_defaults(func=cmd_doctor)

    path_parser = subparsers.add_parser(
        "path",
        help="print a game's install path",
        description="Print only the game installation directory (useful in scripts).",
    )
    path_parser.add_argument("game", help="game name or app ID")
    path_parser.set_defaults(func=cmd_path)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    console = Console(color=False if getattr(args, "no_color", False) else None)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return int(args.func(args, console) or 0)
    except (LookupError, FileNotFoundError) as error:
        console.error(str(error))
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
