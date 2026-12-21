"""Check visibility of an exact Pages upload without retrying the deployment."""
import json
import os
import subprocess
import time


def fetch(path):
    result = subprocess.run(["gh", "api", path], check=True, stdout=subprocess.PIPE, timeout=10)
    return json.loads(result.stdout)


def wait_for_upload(run, attempt, upload, *, get=fetch, sleep=time.sleep):
    if any(not s.isascii() or not s.isdigit() or int(s) <= 0 for s in (run, attempt, upload)):
        raise ValueError("missing or invalid run, attempt or upload ID")
    name = f"github-pages-{run}-{attempt}"
    path = f"repos/{{owner}}/{{repo}}/actions/runs/{run}/artifacts?name={name}"
    # The upload response can precede visibility in the run's artifact listing.
    # Wait for replication only. Never delete an earlier upload or publish twice.
    for delay in (2, 2, 4, 8, 16):
        sleep(delay)
        response = get(path)
        if response.get("total_count") == 0 and response.get("artifacts") == []:
            continue
        items = response["artifacts"]
        if response["total_count"] != 1 or len(items) != 1:
            raise ValueError("ambiguous Pages upload for this attempt")
        item = items[0]
        if (item["name"] != name or item["id"] != int(upload) or item["expired"] is not False
                or item["size_in_bytes"] <= 0 or item["workflow_run"]["id"] != int(run)):
            raise ValueError("Pages upload identity or metadata mismatch")
        print(f"Verified {name}, artifact {upload} ({item['size_in_bytes']} bytes)")
        return
    raise TimeoutError(f"Pages upload {name} did not become visible")


if __name__ == "__main__":
    wait_for_upload(os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"], os.environ["UPLOAD_ID"])
