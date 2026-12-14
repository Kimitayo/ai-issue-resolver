import os

import app.main as ui


def test_saved_reports_lists_previous_runs_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(ui, 'RESULTS_DIR', tmp_path)
    assert ui.saved_reports() == []
    old, new = tmp_path / 'three-cases-v2' / 'report.md', tmp_path / 'streamlit' / 'run_1' / 'report.md'
    for i, path in enumerate((old, new)):
        path.parent.mkdir(parents=True)
        path.write_text('# relatório')
        os.utime(path, (1_000 + i, 1_000 + i))
    assert ui.saved_reports() == [new, old]
