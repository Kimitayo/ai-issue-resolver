import csv

from src.common.schemas import CriterionResult
from src.evaluation.calibration import VARIANTS, build_cases, export, judge_cases


def test_cases_are_shuffled_reproducibly_with_neutral_ids():
    cases = build_cases()
    assert [c.case_id for c in cases] == [f'c{i:02d}' for i in range(1, len(VARIANTS) + 1)]
    assert [c.kind for c in cases] == [c.kind for c in build_cases()]
    assert [c.kind for c in cases] != [v[0] for v in VARIANTS]


def test_patches_are_valid_diffs():
    assert all(c.patch.startswith(('--- a/', '--- /dev/null')) for c in build_cases())


def test_export_hides_case_kind_and_never_overwrites_labels(tmp_path):
    export(tmp_path)
    sheet = (tmp_path / 'labeling.md').read_text()
    assert all(f'## {c.case_id}' in sheet for c in build_cases())
    assert not any(kind in sheet for kind, *_ in VARIANTS)
    labels = tmp_path / 'human_labels.csv'
    labels.write_text('case_id,human_score,notes\nc01,1,ok\n')
    export(tmp_path)
    assert labels.read_text() == 'case_id,human_score,notes\nc01,1,ok\n'


def test_judge_scores_every_case_each_run(tmp_path):

    def fake_judge(case, criterion, result):
        return CriterionResult(criterion_id=criterion.criterion_id, score=0.5, evidence='x')
    judge_cases(tmp_path, runs=2, judge=fake_judge)
    rows = list(csv.DictReader((tmp_path / 'judge_scores.csv').open()))
    assert len(rows) == 2 * len(VARIANTS) and {r['judge_score'] for r in rows} == {'0.5'}
