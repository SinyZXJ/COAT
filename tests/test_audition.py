"""File-level interoperability and data-preservation checks, not host tests."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave
from xml.dom import minidom

from coat.adapters.audition import (
    AuditionError,
    SessionConflictError,
    inspect_session,
    merge_take,
    session_digest,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "audition_stereo.sesx"


class AuditionTests(unittest.TestCase):
    def setUp(self):
        runtime = ROOT / ".coat"
        runtime.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="audition-test-", dir=runtime)
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "project.sesx"
        self.source.write_bytes(FIXTURE.read_bytes())
        self.wav = self.directory / "voice.wav"
        self.make_wav()
        self.output = self.directory / "project_COAT.sesx"
        self.digest = session_digest(self.source)

    def make_wav(self, rate=48000, channels=1, frames=4800):
        with wave.open(str(self.wav), "wb") as handle:
            handle.setnchannels(channels)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(b"\x01\x00" * channels * frames)

    def merge(self, **kwargs):
        args = dict(
            session_path=self.source,
            wav_path=self.wav,
            output_path=self.output,
            start_seconds=1.25,
            expected_sha256=self.digest,
        )
        args.update(kwargs)
        return merge_take(**args)

    def assert_no_output(self):
        self.assertFalse(self.output.exists())
        self.assertFalse((self.directory / "project_COAT_Media").exists())
        self.assertFalse(list(self.directory.glob(".coat-*")))

    def rewrite_source(self, old, new):
        self.source.write_text(self.source.read_text().replace(old, new), encoding="utf-8")
        self.digest = session_digest(self.source)

    def test_copy_preserves_original_content_media_and_existing_track(self):
        original_bytes = self.source.read_bytes()
        original = minidom.parseString(original_bytes)
        result = self.merge(alignment_offset_ms=25, submission_id="和声 & <take>")
        copied = minidom.parse(str(self.output))
        self.assertEqual(self.source.read_bytes(), original_bytes)
        self.assertEqual(result["status"], "session_copy_created")
        self.assertEqual(result["start_seconds"], 1.225)
        self.assertEqual(Path(result["media_path"]).read_bytes(), self.wav.read_bytes())
        tracks = copied.getElementsByTagName("audioTrack")
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0].toxml(), original.getElementsByTagName("audioTrack")[0].toxml())
        for tag in ("sessionState", "xmpMetadata", "properties", "audioDevice"):
            self.assertEqual(
                copied.getElementsByTagName(tag)[0].toxml(), original.getElementsByTagName(tag)[0].toxml()
            )
        self.assertEqual(
            copied.getElementsByTagName("file")[0].toxml(), original.getElementsByTagName("file")[0].toxml()
        )
        self.assertIn("<!DOCTYPE sesx>", self.output.read_text())
        clip = tracks[-1].getElementsByTagName("audioClip")[0]
        self.assertEqual(clip.getAttribute("startPoint"), "58800")
        self.assertEqual(clip.getAttribute("endPoint"), "63600")
        self.assertEqual(clip.getAttribute("sourceInPoint"), "0")
        self.assertEqual(clip.getAttribute("sourceOutPoint"), "4800")
        self.assertEqual(clip.getAttribute("name"), "COAT take 和声 & <take>")
        self.assertFalse(tracks[-1].getElementsByTagName("effectsRack"))
        self.assertFalse(tracks[-1].getElementsByTagName("parameterKeyframes"))
        self.assertEqual(len(clip.getElementsByTagName("channel")), 1)
        self.assertEqual(
            tracks[-1].getElementsByTagName("trackAudioParameters")[0].getAttribute("audioChannelType"),
            "mono",
        )
        clip_pan = [c for c in clip.getElementsByTagName("component") if c.getAttribute("id") == "clipPan"][0]
        self.assertFalse(clip_pan.hasAttribute("componentID"))
        self.assertEqual(tracks[-1].getElementsByTagName("trackOutput")[0].getAttribute("outputID"), "10000")
        f = copied.getElementsByTagName("file")[-1]
        self.assertEqual(
            (self.output.parent / f.getAttribute("relativePath")).resolve(),
            Path(result["media_path"]).resolve(),
        )
        self.assertEqual(clip.getAttribute("fileID"), f.getAttribute("id"))
        self.assertEqual(inspect_session(self.output)["audio_tracks"], 2)

    def test_duration_extension_and_stereo_channels(self):
        self.make_wav(channels=2)
        self.merge(start_seconds=3)
        document = minidom.parse(str(self.output))
        self.assertEqual(document.getElementsByTagName("session")[0].getAttribute("duration"), "148800")
        clip = document.getElementsByTagName("audioClip")[-1]
        self.assertEqual(len(clip.getElementsByTagName("channel")), 2)
        track = document.getElementsByTagName("audioTrack")[-1]
        self.assertEqual(
            track.getElementsByTagName("trackAudioParameters")[0].getAttribute("audioChannelType"), "stereo"
        )

    def test_fractional_sample_rounding(self):
        self.merge(start_seconds="0.00003125")  # 1.5 frames, rounds to frame 2.
        self.assertEqual(
            minidom.parse(str(self.output)).getElementsByTagName("audioClip")[-1].getAttribute("startPoint"),
            "2",
        )

    def test_changed_source_refused_without_writes(self):
        self.source.write_bytes(self.source.read_bytes() + b"\n")
        with self.assertRaises(SessionConflictError):
            self.merge()
        self.assert_no_output()

    def test_source_change_before_publish_rolls_back_media(self):
        # The first recheck succeeds; a save just before publication conflicts.
        with patch("coat.adapters.audition.session_digest", side_effect=[self.digest, "0" * 64]):
            with self.assertRaises(SessionConflictError):
                self.merge()
        self.assert_no_output()

    def test_existing_output_or_media_never_overwritten(self):
        self.output.write_text("do not overwrite", encoding="utf-8")
        with self.assertRaises(AuditionError):
            self.merge()
        self.assertEqual(self.output.read_text(), "do not overwrite")
        self.output.unlink()
        media = self.directory / "project_COAT_Media"
        media.mkdir()
        marker = media / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            self.merge()
        self.assertEqual(marker.read_text(), "keep")
        self.assertFalse(self.output.exists())

    def test_atomic_output_collision_preserves_competing_file(self):
        import coat.adapters.audition as adapter

        publish = adapter._publish_new

        def collide(path, data):
            if path == self.output:
                self.output.write_text("another writer", encoding="utf-8")
            return publish(path, data)

        with patch.object(adapter, "_publish_new", side_effect=collide):
            with self.assertRaises(FileExistsError):
                self.merge()
        self.assertEqual(self.output.read_text(), "another writer")
        self.assertFalse((self.directory / "project_COAT_Media").exists())
        self.assertFalse(list(self.directory.glob(".coat-*")))

    def test_sample_rate_mismatch_and_truncated_audio_refused(self):
        self.make_wav(rate=44100)
        with self.assertRaisesRegex(AuditionError, "sample rate"):
            self.merge()
        self.assert_no_output()
        self.make_wav()
        self.wav.write_bytes(self.wav.read_bytes()[:-2])
        with self.assertRaisesRegex(AuditionError, "truncated"):
            self.merge()
        self.assert_no_output()

    def test_negative_nonfinite_and_before_zero_alignment_refused(self):
        for value in (-1, float("nan"), float("inf"), "bad"):
            with self.subTest(value=value), self.assertRaises(AuditionError):
                self.merge(start_seconds=value)
        with self.assertRaisesRegex(AuditionError, "before zero"):
            self.merge(start_seconds=0, alignment_offset_ms=20)
        self.assert_no_output()

    def test_output_must_be_new_sibling(self):
        with self.assertRaises(AuditionError):
            self.merge(output_path=self.source)
        child = self.directory / "elsewhere"
        child.mkdir()
        with self.assertRaises(AuditionError):
            self.merge(output_path=child / "output.sesx")
        self.assert_no_output()

    def test_unknown_schema_and_unsafe_xml_refused(self):
        self.rewrite_source('version="1.5"', 'version="9.9"')
        with self.assertRaisesRegex(AuditionError, "schema"):
            self.merge()
        self.source.write_text('<!DOCTYPE sesx [<!ENTITY boom SYSTEM "file:///etc/passwd">]><sesx/>')
        self.digest = session_digest(self.source)
        with self.assertRaisesRegex(AuditionError, "entity"):
            self.merge()
        self.assert_no_output()

    def test_unsupported_channels_and_broken_references_refused(self):
        self.rewrite_source('audioChannelType="stereo"', 'audioChannelType="5.1"')
        with self.assertRaisesRegex(AuditionError, "stereo"):
            self.merge()
        self.source.write_bytes(FIXTURE.read_bytes())
        self.rewrite_source('fileID="4"', 'fileID="99"')
        with self.assertRaisesRegex(AuditionError, "unknown media"):
            self.merge()
        self.assert_no_output()

    def test_inspection_reports_unverified_supported_structure(self):
        result = inspect_session(self.source)
        self.assertEqual(result["sample_rate"], 48000)
        self.assertEqual(result["base_sha256"], self.digest)
        self.assertFalse(result["host_verified"])


if __name__ == "__main__":
    unittest.main()
