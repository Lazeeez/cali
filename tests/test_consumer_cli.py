"""End-to-end tests for consumer CLI commands (demo, doctor, verify, diff, html export)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from cali.cli import app
from cali.exporters import export_certificate
from cali.sweep import verify_certificate

runner = CliRunner()


def test_demo_verify_diff_html_export_and_tamper_detection_e2e(tmp_path: Path) -> None:
    demo_dir = tmp_path / "demo_out"
    res = runner.invoke(app, ["demo", "--out-dir", str(demo_dir)])
    assert res.exit_code == 0, res.output

    cert_path = demo_dir / "demo_billing.calidiff.json"
    html_path = demo_dir / "demo_report.html"
    py_path = demo_dir / "test_demo_regressions.py"
    assert cert_path.exists()
    assert html_path.exists()
    assert py_path.exists()

    html_txt = html_path.read_text(encoding="utf-8")
    assert "Cali Migration Certificate" in html_txt
    assert "gpt-6.1-terra" in html_txt

    # CLI verify passes on untampered certificate
    ver_ok = runner.invoke(app, ["verify", str(cert_path)])
    assert ver_ok.exit_code == 0, ver_ok.output
    assert "HASH VERIFIED" in ver_ok.output

    # CLI diff displays confirmed counterexamples cleanly
    diff_res = runner.invoke(app, ["diff", str(cert_path)])
    assert diff_res.exit_code == 0, diff_res.output

    # Tampering with a single field causes verify to fail with exit code 1
    cert = json.loads(cert_path.read_text(encoding="utf-8"))
    ok, _, _ = verify_certificate(cert)
    assert ok is True
    cert["candidates"][0]["confirmed_regression_count"] = 999
    ok_bad, _, _ = verify_certificate(cert)
    assert ok_bad is False

    tampered_path = tmp_path / "tampered.calidiff.json"
    tampered_path.write_text(json.dumps(cert), encoding="utf-8")
    ver_bad = runner.invoke(app, ["verify", str(tampered_path)])
    assert ver_bad.exit_code == 1
    assert "TAMPERED" in ver_bad.output

    # Standalone export_certificate(..., "html", ...) works cleanly
    extra_html = export_certificate(cert_path, "html", tmp_path / "extra.html")
    assert extra_html.exists()


def test_doctor_command_runs_cleanly() -> None:
    res = runner.invoke(app, ["doctor"])
    assert res.exit_code == 0, res.output
    assert "Python Runtime" in res.output
    assert "MigBench-v1 Test" in res.output
