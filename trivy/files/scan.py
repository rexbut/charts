"""Build the SBOM of every image used in the cluster and upload it to Dependency-Track."""
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"
K8S_URL = os.environ.get("K8S_URL", "https://kubernetes.default.svc")
DT_URL = os.environ["DT_URL"].rstrip("/")
DT_API_KEY = os.environ["DT_API_KEY"]
DT_TAG = os.environ["DT_TAG"]
NAMESPACE_TAG_PREFIX = os.environ.get("NAMESPACE_TAG_PREFIX", "")
DEACTIVATE_MISSING = os.environ.get("DEACTIVATE_MISSING") == "true"
PLATFORM = os.environ["PLATFORM"]
IMAGE_TIMEOUT = os.environ["IMAGE_TIMEOUT"]
EXCLUDE = [re.compile(p) for p in json.loads(os.environ.get("EXCLUDE_IMAGES") or "[]")]
TRIVY = os.environ.get("TRIVY", "/tools/trivy")
SBOM = "/tmp/sbom.json"


def log(message):
    print(message, flush=True)


def k8s_list(path):
    """All the items of a Kubernetes collection."""
    headers, context = {}, None
    if K8S_URL.startswith("https"):
        with open(f"{SA_DIR}/token") as f:
            headers["Authorization"] = f"Bearer {f.read().strip()}"
        context = ssl.create_default_context(cafile=f"{SA_DIR}/ca.crt")
    items, token = [], ""
    while True:
        query = urllib.parse.urlencode({"limit": 200, "continue": token})
        request = urllib.request.Request(f"{K8S_URL}{path}?{query}", headers=headers)
        with urllib.request.urlopen(request, timeout=60, context=context) as response:
            page = json.load(response)
        items += page["items"]
        token = page["metadata"].get("continue", "")
        if not token:
            return items


def split_image(image):
    """docker.io/library/busybox:1.35@sha256:... -> (busybox, 1.35, sha256:...)"""
    image, _, digest = image.partition("@")
    repository, version = image, ""
    if ":" in image.rsplit("/", 1)[-1]:
        repository, version = image.rsplit(":", 1)
    for prefix in ("docker.io/", "library/"):
        repository = repository.removeprefix(prefix)
    return repository, version or digest or "latest", digest


def cluster_images():
    """{(project name, version): (reference to scan, namespaces using it)}"""
    images = {}

    def add(namespace, image, digest=""):
        repository, version, pinned = split_image(image)
        if any(p.search(f"{repository}:{version}") for p in EXCLUDE):
            return
        digest = digest or pinned
        reference = f"{repository}@{digest}" if digest else f"{repository}:{version}"
        _, namespaces = images.get((repository, version), ("", set()))
        images[(repository, version)] = (reference, namespaces | {namespace})

    # CronJobs first: the digest known from a pod, when there is one, wins over their tag
    for cronjob in k8s_list("/apis/batch/v1/cronjobs"):
        spec = cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        for container in spec["containers"] + spec.get("initContainers", []):
            add(cronjob["metadata"]["namespace"], container["image"])

    # Oldest pods first: when a tag moved, the most recent digest wins
    pods = k8s_list("/api/v1/pods")
    for pod in sorted(pods, key=lambda p: p["metadata"]["creationTimestamp"]):
        status = pod["status"]
        digests = {}
        for container in status.get("containerStatuses", []) + status.get("initContainerStatuses", []):
            # "sha256:..." alone is a local image ID, unknown to the registry
            _, separator, digest = container.get("imageID", "").partition("@")
            if separator:
                digests[container["name"]] = digest
        spec = pod["spec"]
        for container in spec["containers"] + spec.get("initContainers", []):
            add(pod["metadata"]["namespace"], container["image"], digests.get(container["name"], ""))
    return images


def build_sbom(reference):
    command = [
        TRIVY, "image", "--quiet", "--image-src", "remote", "--platform", PLATFORM,
        "--timeout", IMAGE_TIMEOUT, "--format", "cyclonedx", "--output", SBOM, reference,
    ]
    result = subprocess.run(command, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-1000:] or f"trivy exited with {result.returncode}")


def dt_request(method, path, body=None, content_type="application/json"):
    headers = {"X-Api-Key": DT_API_KEY, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(f"{DT_URL}/api{path}", data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            content = response.read()
            return json.loads(content) if content else None
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"{method} {path}: HTTP {e.code} {detail}") from None


def upload_sbom(name, version, tags):
    fields = {
        "projectName": name, "projectVersion": version, "projectTags": ",".join(sorted(tags)),
        "autoCreate": "true", "isLatest": "true", "isActive": "true",
    }
    boundary = uuid.uuid4().hex
    body = b""
    for key, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
    body += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="bom"; filename="sbom.json"\r\n'
        "Content-Type: application/json\r\n\r\n"
    ).encode()
    with open(SBOM, "rb") as f:
        body += f.read()
    body += f"\r\n--{boundary}--\r\n".encode()
    dt_request("POST", "/v1/bom", body, f"multipart/form-data; boundary={boundary}")


def managed_projects():
    """{(name, version): project} for the projects with our tag, inactive ones included."""
    tag = urllib.parse.quote(DT_TAG, safe="")
    projects, seen, page = {}, set(), 1
    while True:
        batch = dt_request("GET", f"/v1/project/tag/{tag}?pageSize=100&pageNumber={page}")
        new = [p for p in batch if p["uuid"] not in seen]
        if not new:
            return projects
        for project in new:
            seen.add(project["uuid"])
            projects[(project["name"], project.get("version"))] = project
        page += 1


def project_tags(namespaces, project):
    """An upload replaces the tags of the project: send back those added by hand."""
    tags = {DT_TAG}
    if NAMESPACE_TAG_PREFIX:
        tags |= {f"{NAMESPACE_TAG_PREFIX}{namespace}" for namespace in namespaces}
    for tag in (project or {}).get("tags") or []:
        if not (NAMESPACE_TAG_PREFIX and tag["name"].startswith(NAMESPACE_TAG_PREFIX)):
            tags.add(tag["name"])
    return tags


def deactivate_missing(images, projects):
    for (name, version), project in projects.items():
        if project.get("active", True) and (name, version) not in images:
            dt_request("PATCH", f"/v1/project/{project['uuid']}", b'{"active": false}')
            log(f"deactivated {name}:{version}, no longer in the cluster")


def main():
    images = cluster_images()
    if not images:
        sys.exit("no image found in the cluster")
    log(f"{len(images)} images to scan")
    projects = managed_projects()
    failed = []
    for index, ((name, version), (reference, namespaces)) in enumerate(sorted(images.items()), 1):
        label = f"[{index}/{len(images)}] {name}:{version}"
        try:
            build_sbom(reference)
            upload_sbom(name, version, project_tags(namespaces, projects.get((name, version))))
            log(f"{label} uploaded")
        except Exception as e:  # one broken image must not stop the others
            failed.append(f"{name}:{version}")
            log(f"{label} FAILED: {e}")
    if DEACTIVATE_MISSING:
        deactivate_missing(images, projects)
    if failed:
        sys.exit(f"{len(failed)} images failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
