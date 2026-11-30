from benchmarks.reel_crop_audit import audit, horizontal_retention_bound, pan_conflict, reachable_edge


def test_pan_conflict_is_symmetric_and_requires_missing_beyond_the_limit():
    retained = [(3, 120.), (8, 270.)]
    witness = pan_conflict(1, 80., retained, 100., 10.)
    assert witness == dict(anchor=8, anchor_x=270., distance_px=190., limit_px=174., excess_px=16.)
    assert pan_conflict(1, 100., retained, 100., 10.) is None


def test_crop_and_detector_misses_are_independent():
    moment = dict(wide=False, positions_source_px=[[70., 50.], [225., 50.], None],
                  render_transform=dict(cw0=100, win_x=[0, 0, 0], sw=[100, 100, 100],
                                        sh=[100, 100, 100], ox=[0, 0, 0], oy=[0, 0, 0]))
    result = audit(moment, (300, 100), (100, 100), [(0, 70., 50.), (1, 225., 50.), (2, 71., 50.)],
                   fps=25., pan_limit=.5, position_tolerance=20.)
    assert (result["visible"], result["retained"], result["matched"], result["proven_conflicts"]) == (3, 2, 2, 1)
    assert result["frames"][1]["pan_conflict"]["anchor"] == 0
    assert result["frames"][2]["detector_error_px"] is None


def test_acceleration_can_prove_a_conflict_that_passes_the_pan_bound():
    retained = [(0, 50.), (10, 50.)]
    assert pan_conflict(5, 180., retained, 100., 20.) is None
    bound = reachable_edge(5, 1, retained, 11, 300., 100., 20., 1.)
    assert bound["status"] == "bounded"
    assert bound["source_x"] < 180


def test_frozen_and_reviewed_scores_use_visible_and_absent_rows(tmp_path):
    from benchmarks.reel_crop_audit import audit_reference

    moment = dict(wide=True, positions_source_px=[[70., 50.], [225., 50.], None], render_transform=None)
    trail = dict(source_size=(300, 100), output_size=(100, 100), fps=25.)
    frozen = tmp_path / "frozen.csv"
    reviewed = tmp_path / "reviewed.csv"
    header = "Frame,Visibility,X,Y\n"
    frozen.write_text(header + "0,1,50,50\n1,0,0,0\n2,1,50,50\n")
    reviewed.write_text(header + "0,1,70,50\n1,1,225,50\n")
    a, b = [audit_reference(path, trail, moment, .5, 10., None) for path in (frozen, reviewed)]
    assert a["detector"] == dict(tp=0, fp=2, fn=2, f1=0.)
    assert b["detector"] == dict(tp=2, fp=0, fn=0, f1=1.)
    assert a["reference_sha256"] != b["reference_sha256"]



def test_retention_bound_proves_an_omission_without_fixing_the_retained_set():
    # Either outside point fits independently with the central observation;
    # retaining both requires more motion than the two frame steps allow.
    labels = [(0, 30.), (1, 100.), (2, 170.)]
    result = horizontal_retention_bound(labels, 3, 200, 100, 10, 1.)
    assert result["status"] == "optimal"
    assert result["max_retained"] == 2
    assert result["relaxed_omitted_frames"] in ([0], [2])


def test_retention_bound_reports_space_in_a_relaxed_feasible_path():
    labels = [(0, 30.), (1, 100.), (2, 170.)]
    result = horizontal_retention_bound(labels, 3, 200, 100, 20, 1.)
    assert result == dict(status="optimal", max_retained=3, relaxed_omitted_frames=[])
