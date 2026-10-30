"""Audio recording task type. No invitation, decision, or publication logic here."""

from pathlib import Path

from ..contracts import AdapterError, Asset, PreparedTask, PreparedChange, SourceCheck, Write
from ..audio import AudioError, inspect_wav
from .audition import inspect_session, plan_take, AuditionError, SessionConflictError


def number(value, name, low, high, integer=False):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not low <= value <= high
        or (integer and int(value) != value)
    ):
        raise AdapterError(
            f"{name} must be {'an integer' if integer else 'a number'} between {low} and {high}.",
            "invalid_configuration",
        )
    return int(value) if integer else value


def wav(asset, *, max_duration=62):
    if not isinstance(asset, Asset) or asset.media_type != "audio/wav":
        raise AdapterError("Use an audio/wav PCM asset.", "invalid_audio")
    try:
        return inspect_wav(asset.data, max_duration=max_duration)
    except AudioError as error:
        raise AdapterError(str(error), "invalid_audio") from error


class AudioAdapter:
    kind = "audio.record"
    version = 1

    def prepare(self, config, assets, binding=None):
        if not isinstance(config, dict) or set(config) - {"bpm", "bars", "beats_per_bar", "count_in_bars"}:
            raise AdapterError("Unknown audio configuration field.", "invalid_configuration")
        if set(assets) != {"guide.wav"}:
            raise AdapterError("Provide exactly one shared guide.wav asset.", "invalid_assets")
        bpm = number(config.get("bpm", 120), "bpm", 20, 300)
        bars = number(config.get("bars", 4), "bars", 1, 128, True)
        beats = number(config.get("beats_per_bar", 4), "beats_per_bar", 1, 12, True)
        count = number(config.get("count_in_bars", 1), "count_in_bars", 0, 4, True)
        duration = bars * beats * 60 / bpm
        if duration > 60:
            raise AdapterError("A recording task must be at most 60 seconds.", "task_duration_limit")
        info = wav(assets["guide.wav"], max_duration=60)
        if abs(info["duration_seconds"] - duration) > 0.1 + 1e-9:
            raise AdapterError(
                "The guide duration must match the musical grid within 100 ms.", "guide_duration_mismatch"
            )
        private = None
        if binding is not None:
            if not isinstance(binding, dict) or set(binding) != {"session_path", "start_seconds"}:
                raise AdapterError("Bind a saved session_path and start_seconds.", "invalid_binding")
            if not isinstance(binding["session_path"], str) or not binding["session_path"]:
                raise AdapterError("session_path must identify a saved source file.", "invalid_binding")
            try:
                source = Path(binding["session_path"]).expanduser().resolve(strict=True)
                session = inspect_session(source)
            except OSError as error:
                raise AdapterError(
                    "The saved source session could not be read.", "invalid_binding"
                ) from error
            except AuditionError as error:
                raise AdapterError(str(error), "invalid_session") from error
            if info["sample_rate"] != session["sample_rate"]:
                raise AdapterError(
                    "Guide and saved session must use the same sample rate.", "sample_rate_mismatch"
                )
            private = {
                "session_path": str(source),
                "base_sha256": session["base_sha256"],
                "start_seconds": number(binding["start_seconds"], "start_seconds", 0, 86400),
            }
        context = {
            "bpm": bpm,
            "bars": bars,
            "beats_per_bar": beats,
            "count_in_bars": count,
            "duration_seconds": info["duration_seconds"],
            "sample_rate": info["sample_rate"],
        }
        schema = {
            "type": "object",
            "required": ["take"],
            "additionalProperties": False,
            "properties": {
                "take": {"type": "string", "enum": ["take.wav"]},
                "timing": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "method": {"type": "string", "maxLength": 100},
                        "sample_rate": {"type": "integer", "minimum": 8000, "maximum": 192000},
                        "guide_start_frame": {"type": "integer", "minimum": 0, "maximum": 9007199254740991},
                    },
                },
            },
        }
        return PreparedTask(context, schema, self.kind, dict(assets), private)

    def validate_result(self, context, result, assets):
        if set(assets) != {"take.wav"} or result.get("take") != "take.wav":
            raise AdapterError("Submit exactly one take.wav asset.", "invalid_assets")
        info = wav(assets["take.wav"])
        if info["sample_rate"] != context["sample_rate"]:
            raise AdapterError("Take and guide must use the same sample rate.", "sample_rate_mismatch")
        if abs(info["duration_seconds"] - context["duration_seconds"]) > 0.1 + 1 / info["sample_rate"]:
            raise AdapterError("Take duration must match the guide within 100 ms.", "duration_mismatch")

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        if not isinstance(options, dict) or set(options) - {"alignment_offset_ms"}:
            raise AdapterError(
                "Only alignment_offset_ms is a supported audio review option.", "invalid_options"
            )
        offset = number(options.get("alignment_offset_ms", 0), "alignment_offset_ms", -2000, 2000)
        self.validate_result(context, result, assets)
        raw = assets["take.wav"].data
        summary = {
            "action": "Return recording",
            "alignment_offset_ms": offset,
            "duration_seconds": context["duration_seconds"],
            "sample_rate": context["sample_rate"],
            "native_audition_open_verified": False,
        }
        if binding is None:
            summary["delivery"] = (
                "Export dry PCM WAV; alignment is recorded in this preview, not applied to the raw audio."
            )
            return PreparedChange(summary, [], [Write(export_dir / "take.wav", raw, "audio/wav")])
        source = Path(binding["session_path"])
        output = source.with_name(source.stem + ".COAT-" + operation_id + ".sesx")
        try:
            planned = plan_take(
                source, raw, output, binding["start_seconds"], binding["base_sha256"], offset, operation_id
            )
        except SessionConflictError as error:
            raise AdapterError(str(error), "source_conflict", 409) from error
        except OSError as error:
            raise AdapterError(
                "The saved source session is no longer readable. Create a new invitation from the current file.",
                "source_conflict",
                409,
            ) from error
        except AuditionError as error:
            raise AdapterError(str(error), "invalid_session") from error
        summary.update(
            {
                "delivery": "Create a new Audition session copy with a new track.",
                "start_seconds": planned["start_seconds"],
            }
        )
        return PreparedChange(
            summary,
            [SourceCheck(source, binding["base_sha256"])],
            [
                Write(Path(planned["media_path"]), planned["media_bytes"], "audio/wav"),
                Write(output, planned["session_bytes"], "application/xml"),
            ],
        )

    def compose(self, selections, operation_id, export_dir):
        from .compose import same_source
        from .audition import plan_takes

        binding = same_source(selections, path_key="session_path", version_key="base_sha256")
        for item in selections:
            self.validate_result(item.context, item.result, item.assets)
            if set(item.options) - {"alignment_offset_ms"}:
                raise AdapterError("Only alignment_offset_ms is supported.", "invalid_options")
            number(item.options.get("alignment_offset_ms", 0), "alignment_offset_ms", -2000, 2000)
        source = Path(binding["session_path"])
        output = source.with_name(source.stem + ".COAT-" + operation_id + ".sesx")
        try:
            session, media, positions = plan_takes(source, selections, output, binding["base_sha256"])
        except SessionConflictError as error:
            raise AdapterError(str(error), "source_conflict", 409) from error
        except AuditionError as error:
            raise AdapterError(str(error), "invalid_session") from error
        return PreparedChange(
            {"kind": self.kind, "recordings": positions, "native_audition_open_verified": False},
            [SourceCheck(source, binding["base_sha256"])],
            [Write(path, data, "audio/wav") for path, data in media]
            + [Write(output, session, "application/xml")],
        )


Adapter = AudioAdapter
