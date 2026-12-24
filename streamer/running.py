"""Is a stream already running? Looks at the other in-progress runs of this workflow (needs the workflow's GITHUB_TOKEN)."""
import datetime as dt, os, time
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


_cache = {"t": 0.0, "val": []}


def _ts(x):
    return dt.datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()


def recent_stream_jobs(minutes=90):
    """[(round_id, ok, seconds, finished_ago_s)] for stream jobs that finished in the last `minutes` minutes (cached 5 min).
    ok = finished successfully AND ran at least 8 minutes; anything else (failed, cut short) counts as a bad run."""
    if time.time() - _cache["t"] < 300:
        return _cache["val"]
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and tok):
        return []
    now, out = time.time(), []
    r = requests.get(f"{API}/repos/{repo}/actions/workflows/live.yml/runs", params={"per_page": 30}, headers=_headers(), timeout=20)
    r.raise_for_status()
    for run in r.json().get("workflow_runs", []):
        if now - _ts(run["created_at"]) > (minutes + 15) * 60:
            continue
        j = requests.get(run["jobs_url"], headers=_headers(), timeout=20)
        j.raise_for_status()
        for job in j.json().get("jobs", []):
            if not job["name"].startswith("stream (") or not job.get("completed_at") or not job.get("started_at"):
                continue
            ago = now - _ts(job["completed_at"])
            if ago > minutes * 60:
                continue
            secs = _ts(job["completed_at"]) - _ts(job["started_at"])
            out.append((job["name"].split("(", 1)[1].split(",", 1)[0], job["conclusion"] == "success" and secs >= 480, secs, ago))
    _cache["t"], _cache["val"] = now, out
    return out


def round_cooling(round_id, jobs, minutes=45):
    """True if a stream for this round recently failed or was cut short - do not start another one right away."""
    return any(rid == round_id and not ok and ago < minutes * 60 for rid, ok, secs, ago in jobs)


def breaker_open(jobs, minutes=45, limit=4):
    """True if many stream jobs failed / were cut short recently (anywhere): something is wrong, stop restarting."""
    return sum(1 for rid, ok, secs, ago in jobs if not ok and ago < minutes * 60) >= limit
