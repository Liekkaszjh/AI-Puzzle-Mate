"""Export real SonarQube results; authentication is supplied through SONAR_TOKEN."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
METRICS = (
    "ncloc,files,bugs,vulnerabilities,code_smells,security_hotspots,complexity,"
    "cognitive_complexity,duplicated_lines_density,coverage,sqale_index,alert_status"
)


def get_json(host, token, endpoint, params):
    request = Request(
        host.rstrip("/") + endpoint + "?" + urlencode(params),
        headers={"Authorization": "Bearer " + token},
    )
    with urlopen(request, timeout=60) as response:
        return json.load(response)


def export(host, token, project, label, output):
    output.mkdir(parents=True, exist_ok=True)
    endpoints = {
        "status": ("/api/system/status", {}),
        "measures": ("/api/measures/component", {"component": project, "metricKeys": METRICS}),
        "gate": ("/api/qualitygates/project_status", {"projectKey": project}),
        "analyses": ("/api/project_analyses/search", {"project": project}),
        "profiles": ("/api/qualityprofiles/search", {"project": project}),
    }
    for name, (endpoint, params) in endpoints.items():
        data = get_json(host, token, endpoint, params)
        save(output / f"{label}-{name}.json", data)
    issues = []
    page = 1
    while True:
        data = get_json(host, token, "/api/issues/search", {
            "componentKeys": project, "ps": 500, "p": page, "resolved": "false",
        })
        issues.extend(data["issues"])
        if len(issues) >= data["paging"]["total"]:
            break
        page += 1
    save(output / f"{label}-issues.json", {"total": len(issues), "issues": issues})
    files = sorted({
        path for folder in ("code", "scripts", "tests/architecture")
        for path in (ROOT / folder).rglob("*")
        if path.is_file() and path.suffix in {".py", ".js", ".vue", ".css", ".html"}
        and not set(path.parts) & {"node_modules", "dist", "__pycache__", "test-results", "playwright-report"}
    })
    save(output / f"{label}-sources.json", {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in files
    })
    print(f"Exported {len(issues)} open issues to {output}")


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label", choices=("before", "after"))
    parser.add_argument("--project", default="ai-puzzle-mate-faf49a9")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/software/evidence/code_quality")
    args = parser.parse_args()
    token = os.getenv("SONAR_TOKEN")
    if not token:
        parser.error("Set SONAR_TOKEN; do not put credentials in command arguments")
    export(os.getenv("SONAR_HOST_URL", "http://127.0.0.1:9000"), token, args.project, args.label, args.output)


if __name__ == "__main__":
    main()
