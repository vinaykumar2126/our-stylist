from scripts.compare_providers import discover_outfits, summarize


def test_discover_outfits_subfolders_and_loose_images(tmp_path):
    (tmp_path / "nye").mkdir()
    (tmp_path / "nye" / "2-heels.jpg").write_bytes(b"x")
    (tmp_path / "nye" / "1-dress.jpg").write_bytes(b"x")
    (tmp_path / "empty").mkdir()
    (tmp_path / "1-top.png").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignored")

    outfits = discover_outfits(tmp_path)

    assert set(outfits) == {"nye", "outfit"}  # empty folder and non-images skipped
    assert [p.name for p in outfits["nye"]] == ["1-dress.jpg", "2-heels.jpg"]  # worn in order


def test_summarize_reports_success_rate_and_unknown_cost():
    rows = [
        {"provider": "a", "ok": True, "seconds": 10, "cost_usd": 0.1},
        {"provider": "a", "ok": False, "seconds": None, "cost_usd": None},
        {"provider": "b", "ok": True, "seconds": 4, "cost_usd": None},
    ]
    by_name = {s["provider"]: s for s in summarize(rows)}
    assert by_name["a"] == {
        "provider": "a",
        "success": "1/2",
        "avg_seconds": 10.0,
        "total_cost_usd": 0.1,
    }
    assert by_name["b"]["total_cost_usd"] is None  # price not configured yet
