"""CSV cell collaboration with a fixed source version and explicit row/column scope."""

import csv
import io

from coat.contracts import AdapterError, PreparedTask, PreparedChange, Write
from .files import read_source, snapshot, checked_snapshot, copy_path, require_no_assets, require_no_options
from .compose import same_source, unique_changes


def parse_table(data):
    try:
        text = data.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except (UnicodeError, csv.Error) as exc:
        raise AdapterError("Use a UTF-8 comma-separated CSV file.", "invalid_source") from exc
    if len(rows) < 2 or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
        raise AdapterError("CSV requires a header and rectangular data rows.", "invalid_source")
    return rows


class TableAdapter:
    kind = "csv.cells"
    version = 1

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if not binding or set(config) - {"numeric"}:
            raise AdapterError("Select cells in a saved CSV file.", "invalid_config")
        path, data = read_source(binding.get("path"))
        rows = parse_table(data)
        selected = binding.get("cells", [])
        if not isinstance(selected, list) or not 1 <= len(selected) <= 128:
            raise AdapterError("Choose 1–128 CSV cells.", "invalid_scope")
        cells, ids = [], set()
        numeric = config.get("numeric", [])
        if not isinstance(numeric, list):
            raise AdapterError("numeric must list selected cell identifiers.")
        for rc in selected:
            if not isinstance(rc, list) or len(rc) != 2 or any(type(v) is not int for v in rc):
                raise AdapterError("Each cell is [data-row, column], both zero-based.", "invalid_scope")
            r, c = rc
            if not 0 <= r < len(rows) - 1 or not 0 <= c < len(rows[0]):
                raise AdapterError("Cell is outside the table.", "invalid_scope")
            key = f"{r}:{c}"
            if key in ids:
                raise AdapterError("Select each cell once.", "invalid_scope")
            ids.add(key)
            value = rows[r + 1][c]
            spec = {"type": "string", "maxLength": 10000}
            if key in numeric:
                try:
                    value = float(value)
                except ValueError:
                    raise AdapterError("Selected numeric cell does not contain a number.")
                import math

                if not math.isfinite(value):
                    raise AdapterError("Numeric cells must be finite.")
                spec = {"type": "number"}
            cells.append(
                {"path": key, "label": f"{rows[0][c]} · row {r + 1}", "value": value, "schema": spec}
            )
        if set(numeric) - ids:
            raise AdapterError("Numeric constraints refer outside the selected cells.")
        schema = {
            "type": "object",
            "properties": {
                "values": {
                    "type": "object",
                    "properties": {f["path"]: f["schema"] for f in cells},
                    "required": [f["path"] for f in cells],
                    "additionalProperties": False,
                }
            },
            "required": ["values"],
            "additionalProperties": False,
        }
        return PreparedTask({"fields": cells}, schema, self.kind, {}, snapshot(path, data, cells=selected))

    def validate_result(self, context, result, assets):
        require_no_assets(assets)
        from .fields import FieldsAdapter

        FieldsAdapter().validate_result(context, result, assets)

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        require_no_options(options)
        self.validate_result(context, result, assets)
        source, data, check = checked_snapshot(binding)
        rows = parse_table(data)
        allowed = {f"{r}:{c}" for r, c in binding["cells"]}
        if set(result["values"]) != allowed:
            raise AdapterError("The result does not match the saved cell selection.", "scope_violation")
        changes = []
        for key, value in result["values"].items():
            r, c = map(int, key.split(":"))
            changes.append({"path": key, "before": rows[r + 1][c], "after": value})
            rows[r + 1][c] = str(value)
        stream = io.StringIO(newline="")
        csv.writer(stream, lineterminator="\r\n" if b"\r\n" in data else "\n").writerows(rows)
        encoded = stream.getvalue().encode("utf-8")
        if data.startswith(b"\xef\xbb\xbf"):
            encoded = b"\xef\xbb\xbf" + encoded
        return PreparedChange(
            {"kind": self.kind, "changes": changes},
            [check],
            [Write(copy_path(source, operation_id), encoded, "text/csv; charset=utf-8")],
        )

    def compose(self, selections, operation_id, export_dir):
        binding = same_source(selections)
        for i in selections:
            self.plan(i.context, i.binding, i.result, i.assets, i.options, operation_id, export_dir)
        values = unique_changes([i.result["values"] for i in selections])
        context = {"fields": [f for i in selections for f in i.context["fields"]]}
        merged = dict(binding, cells=[c for i in selections for c in i.binding["cells"]])
        return self.plan(context, merged, {"values": values}, {}, {}, operation_id, export_dir)
