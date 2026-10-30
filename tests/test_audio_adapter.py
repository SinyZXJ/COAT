"""Audio adapter boundary cases independent of HTTP and file publication."""

import io
from pathlib import Path
import tempfile
import unittest
import wave

from coat.adapters.audio import AudioAdapter
from coat.contracts import AdapterError, Asset

ROOT = Path(__file__).resolve().parents[1]


def audio(duration=1, rate=48000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\0\0" * round(duration * rate))
    return Asset(buffer.getvalue(), "audio/wav")


class AudioAdapterTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".coat").mkdir(exist_ok=True)
        self.adapter = AudioAdapter()
        self.config = {"bpm": 120, "bars": 1, "beats_per_bar": 2}

    def test_guide_sixty_second_limit_is_not_extended_by_grid_tolerance(self):
        with self.assertRaises(AdapterError) as error:
            self.adapter.prepare(
                {"bpm": 120, "bars": 30, "beats_per_bar": 4}, {"guide.wav": audio(60.05, 8000)}
            )
        self.assertEqual(error.exception.code, "invalid_audio")

    def test_extreme_integer_configuration_is_a_clean_validation_error(self):
        for name in ("bpm", "bars", "beats_per_bar", "count_in_bars"):
            with self.subTest(name=name):
                with self.assertRaises(AdapterError) as error:
                    self.adapter.prepare({**self.config, name: 10**400}, {"guide.wav": audio()})
                self.assertEqual(error.exception.code, "invalid_configuration")

    def test_disappeared_bound_source_is_a_conflict_at_preview(self):
        with tempfile.TemporaryDirectory(prefix="audio-adapter-", dir=ROOT / ".coat") as folder:
            source = Path(folder) / "song.sesx"
            source.write_bytes((ROOT / "tests/fixtures/audition_stereo.sesx").read_bytes())
            prepared = self.adapter.prepare(
                self.config, {"guide.wav": audio()}, {"session_path": str(source), "start_seconds": 10}
            )
            source.unlink()
            with self.assertRaises(AdapterError) as error:
                self.adapter.plan(
                    prepared.context,
                    prepared.binding,
                    {"take": "take.wav"},
                    {"take.wav": audio()},
                    {},
                    "preview-id",
                    Path(folder) / "export",
                )
            self.assertEqual(error.exception.code, "source_conflict")
            self.assertEqual(error.exception.status, 409)

    def test_bound_plan_is_pure_and_preserves_exact_take_bytes(self):
        with tempfile.TemporaryDirectory(prefix="audio-adapter-", dir=ROOT / ".coat") as folder:
            directory = Path(folder)
            source = directory / "song.sesx"
            original = (ROOT / "tests/fixtures/audition_stereo.sesx").read_bytes()
            source.write_bytes(original)
            prepared = self.adapter.prepare(
                self.config, {"guide.wav": audio()}, {"session_path": str(source), "start_seconds": 10}
            )
            take = audio()
            plan = self.adapter.plan(
                prepared.context,
                prepared.binding,
                {"take": "take.wav"},
                {"take.wav": take},
                {"alignment_offset_ms": 125},
                "preview-id",
                directory / "export",
            )
            self.assertEqual(list(directory.iterdir()), [source])
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(plan.writes[0].media_type, "audio/wav")
            self.assertEqual(plan.writes[0].data, take.data)
            self.assertTrue(plan.writes[1].path.name.endswith(".sesx"))
            self.assertEqual(plan.checks[0].path, source)
            self.assertFalse(plan.summary["native_audition_open_verified"])


if __name__ == "__main__":
    unittest.main()
