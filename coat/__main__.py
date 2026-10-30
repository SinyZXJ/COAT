"""Local CLI and automation client for the same v2 collaboration lifecycle."""

from __future__ import annotations
import argparse
import base64
import json
import mimetypes
from pathlib import Path
import sys
import uuid

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def invitation_options(command):
    command.add_argument("--title", default="A little help on this part")
    command.add_argument("--instructions", default="")
    command.add_argument("--public-url", default="http://127.0.0.1:8765")
    command.add_argument("--json", action="store_true")


def parser():
    cli = argparse.ArgumentParser(prog="coat", description="COAT · Collab, anytime, anywhere.")
    cli.add_argument("--data-dir", type=Path, default=PROJECT_ROOT / ".coat")
    commands = cli.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run the local companion and browser workspaces")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", default=8765, type=int)
    serve.add_argument("--public-url")
    demo = commands.add_parser("demo", help="Create a sample contribution task")
    demo.add_argument(
        "--kind", choices=["text.replace", "json.fields", "audio.record"], default="text.replace"
    )
    invitation_options(demo)
    tasks = commands.add_parser("tasks", help="List local tasks")
    tasks.add_argument("--json", action="store_true")
    commands.add_parser("adapters", help="List explicitly installed adapter versions")
    generic = commands.add_parser("invite", help="Create a task through any registered adapter")
    generic.add_argument("--kind", required=True)
    generic.add_argument("--adapter-version", type=int, default=1)
    generic.add_argument("--config", type=Path, help="JSON configuration file")
    generic.add_argument("--binding", type=Path, help="Private local source-binding JSON file")
    generic.add_argument("--asset", action="append", default=[], metavar="ID=PATH")
    invitation_options(generic)
    for kind in ["audition", "text", "fields"]:
        group = commands.add_parser(kind, help=f"Create a scoped {kind} task")
        invite = group.add_subparsers(dest="action", required=True).add_parser("invite")
        invitation_options(invite)
        if kind == "audition":
            invite.add_argument("--session", required=True, type=Path)
            invite.add_argument("--guide", required=True, type=Path)
            invite.add_argument("--start", required=True, type=float)
            invite.add_argument("--bpm", required=True, type=float)
            invite.add_argument("--bars", default=4, type=int)
            invite.add_argument("--beats-per-bar", default=4, type=int)
            invite.add_argument("--count-in-bars", default=1, type=int)
        elif kind == "text":
            invite.add_argument("--file", required=True, type=Path)
            invite.add_argument("--start", required=True, type=int, help="Unicode codepoint start, inclusive")
            invite.add_argument("--end", required=True, type=int, help="Unicode codepoint end, exclusive")
            invite.add_argument("--max-length", type=int, default=20000)
        else:
            invite.add_argument("--file", required=True, type=Path)
            invite.add_argument(
                "--pointer",
                action="append",
                required=True,
                help="Invited JSON Pointer; repeat for each scalar field",
            )
            invite.add_argument(
                "--constraints", type=Path, help="JSON object mapping pointers to scalar schemas"
            )
    submit = commands.add_parser("submit", help="Submit a typed contribution using an invitation capability")
    submit.add_argument("--token", required=True)
    submit.add_argument("--result", type=Path, required=True)
    submit.add_argument("--contributor", required=True)
    submit.add_argument("--note", default="")
    submit.add_argument(
        "--key", required=True, help="UUID retry key; keep it and the payload unchanged for retries"
    )
    submit.add_argument("--asset", action="append", default=[], metavar="ID=PATH")
    preview = commands.add_parser("preview", help="Prepare and save an owner-reviewable output plan")
    preview.add_argument("task_id")
    preview.add_argument("submission_id")
    preview.add_argument("--options", type=Path)
    review = commands.add_parser("review", help="Accept a saved preview or reject a contribution")
    review.add_argument("task_id")
    review.add_argument("submission_id")
    decision = review.add_mutually_exclusive_group(required=True)
    decision.add_argument("--accept", metavar="PREVIEW_ID")
    decision.add_argument("--reject", action="store_true")
    review.add_argument("--note", default="")
    for name in ["operation", "recover"]:
        command = commands.add_parser(name)
        command.add_argument("operation_id")
    return cli


def read_json(path):
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    if path.stat().st_size > 1024 * 1024:
        raise ValueError("JSON configuration exceeds 1 MiB")
    result = json.loads(
        path.read_bytes(),
        object_pairs_hook=object_pairs,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")),
    )
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def asset(path):
    path = Path(path).expanduser().resolve(strict=True)
    if path.stat().st_size > 25 * 1024 * 1024:
        raise ValueError("Asset exceeds 25 MiB")
    mime = (
        "audio/wav"
        if path.suffix.lower() == ".wav"
        else (mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    )
    return {"media_type": mime, "data_base64": base64.b64encode(path.read_bytes()).decode()}


def assets(specs):
    result = {}
    for spec in specs:
        if "=" not in spec:
            raise ValueError("Use --asset ID=PATH")
        key, path = spec.split("=", 1)
        if key in result:
            raise ValueError("Duplicate asset ID")
        result[key] = asset(path)
    return result


def output(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def show_invite(task, as_json):
    if as_json:
        output(task)
        return
    print(
        f"\n{task['title']}\nTask: {task['id']}\nType: {task['kind']} @ {task['adapter_version']}\nRecipient: {task['guest_url']}"
    )
    print(
        "Bound source: acceptance publishes a reviewed copy."
        if task.get("source_binding")
        else "Unbound task: acceptance exports a contribution to local storage."
    )
    print("Only share the recipient link. Remote microphone access requires HTTPS.")


def main(argv=None):
    args = parser().parse_args(argv)
    store = None
    try:
        if args.command == "serve":
            if not 1 <= args.port <= 65535:
                raise ValueError("Port must be between 1 and 65535")
            from .server import serve

            serve(args.host, args.port, args.data_dir, args.public_url)
            return 0
        from .store import Store

        store = Store(args.data_dir, getattr(args, "public_url", "http://127.0.0.1:8765"))
        if args.command == "tasks":
            rows = [
                {key: task[key] for key in ("id", "title", "kind", "status")} for task in store.list_tasks()
            ]
            if args.json:
                output(rows)
            else:
                for row in rows:
                    print(f"{row['id']}  [{row['status']}]  {row['kind']}  {row['title']}")
        elif args.command == "adapters":
            output(store.registry.describe())
        elif args.command == "demo":
            from .examples import create_demo

            show_invite(create_demo(store, args.kind), args.json)
        elif args.command in {"invite", "audition", "text", "fields"}:
            body = {"title": args.title, "instructions": args.instructions, "adapter_version": 1}
            binding = None
            if args.command == "invite":
                body.update(
                    kind=args.kind,
                    adapter_version=args.adapter_version,
                    config=read_json(args.config) if args.config else {},
                    assets=assets(args.asset),
                )
                binding = read_json(args.binding) if args.binding else None
            elif args.command == "audition":
                body.update(
                    kind="audio.record",
                    config={
                        "bpm": args.bpm,
                        "bars": args.bars,
                        "beats_per_bar": args.beats_per_bar,
                        "count_in_bars": args.count_in_bars,
                    },
                    assets={"guide.wav": asset(args.guide)},
                )
                binding = {
                    "session_path": str(args.session.expanduser().resolve(strict=True)),
                    "start_seconds": args.start,
                }
            elif args.command == "text":
                body.update(kind="text.replace", config={"max_length": args.max_length})
                binding = {
                    "path": str(args.file.expanduser().resolve(strict=True)),
                    "start": args.start,
                    "end": args.end,
                }
            elif args.command == "fields":
                body.update(
                    kind="json.fields",
                    config={"constraints": read_json(args.constraints)} if args.constraints else {},
                )
                binding = {"path": str(args.file.expanduser().resolve(strict=True)), "pointers": args.pointer}
            show_invite(store.create_task(body, binding=binding), args.json)
        elif args.command == "submit":
            output(
                store.submit(
                    args.token,
                    {
                        "submission_key": str(uuid.UUID(args.key)),
                        "contributor": args.contributor,
                        "note": args.note,
                        "result": read_json(args.result),
                        "assets": assets(args.asset),
                    },
                )
            )
        elif args.command == "preview":
            output(
                store.preview(
                    args.task_id, args.submission_id, read_json(args.options) if args.options else {}
                )
            )
        elif args.command == "review":
            value = {"decision": "accepted" if args.accept else "rejected", "note": args.note}
            if args.accept:
                value["preview_id"] = args.accept
            output(store.review(args.task_id, args.submission_id, value))
        elif args.command == "operation":
            output(store.get_operation(args.operation_id))
        elif args.command == "recover":
            output(store.recover(args.operation_id))
    except KeyboardInterrupt:
        print("\nCOAT stopped.")
    except (ValueError, OSError) as error:
        print(f"COAT: {error}", file=sys.stderr)
        return 1
    finally:
        if store is not None:
            store.close()
    return 0


if __name__ == "__main__":
    from .cli import main as entrypoint

    raise SystemExit(entrypoint())
