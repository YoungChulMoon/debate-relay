"""엔진 라운드 진행 테스트 (모델·gh 호출 없음, 가짜 객체만): python -m unittest discover tests"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "hooks"))
import relay  # noqa: E402
import debate  # noqa: E402


class FakeGH:
    """댓글을 올리면 view 결과에도 반영되는 가짜 gh."""

    def __init__(self, labels, comments=()):
        self.labels, self.comments, self.edits = set(labels), list(comments), []

    def view(self, n):
        return {"number": n, "title": "t", "url": "u", "body": "본문",
                "labels": sorted(self.labels), "comments": [dict(c) for c in self.comments]}

    def comment(self, n, body):
        self.comments.append({"body": body, "createdAt": "2026-12-09T10:00:00Z"})

    def relabel(self, n, add=(), remove=()):
        self.edits.append((list(add), list(remove)))
        self.labels = (self.labels | set(add)) - set(remove)


def answer(model):
    return {"body": f"[{relay.NAMES[model]} 독립 의견]\n\n의견\n<!-- debate-relay round=1 model={model} -->",
            "createdAt": "2026-12-09T09:00:00Z"}


class RoundTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "work" / "docs" / "decisions").mkdir(parents=True)
        self.cfg = {"repo": "o/r", "workdir": str(tmp / "work"), "max_rounds": 2, "sync_repo": False}
        self.state = relay.State(tmp / "state.json")
        self.calls = []
        patches = [mock.patch.object(relay, "RUNS", tmp / "runs"),
                   mock.patch.object(relay, "run_with_retry", self.fake_run)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def fake_run(self, cfg, model, pf):
        kind = "final" if pf.name.endswith("final.prompt.md") else "round"
        self.calls.append((model, kind, pf.read_text(encoding="utf-8")))
        if kind == "final" and getattr(self, "final_fails", False):
            raise relay.RunError("시간 초과")
        text = "### 합의\n- A\n\n### 대장 결정 필요\n1. B안" if kind == "final" else f"{model} 반박"
        return text, {"duration_s": 1}

    def run_round(self, gh, n):
        relay.Relay(self.cfg, self.state, gh).run_round(1, n)

    def test_last_round_adds_conclusion_then_waits(self):
        gh = FakeGH({"debate", "debate:r2"}, [answer("claude"), answer("gemini")])
        self.run_round(gh, 2)
        bodies = [c["body"] for c in gh.comments[2:]]
        self.assertEqual(len(bodies), 4)  # Claude, Gemini, 결론, 판정 대기
        self.assertTrue(bodies[2].startswith("[중계 결론] 2라운드 종합"))
        self.assertIn("<!-- debate-relay round=2 model=final -->", bodies[2])
        self.assertIn("판정 대기", bodies[3])
        self.assertIn("debate:human", gh.labels)
        # 결론 프롬프트는 방금 올린 두 R2 댓글을 읽는다
        final_prompt = [p for m, k, p in self.calls if k == "final"][0]
        self.assertIn("claude 반박", final_prompt)
        self.assertIn("gemini 반박", final_prompt)
        self.assertEqual([m for m, k, _ in self.calls if k == "final"], ["claude"])

    def test_conclusion_failure_still_waits_for_human(self):
        self.final_fails = True
        gh = FakeGH({"debate", "debate:r2"}, [answer("claude"), answer("gemini")])
        self.run_round(gh, 2)
        self.assertIn("결론 정리는 실패했습니다", gh.comments[-1]["body"])
        self.assertIn("debate:human", gh.labels)

    def test_first_round_moves_on_without_conclusion(self):
        gh = FakeGH({"debate", "debate:r1"})
        self.run_round(gh, 1)
        self.assertIn("debate:r2", gh.labels)
        self.assertFalse(any(k == "final" for _, k, _ in self.calls))

    def test_legacy_thread_gets_one_round_then_conclusion(self):
        # 엔진 이전 댓글(표식 없음)만 있는 이슈: 1라운드를 재반박·정리로 돌리고 바로 결론
        old = [{"body": "[Gemini 독립 의견]\n\n의견", "createdAt": "2026-12-08T05:48:04Z"},
               {"body": "[Claude 반박 → Gemini 독립 의견]\n\n반박", "createdAt": "2026-12-08T05:58:59Z"}]
        gh = FakeGH({"debate", "debate:r1"}, old)
        self.run_round(gh, 1)
        round_prompts = [p for _, k, p in self.calls if k == "round"]
        self.assertTrue(all("재반박과 정리" in p for p in round_prompts))
        self.assertTrue(gh.comments[-2]["body"].startswith("[중계 결론] 1라운드 종합"))
        self.assertIn("debate:human", gh.labels)
        self.assertNotIn("debate:r2", gh.labels)

    def test_prompts_list_adrs(self):
        d = Path(self.cfg["workdir"]) / "docs" / "decisions"
        (d / "0005-토론-라운드-정책.md").write_text("# ADR-0005: 토론 라운드 정책\n\n- 상태: 결정 (2026-12-09)\n",
                                                encoding="utf-8")
        gh = FakeGH({"debate", "debate:r1"})
        self.run_round(gh, 1)
        prompt = self.calls[0][2]
        self.assertIn("`docs/decisions/0005-토론-라운드-정책.md`: ADR-0005: 토론 라운드 정책 (상태: 결정 (2026-12-09))", prompt)
        # 분량 규칙은 긴 토론 자료 뒤, 프롬프트 맨 끝에 온다 (#4 분량 초과 대응)
        tail = prompt[prompt.index("# 토론 자료"):]
        self.assertIn("# 출력 전 점검", tail)
        self.assertIn("최대 3,000자", tail)

    def test_human_name_from_config(self):
        gh = FakeGH({"debate", "debate:r1"})
        self.cfg["human"] = "팀장"
        self.run_round(gh, 1)
        prompt = self.calls[0][2]
        self.assertIn('사람인 "팀장"', prompt)
        self.assertNotIn("{human}", prompt)
        self.assertEqual(relay.human_name({}), "사람")

    def test_final_prompt_tail_and_length_footer(self):
        gh = FakeGH({"debate", "debate:r2"}, [answer("claude"), answer("gemini")])
        self.run_round(gh, 2)
        final_prompt = [p for _, k, p in self.calls if k == "final"][0]
        self.assertIn("최대 2,500자", final_prompt[final_prompt.index("# 토론 자료"):])
        bodies = [c["body"] for c in gh.comments[2:]]
        self.assertIn(f"· {len('claude 반박')}자_", bodies[0])
        self.assertRegex(bodies[2], r"· 결론 · 1초 · [\d,]+자_")


class BoardFinalTest(unittest.TestCase):
    def test_board_uses_conclusion_decisions(self):
        issue = {"number": 1, "title": "t", "url": "u", "state": "OPEN",
                 "labels": [{"name": "debate"}, {"name": "debate:human"}],
                 "comments": [
                     {"body": "[Claude 반박]\n\n### 대장 결정 필요\nC안\n<!-- debate-relay round=2 model=claude -->"},
                     {"body": "[Gemini 반박]\n\n### 수정된 내 입장\nG\n<!-- debate-relay round=2 model=gemini -->"},
                     {"body": "[중계 결론] 2라운드 종합\n\n### 합의\n- A\n\n### 대장 결정 필요\n1. B안\n"
                              "<!-- debate-relay round=2 model=final -->"},
                 ]}
        s = debate.summarize(issue)
        self.assertEqual(sorted(s["models"]), ["claude", "gemini"])
        self.assertEqual([(d["model"], d["text"]) for d in s["decisions"]], [("final", "1. B안")])


class StateLockTest(unittest.TestCase):
    """Windows에서 누가 state.json을 읽는 순간 os.replace가 거부돼도 엔진은 멈추지 않는다."""

    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "state.json"
        self.state = relay.State(self.path)
        self.real = os.replace
        p = mock.patch.object(relay.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def test_retries_then_writes(self):
        calls = []

        def flaky(src, dst):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(5, "액세스가 거부되었습니다")
            self.real(src, dst)

        with mock.patch.object(relay.os, "replace", flaky):
            self.state.update(lambda d: d.update(last_error="x"))
        self.assertEqual(len(calls), 3)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["last_error"], "x")

    def test_gives_up_without_raising(self):
        with mock.patch.object(relay.os, "replace", side_effect=PermissionError(5, "거부")):
            self.state.update(lambda d: d.update(last_error="y"))  # 예외 없이 넘어가야 함
        self.assertEqual(self.state.data["last_error"], "y")


if __name__ == "__main__":
    unittest.main()


class DefaultCmdTest(unittest.TestCase):
    def test_windows_uses_fixed_paths(self):
        self.assertEqual(relay.default_cmd("claude", windows=True), "%APPDATA%/npm/claude.cmd")
        self.assertTrue(relay.default_cmd("gemini", windows=True).endswith("agy.exe"))

    def test_posix_looks_up_path(self):
        with mock.patch.object(relay.shutil, "which", lambda n: f"/opt/bin/{n}"):
            self.assertEqual(relay.default_cmd("gemini", windows=False), "/opt/bin/agy")
        with mock.patch.object(relay.shutil, "which", lambda n: None):
            self.assertEqual(relay.default_cmd("claude", windows=False), "claude")
