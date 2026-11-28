"""GET /api/opamp/config shows the config as written, not the collector's report with every default."""
import yaml

from app.routers import opamp

BASE = """# base file
processors:
  resourcedetection:
    detectors: [env, system]
service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [resourcedetection]
"""


def _base(tmp_path, monkeypatch):
    f = tmp_path / "config.yaml"
    f.write_text(BASE)
    monkeypatch.setenv("OTELCOL_DEFAULT_CONFIG", str(f))


def test_nothing_applied_is_the_base_file_verbatim(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    assert opamp.written_config("", "") == (BASE, "base")


def test_applied_config_is_merged_maps_deep_lists_replaced(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    text, source = opamp.written_config("abc", "processors:\n  batch: {}\nservice:\n  pipelines:\n    traces:\n      processors: [batch]\n")
    cfg = yaml.safe_load(text)
    assert source == "base+applied"
    assert set(cfg["processors"]) == {"resourcedetection", "batch"}
    assert cfg["service"]["pipelines"]["traces"] == {"receivers": ["otlp"], "processors": ["batch"]}


def test_unknown_applied_body_or_missing_file_falls_back(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    assert opamp.written_config("abc", "") == (None, "effective")
    monkeypatch.setenv("OTELCOL_DEFAULT_CONFIG", str(tmp_path / "missing.yaml"))
    assert opamp.written_config("", "") == (None, "effective")
