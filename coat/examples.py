"""Small public sample tasks; domain examples are outside the kernel."""

import base64
from .contracts import AdapterError
from .audio import make_demo_wav


def create_demo(store, kind="text.replace"):
    common = {"kind": kind, "adapter_version": 1}
    if kind == "text.replace":
        return store.create_task(
            {
                **common,
                "title": "A clearer introduction",
                "instructions": "Make this introduction warmer and easier to read. Keep the meaning.",
                "config": {
                    "text": "We built this tool to make it possible for people to help each other with small parts of their work, regardless of the application they started in.",
                    "max_length": 2000,
                },
            }
        )
    if kind == "json.fields":
        return store.create_task(
            {
                **common,
                "title": "Help label this scene",
                "instructions": "Check the doorway label and whether a person can pass through it. Only the two shared fields can change.",
                "config": {
                    "fields": [
                        {
                            "path": "/nodes/door/label",
                            "value": "opening_01",
                            "label": "Doorway label",
                            "schema": {"type": "string", "minLength": 1, "maxLength": 80},
                        },
                        {
                            "path": "/nodes/door/traversable",
                            "value": False,
                            "label": "Passable",
                            "schema": {"type": "boolean"},
                        },
                    ]
                },
            }
        )
    if kind == "audio.record":
        return store.create_task(
            {
                **common,
                "title": "Four bars of harmony",
                "instructions": "Synthetic guide: add a dry harmony or a short spoken phrase.",
                "config": {"bpm": 120, "bars": 4, "beats_per_bar": 4, "count_in_bars": 1},
                "assets": {
                    "guide.wav": {
                        "media_type": "audio/wav",
                        "data_base64": base64.b64encode(make_demo_wav()).decode(),
                    }
                },
            }
        )
    raise AdapterError("Choose text.replace, json.fields, or audio.record.", "unknown_adapter")
