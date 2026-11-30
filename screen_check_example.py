import argparse
import base64
import json
import tempfile
import unittest
from pathlib import Path

from tests.support import Site, rgb8


FIXTURE = Path(__file__).resolve().parent / "samples" / "screen_check.json"


def load_fixture(site, data):
    rasters = {}
    for frame in data["frames"]:
        frame_id = frame["frame_id"]
        width, height = frame["width"], frame["height"]
        pixels = bytes.fromhex(frame["rgb_hex"])
        site.upload(frame_id, frame["source"], width, height, rgb8(width, height, pixels))
        rasters[frame_id] = {"top": pixels[:width * 3], "bottom": pixels[-width * 3:]}
    site.post("/release", show_id=data["show_id"], scenes=data["scenes"])
    return data["show_id"], rasters


def baseline(site, show):
    verify = unittest.TestCase()
    first = site.play(show, "aux", "Band-A", "a")
    site.post("/stage", show_id=show, screen="aux", frame_id="Band-B")
    verify.assertEqual(site.post("/present", show_id=show, screen="aux", frame_id="Band-A",
                                 operation_id="a"), first)
    main = site.play(show, "main", "Band-A", "m")
    second = site.post("/present", show_id=show, screen="aux", frame_id="Band-B", operation_id="b")
    third = site.play(show, "aux", "Band-A", "c")
    actual = [(item["frame_id"], item["scene"], item["sequence"]) for item in (first, second, third)]
    verify.assertEqual(actual, [("Band-A", 8, 1), ("Band-B", 8, 2), ("Band-A", 8, 3)])
    verify.assertEqual(main["sequence"], 1)
    return {"aux": [first, second, third], "main": main}


def feature(site, show, rasters):
    verify = unittest.TestCase()

    def check(check_id, action, **fields):
        return site.post("/screen-check", check_id=check_id, action=action, **fields)

    def finish(check_id, sample_id, pixels, **options):
        return check(check_id, "finish", sample_id=sample_id,
                     rgb_b64=base64.b64encode(pixels).decode("ascii"), **options)

    def sample(check_id, band, sample_id, pixels):
        check(check_id, "start", band=band, sample_id=sample_id)
        return finish(check_id, sample_id, pixels)

    def flip(frame_id, operation_id, **options):
        return site.post("/present", show_id=show, screen="aux", frame_id=frame_id,
                         operation_id=operation_id, **options)

    first = site.play(show, "aux", "Band-A", "a")
    check("late", "open", show_id=show, screen="aux")
    check("late", "start", band="top", sample_id="late-top")
    site.post("/stage", show_id=show, screen="aux", frame_id="Band-B")
    flip("Band-B", "b", expected=409)
    verify.assertEqual(site.get("/current", show_id=show, screen="aux")["sequence"], 1)
    verify.assertEqual(flip("Band-A", "a"), first)
    verify.assertEqual(site.play(show, "main", "Band-A", "m")["sequence"], 1)
    finish("late", "late-top", rasters["Band-A"]["top"])
    sample("late", "bottom", "late-bottom", rasters["Band-A"]["bottom"])
    verify.assertEqual(flip("Band-B", "b")["sequence"], 2)
    check("late", "report", sample_id="late-bottom")
    site.restart()
    waiting = check("late", "inspect")
    verify.assertEqual(waiting["status"], "pending")
    verify.assertEqual(waiting["bands"], {"top": "sampled", "bottom": "reported"})
    signed = check("late", "report", sample_id="late-top")
    verify.assertEqual(signed["status"], "issued")
    certificate = signed["certificate"]
    for field, value in {"show_id": show, "screen": "aux", "frame_id": "Band-A", "operation_id": "a",
                         "samples": {"top": "late-top", "bottom": "late-bottom"}}.items():
        verify.assertEqual(certificate[field], value)
    verify.assertEqual(check("late", "report", sample_id="late-top")["certificate"], certificate)
    finish("late", "late-top", rasters["Band-B"]["top"], expected=409)

    gap = check("gap", "open", show_id=show, screen="aux")
    sample("gap", "top", "gap-top", rasters["Band-B"]["top"])
    site.post("/stage", show_id=show, screen="aux", frame_id="Band-A")
    policy = gap["policy"]
    verify.assertIn(policy, ("continuous", "per_band"))
    if policy == "continuous":
        flip("Band-A", "c", expected=409)
        sample("gap", "bottom", "gap-bottom", rasters["Band-B"]["bottom"])
        verify.assertEqual(flip("Band-A", "c")["sequence"], 3)
        check("gap", "report", sample_id="gap-bottom")
        gap_result = check("gap", "report", sample_id="gap-top")
        verify.assertEqual(gap_result["status"], "issued")
        verify.assertEqual(gap_result["certificate"]["operation_id"], "b")
    else:
        verify.assertEqual(flip("Band-A", "c")["sequence"], 3)
        site.play(show, "aux", "Band-B", "d")
        check("gap", "start", band="bottom", sample_id="gap-bottom", expected=409)
        gap_result = check("gap", "report", sample_id="gap-top")
        verify.assertEqual(gap_result["status"], "interrupted")
        verify.assertIsNone(gap_result["certificate"])

    visible = site.get("/current", show_id=show, screen="aux")["frame_id"]
    other = "Band-B" if visible == "Band-A" else "Band-A"
    check("wrong-row", "open", show_id=show, screen="aux")
    sample("wrong-row", "top", "wrong-top", rasters[visible]["top"])
    sample("wrong-row", "bottom", "wrong-bottom", rasters[other]["bottom"])
    check("wrong-row", "report", sample_id="wrong-top")
    mismatch = check("wrong-row", "report", sample_id="wrong-bottom")
    verify.assertEqual(mismatch["status"], "mismatch")
    verify.assertIsNone(mismatch["certificate"])
    return {"late_report": signed, "gap": gap_result, "wrong_row": mismatch}


def main():
    parser = argparse.ArgumentParser(description="Exhibition screen-check exercise")
    parser.add_argument("--feature", action="store_true")
    args = parser.parse_args()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="exhibition-bands-") as directory:
        site = Site(Path(directory) / "screen.sqlite3")
        site.start()
        try:
            show, rasters = load_fixture(site, fixture)
            result = feature(site, show, rasters) if args.feature else baseline(site, show)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        finally:
            site.stop()


if __name__ == "__main__":
    main()
