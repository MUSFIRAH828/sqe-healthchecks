"""Custom mutation operators based on our business rules (BR1, BR2, BR3, BR5).

mutmut mutates generic things (operators, constants). These operators mutate the
business rules on purpose, so a survivor points at a missing business-rule test.

Operators
  BOUNDARY    BR1: move each limit of timeout/grace by one (60 -> 59/61, 31536000 -> 31535999/31536001)
  CONNECTIVE  BR2 and related decisions: swap and/or, or drop one condition
  STATUS      BR3: swap the status given by a success/fail ping
  THRESHOLD   other numeric limits in Check.ping (100-char body, 200-char user agent, every 100th ping)

Use (repository root, virtual environment active):
  python scripts/custom_mutants.py            # runs every mutant, prints a table, writes custom_mutants_report.md
Exit code 1 if any mutant survives, so it can also be used as a CI step.
Each mutant is applied to the real file, the unit tests are run, and the file is restored.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = "hc/api/models.py"
VIEWS = "hc/api/views.py"

# (operator, id, file, original text, mutated text, rule)
MUTANTS = [
    ("BOUNDARY", "B1", VIEWS, "grace: td | None = Field(None, ge=60, le=31536000)", "grace: td | None = Field(None, ge=59, le=31536000)", "BR1 grace min 60 -> 59"),
    ("BOUNDARY", "B2", VIEWS, "grace: td | None = Field(None, ge=60, le=31536000)", "grace: td | None = Field(None, ge=61, le=31536000)", "BR1 grace min 60 -> 61"),
    ("BOUNDARY", "B3", VIEWS, "grace: td | None = Field(None, ge=60, le=31536000)", "grace: td | None = Field(None, ge=60, le=31535999)", "BR1 grace max -> 31535999"),
    ("BOUNDARY", "B4", VIEWS, "grace: td | None = Field(None, ge=60, le=31536000)", "grace: td | None = Field(None, ge=60, le=31536001)", "BR1 grace max -> 31536001"),
    ("BOUNDARY", "B5", VIEWS, "timeout: td | None = Field(None, ge=60, le=31536000)", "timeout: td | None = Field(None, ge=59, le=31536000)", "BR1 timeout min 60 -> 59"),
    ("BOUNDARY", "B6", VIEWS, "timeout: td | None = Field(None, ge=60, le=31536000)", "timeout: td | None = Field(None, ge=61, le=31536000)", "BR1 timeout min 60 -> 61"),
    ("BOUNDARY", "B7", VIEWS, "timeout: td | None = Field(None, ge=60, le=31536000)", "timeout: td | None = Field(None, ge=60, le=31535999)", "BR1 timeout max -> 31535999"),
    ("BOUNDARY", "B8", VIEWS, "timeout: td | None = Field(None, ge=60, le=31536000)", "timeout: td | None = Field(None, ge=60, le=31536001)", "BR1 timeout max -> 31536001"),
    ("CONNECTIVE", "C1", MODELS, 'if self.status == "paused" and self.manual_resume:', 'if self.status == "paused" or self.manual_resume:', "BR2 and -> or"),
    ("CONNECTIVE", "C2", MODELS, 'if self.status == "paused" and self.manual_resume:', 'if self.status == "paused":', "BR2 drop manual_resume"),
    ("CONNECTIVE", "C3", MODELS, 'if self.status == "paused" and self.manual_resume:', "if self.manual_resume:", "BR2 drop paused"),
    ("CONNECTIVE", "C4", MODELS, 'elif action == "fail" or rid is None:', 'elif action == "fail" and rid is None:', "start mark: or -> and"),
    ("CONNECTIVE", "C5", MODELS, "if len(body) > 100 and settings.S3_BUCKET:", "if len(body) > 100 or settings.S3_BUCKET:", "S3 upload: and -> or"),
    ("STATUS", "S1", MODELS, 'new_status = "down" if action == "fail" else "up"', 'new_status = "up" if action == "fail" else "down"', "BR3 swap up/down"),
    ("STATUS", "S2", MODELS, 'new_status = "down" if action == "fail" else "up"', 'new_status = "up"', "BR3 fail never gives down"),
    ("STATUS", "S3", MODELS, 'new_status = "down" if action == "fail" else "up"', 'new_status = "down"', "BR3 success never gives up"),
    ("STATUS", "S4", MODELS, "if self.status != new_status:", "if self.status == new_status:", "BR3 flip only when status is unchanged"),
    ("THRESHOLD", "T1", MODELS, "if len(body) > 100 and settings.S3_BUCKET:", "if len(body) >= 100 and settings.S3_BUCKET:", "body limit 100: > to >="),
    ("THRESHOLD", "T2", MODELS, "ping.ua = ua[:200]", "ping.ua = ua[:199]", "user agent cut 200 -> 199"),
    ("THRESHOLD", "T3", MODELS, "ping.ua = ua[:200]", "ping.ua = ua[:201]", "user agent cut 200 -> 201"),
    ("THRESHOLD", "T4", MODELS, "if self.n_pings % 100 == 0:", "if self.n_pings % 99 == 0:", "prune every 100th ping -> 99th"),
]


def run_tests():
    env = dict(os.environ, SECRET_KEY=os.environ.get("SECRET_KEY", "mutant-dummy-key"))
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/team/unit", "-q", "-x", "-p", "no:cacheprovider"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
    return p.returncode, p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""


def main():
    code, last = run_tests()
    if code != 0:
        print("Baseline tests must pass before mutating. Last line:", last)
        return 2
    results = []
    for op, mid, rel, old, new, rule in MUTANTS:
        path = ROOT / rel
        original = path.read_text(encoding="utf-8")
        if original.count(old) != 1:
            results.append((op, mid, rule, "NOT APPLIED (text not found once)", ""))
            continue
        try:
            path.write_text(original.replace(old, new), encoding="utf-8")
            code, last = run_tests()
        finally:
            path.write_text(original, encoding="utf-8")
        results.append((op, mid, rule, "KILLED" if code != 0 else "SURVIVED", last))
        print(f"{mid:3} {op:10} {results[-1][3]:9} {rule}")
    killed = sum(1 for r in results if r[3] == "KILLED")
    applied = sum(1 for r in results if r[3] in ("KILLED", "SURVIVED"))
    score = 100.0 * killed / applied if applied else 0.0
    lines = ["# Custom mutation results", "", f"Applied: {applied}  Killed: {killed}  Survived: {applied - killed}  Score: {score:.1f}%", "",
             "| Id | Operator | Rule / change | Result | Last pytest line |", "|---|---|---|---|---|"]
    lines += [f"| {r[1]} | {r[0]} | {r[2]} | {r[3]} | {r[4]} |" for r in results]
    (ROOT / "custom_mutants_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nScore {score:.1f}% ({killed}/{applied}). Report: custom_mutants_report.md")
    return 0 if killed == applied else 1


if __name__ == "__main__":
    sys.exit(main())
