#!/usr/bin/env python3
"""Regression tests for lieflat-less-ai-tone detection & reporting fixes."""
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DETECT = ROOT / "scripts" / "detect.py"
REPORT = ROOT / "scripts" / "report.py"


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def test_500_hanzi_boundary():
    with tempfile.TemporaryDirectory() as td:
        p499 = Path(td) / "499.md"
        p499.write_text("测试" * 249 + "字", encoding="utf-8")
        r1 = run(["python3", str(DETECT), str(p499)])
        assert r1.returncode == 1, f"Expected exit 1 for 499 hanzi, got {r1.returncode}"

        p500 = Path(td) / "500.md"
        p500.write_text("测试" * 250, encoding="utf-8")
        r2 = run(["python3", str(DETECT), str(p500), "--json"])
        assert r2.returncode == 0, f"Expected exit 0 for 500 hanzi, got {r2.returncode}: {r2.stderr}"
        data = json.loads(r2.stdout)
        assert data["meta"]["汉字数"] == 500


def test_url_and_multicolon_and_iso3_questions():
    with tempfile.TemporaryDirectory() as td:
        doc = Path(td) / "doc.md"
        doc.write_text(
            "# 标题\n\n"
            "张伟：核心是：我们先看接口 https://api.example.com/v1/health 和 http://localhost:8080/metrics 的日志。\n\n"
            "业务部门需要什么数据？系统能够提供什么权限？出错之后由谁来兜底？\n\n"
            + ("这是用于凑足五百汉字门槛的常规工程说明段落，主要描述服务治理、监控告警、链路追踪以及自动化灰度发布的基本流程。" * 10),
            encoding="utf-8",
        )
        cand_path = Path(td) / "cand.json"
        r = run(["python3", str(DETECT), str(doc), "--candidates", "--out", str(cand_path)])
        assert r.returncode == 0
        c = json.loads(cand_path.read_text(encoding="utf-8"))
        befores = [x["colon_before"] for x in c["colon"]]
        assert not any("http" in b for b in befores), f"URL leaked into colon candidates: {befores}"
        assert "张伟" in befores and "核心是" in befores, f"Missed multi-colon on same line: {befores}"
        assert len(c["iso3"]) >= 1, "Missed 3-sentence parallel questions without commas"


def test_pure_text_headings_and_cv_threshold():
    with tempfile.TemporaryDirectory() as td:
        doc = Path(td) / "headings.md"
        doc.write_text(
            "01 第一部分\n\n"
            + ("这是一个用来测试纯文本小节标题和句长变异系数的标准段落。" * 4) + "短句。\n\n"
            + "02 第二部分\n\n"
            + ("这一节用来测试节长计算是否能够正确识别没有井号的数字标题。" * 4) + "再加一句很长很长的话来拉大句子长度的方差和起伏节奏，确保超过人类中位数。\n\n"
            + "03 第三部分\n\n"
            + ("最后一节同样包含足够多的汉字以满足五百字的最低检测要求。" * 12),
            encoding="utf-8",
        )
        r = run(["python3", str(DETECT), str(doc), "--json"])
        assert r.returncode == 0
        d = json.loads(r.stdout)
        assert d["meta"]["小标题数"] == 3, f"Expected 3 headings, got {d['meta']['小标题数']}"
        assert d["structure"]["节长CV"] is not None


def test_report_arrows_and_sampled_cohesion():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        b_md, a_md = td / "b.md", td / "a.md"
        b_md.write_text("# 标题\n\n" + "不是技术问题，而是认知问题。核心是：我们要改变思路。" * 35, encoding="utf-8")
        a_md.write_text("# 标题\n\n" + "核心问题在于认知，我们需要改变思路。" * 40, encoding="utf-8")
        b_json, a_json = td / "b.json", td / "a.json"
        b_json.write_text(run(["python3", str(DETECT), str(b_md), "--json"]).stdout, encoding="utf-8")
        a_json.write_text(run(["python3", str(DETECT), str(a_md), "--json"]).stdout, encoding="utf-8")

        # Simulated sampled cohesion with non-contiguous idx (0, 2, 4, 6, 8, 10)
        sem_json = td / "sem.json"
        sem_json.write_text(json.dumps({
            "meta": {"truncated": {"cohesion": 60}},
            "cohesion": [
                {"type": "cohesion", "idx": i * 2, "line": i * 4, "label": "明确承接", "confidence": "高"}
                for i in range(12)
            ],
        }, ensure_ascii=False), encoding="utf-8")

        out_md = td / "rep.md"
        out_html = td / "rep.html"
        assert run(["python3", str(REPORT), str(b_md), str(a_md), str(b_json), str(a_json),
                    "--semantic", str(sem_json), "--out", str(out_md), "--format", "md"]).returncode == 0
        assert run(["python3", str(REPORT), str(b_md), str(a_md), str(b_json), str(a_json),
                    "--semantic", str(sem_json), "--out", str(out_html), "--format", "html"]).returncode == 0

        md_txt = out_md.read_text(encoding="utf-8")
        html_txt = out_html.read_text(encoding="utf-8")
        assert "| 不是A而是B 对举 | " in md_txt and "| ↓ |" in md_txt, "Markdown arrows should show ↓ when density drops"
        assert '<span class="down">↓</span>' in html_txt, "HTML arrows should show green ↓ when density drops"
        assert "最长连续连环 1 个接口" in md_txt, f"Sampled non-contiguous cohesion should not sum to 6:\n{md_txt}"


if __name__ == "__main__":
    test_500_hanzi_boundary()
    test_url_and_multicolon_and_iso3_questions()
    test_pure_text_headings_and_cv_threshold()
    test_report_arrows_and_sampled_cohesion()
    print("ALL REGRESSION TESTS PASSED!")
