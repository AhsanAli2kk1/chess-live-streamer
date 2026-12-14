"""Is a stream already running? Looks at the other in-progress runs of this workflow (needs the workflow's GITHUB_TOKEN)."""
import os
import requests

API = "https://api.github.com"


def _headers():
    return {"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}", "Accept": "application/vnd.github+json"}


def running_streams():
    """[{'run_id', 'name'}] for stream jobs currently in progress in runs other than this one."""
    repo, tok, me = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_RUN_ID", "")
    if not (repo and tok):
        return []
    out = []
    r = requests.get(f"{API}/repos/{repo}/actions/workflows/live.yml/runs", params={"status": "in_progress", "per_page": 20},
                     headers=_headers(), timeout=20)
    r.raise_for_status()
    for run in r.json().get("workflow_runs", []):
        if str(run["id"]) == me:
            continue
        j = requests.get(run["jobs_url"], headers=_headers(), timeout=20)
        j.raise_for_status()
        for job in j.json().get("jobs", []):
            if job["name"].startswith("stream") and job["status"] == "in_progress":
                out.append({"run_id": run["id"], "name": job["name"]})
    return out


def cancel_run(run_id):
    repo = os.environ.get("GITHUB_REPOSITORY")
    r = requests.post(f"{API}/repos/{repo}/actions/runs/{run_id}/cancel", headers=_headers(), timeout=20)
    return r.status_code


def other_watchers():
    """Run ids of other in-progress runs whose 'detect' (watcher) job is still looping."""
    repo, tok, me = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_RUN_ID", "")
    if not (repo and tok):
        return []
    out = []
    r = requests.get(f"{API}/repos/{repo}/actions/workflows/live.yml/runs", params={"status": "in_progress", "per_page": 20},
                     headers=_headers(), timeout=20)
    r.raise_for_status()
    for run in r.json().get("workflow_runs", []):
        if str(run["id"]) == me:
            continue
        j = requests.get(run["jobs_url"], headers=_headers(), timeout=20)
        j.raise_for_status()
        if any(job["name"] == "detect" and job["status"] == "in_progress" for job in j.json().get("jobs", [])):
            out.append(run["id"])
    return out
