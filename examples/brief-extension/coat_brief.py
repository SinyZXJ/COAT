from dataclasses import replace

from coat.adapters.files import read_source, require_no_assets, snapshot
from coat.adapters.text import TextAdapter
from coat.contracts import AdapterError, FileWorkflow


class BriefTitle(TextAdapter):
    kind = "brief.title"
    file_workflow = FileWorkflow("Revise a brief title", "Project brief · .brief", ("brief",))

    @staticmethod
    def title(data):
        try:
            first = data.decode("utf-8").partition("\n")[0].removesuffix("\r")
        except UnicodeDecodeError as exc:
            raise AdapterError("Choose a UTF-8 project brief.") from exc
        title = first.removeprefix("Title: ")
        if first == title or not title.strip() or len(title) > 120:
            raise AdapterError("Start the brief with Title: followed by 1–120 characters.")
        return title

    def inspect_source(self, path):
        return self.title(read_source(path)[1])

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if config != {} or not binding:
            raise AdapterError("Select a project brief.")
        path, data = read_source(binding.get("path"))
        title = self.title(data)
        task = TextAdapter().prepare({"text": title, "max_length": 120}, {})
        start = len("Title: ")
        return replace(task, binding=snapshot(path, data, start=start, end=start + len(title), offset_unit="unicode_codepoints"))

    def validate_result(self, context, result, assets):
        super().validate_result(context, result, assets)
        text = result["replacement"]
        if not text.strip() or len(text.splitlines()) != 1 or "\n" in text or "\r" in text:
            raise AdapterError("Enter a nonempty, single-line title.")
