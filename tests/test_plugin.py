"""플러그인 도우미 테스트 (gh 호출 없음): python -m unittest discover tests"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hooks"))
import debate  # noqa: E402


class FakeGH:
    def __init__(self, labels):
        self.labels, self.comments, self.edits = set(labels), [], []

    def _run(self, args, write=False):
        return json.dumps({"title": "t", "labels": [{"name": l} for l in self.labels]})

    def comment(self, n, body):
        self.comments.append(body)

    def relabel(self, n, add=(), remove=()):
        self.edits.append((list(add), list(remove)))


class HomeTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.copy = self.tmp / "myproj-debate"
        (self.copy / "engine").mkdir(parents=True)
        (self.copy / "engine" / "relay.py").write_text("", encoding="utf-8")
        self.cache = self.tmp / "plugins" / "cache"

    def test_env_wins(self):
        self.assertEqual(debate.resolve_home({"DEBATE_RELAY_HOME": "D:/x"}, self.copy, self.cache), Path("D:/x"))

    def test_own_copy(self):
        self.assertEqual(debate.resolve_home({}, self.copy, self.cache), self.copy)

    def test_cache_copy_rejected(self):
        cached = self.cache / "debate-relay" / "debate-relay" / "0.1.0"
        (cached / "engine").mkdir(parents=True)
        (cached / "engine" / "relay.py").write_text("", encoding="utf-8")
        self.assertEqual(debate.resolve_home({}, cached, self.cache), debate.FALLBACK_HOME)

    def test_no_engine_falls_back(self):
        self.assertEqual(debate.resolve_home({}, self.tmp, self.cache), debate.FALLBACK_HOME)


class StopTest(unittest.TestCase):
    def test_removes_round_more_error(self):
        gh = FakeGH({"debate", "debate:r2", "debate:more", "debate:error"})
        debate.cmd_stop(gh, 1)
        self.assertEqual(gh.edits, [(["debate:human"], ["debate:error", "debate:more", "debate:r2"])])

    def test_refuses_while_running(self):
        gh = FakeGH({"debate", "debate:r2", "debate:running"})
        self.assertIn("실행 중", debate.cmd_stop(gh, 1))
        self.assertEqual(gh.edits, [])


class PushTest(unittest.TestCase):
    def test_human_gets_more_after_comment(self):
        gh = FakeGH({"debate", "debate:human"})
        debate.cmd_push(gh, 1, "B안으로 가되 비용 근거 보강")
        self.assertEqual(gh.comments, ["B안으로 가되 비용 근거 보강"])
        self.assertEqual(gh.edits, [(["debate:more"], [])])

    def test_in_progress_comment_only(self):
        gh = FakeGH({"debate", "debate:r2"})
        debate.cmd_push(gh, 1, "의견")
        self.assertEqual((len(gh.comments), gh.edits), (1, []))

    def test_rejects_model_like_header(self):
        gh = FakeGH({"debate", "debate:human"})
        self.assertIn("오류", debate.cmd_push(gh, 1, "[Claude 생각] 이렇게"))
        self.assertEqual(gh.comments, [])


def c(body):
    return {"body": body, "createdAt": "2026-12-09T10:00:00Z"}


class BoardTest(unittest.TestCase):
    def test_latest_round_sections_and_decisions(self):
        issue = {"number": 1, "title": "t", "url": "u", "state": "OPEN",
                 "labels": [{"name": "debate"}, {"name": "debate:human"}],
                 "comments": [
                     c("[Claude 독립 의견]\r\n\r\n### 대장 결정 필요\r\n옛 결정\n"
                       "<!-- debate-relay round=1 model=claude -->"),
                     c("[Claude 재반박·정리]\n\n### 합의된 점\n- A\n### 대장 결정 필요\r\n1. B안\n"
                       "<!-- debate-relay round=3 model=claude -->"),
                     c("﻿소제목 없는 본문\n<!-- debate-relay round=3 model=gemini -->"),
                 ]}
        s = debate.summarize(issue)
        self.assertEqual(s["phase"], "판정 대기")
        self.assertEqual(s["models"]["claude"]["round"], 3)
        self.assertEqual(s["decisions"], [{"model": "claude", "round": 3, "text": "1. B안"}])
        self.assertEqual(s["models"]["gemini"]["sections"], [["본문", "소제목 없는 본문"]])

    def test_legacy_issue_without_markers(self):
        issue = {"number": 4, "title": "t", "url": "u", "state": "OPEN",
                 "labels": [{"name": "open-question"}],
                 "comments": [c("[Claude 독립 의견]\n\n### 핵심 입장\n옛"),
                              c("[Claude 반박 → Gemini 독립 의견]\n\n### 수용\n새")]}
        s = debate.summarize(issue)
        self.assertEqual(s["phase"], "수동 진행")
        self.assertEqual(s["models"]["claude"]["sections"], [["수용", "새"]])
        empty = {**issue, "comments": []}
        self.assertEqual(debate.summarize(empty)["phase"], "토론 전")

    def test_decision_comment_marks_decided(self):
        issue = {"number": 1, "title": "t", "url": "u", "state": "OPEN", "labels": [],
                 "comments": [c("[결정] B안으로 간다")]}
        self.assertTrue(debate.summarize(issue)["isDecided"])


class StatusMdTest(unittest.TestCase):
    def test_relative_links_become_github(self):
        md = "[0001](decisions/0001-a.md) [x](https://a.b) [y](#top)"
        out = debate.link_to_github(md, "o/r")
        self.assertIn("](https://github.com/o/r/blob/main/docs/decisions/0001-a.md)", out)
        self.assertIn("](https://a.b)", out)
        self.assertIn("](#top)", out)


if __name__ == "__main__":
    unittest.main()
