from __future__ import annotations

from dataclasses import dataclass

from .direct_probe import DENIED, Answer

PAT_DENIED = "Resource not accessible by personal access token"
ACCEPTED = "x-accepted-github-permissions"
ZERO_SHA = "0" * 40
MISSING = "pkgmgr-github-readonly-probe-does-not-exist"
NO_WORKFLOW = f"{MISSING}.yml"
PROBE_NAME = "PKGMGR_GITHUB_READONLY_PROBE"
NO_ID = 0
INVALID_BODY = b"{}"
WRITE = "write"
NO_PROJECT = 0
REPO_PATH = "/repos/{repo}/"
METADATA_READ = ("metadata", "read")


@dataclass(frozen=True)
class WriteProbe:
    """
    Args:
        name: the fine-grained permission as GitHub's token page names it.
        slug: its key in X-Accepted-GitHub-Permissions, empty when GitHub
            documents none.
        method: the HTTP method.
        template: the API path; {repo} stands for OWNER/REPO and {org} for
            its OWNER.
    """

    name: str
    slug: str
    method: str
    template: str

    def path(self, repo: str) -> str:
        return self.template.format(repo=repo, org=repo.split("/", 1)[0])

    def on_repo(self) -> bool:
        return self.template.startswith(REPO_PATH)


REPO_PROBES = (
    WriteProbe("Issues", "issues", "POST", "/repos/{repo}/issues"),
    WriteProbe("Pull requests", "pull_requests", "POST", "/repos/{repo}/pulls"),
    WriteProbe("Contents", "contents", "POST", "/repos/{repo}/git/refs"),
    WriteProbe(
        "Commit statuses", "statuses", "POST", f"/repos/{{repo}}/statuses/{ZERO_SHA}"
    ),
    WriteProbe(
        "Actions",
        "actions",
        "POST",
        f"/repos/{{repo}}/actions/workflows/{NO_WORKFLOW}/dispatches",
    ),
    WriteProbe("Administration", "administration", "PUT", "/repos/{repo}/topics"),
    WriteProbe(
        "Secrets", "secrets", "PUT", f"/repos/{{repo}}/actions/secrets/{PROBE_NAME}"
    ),
    WriteProbe("Variables", "", "POST", "/repos/{repo}/actions/variables"),
    WriteProbe(
        "Webhooks", "repository_hooks", "PATCH", f"/repos/{{repo}}/hooks/{NO_ID}"
    ),
    WriteProbe("Deployments", "deployments", "POST", "/repos/{repo}/deployments"),
    WriteProbe(
        "Environments",
        "environments",
        "PUT",
        f"/repos/{{repo}}/environments/{MISSING}/secrets/{PROBE_NAME}",
    ),
    WriteProbe(
        "Dependabot alerts",
        "vulnerability_alerts",
        "PATCH",
        f"/repos/{{repo}}/dependabot/alerts/{NO_ID}",
    ),
    WriteProbe(
        "Code scanning alerts",
        "security_events",
        "PATCH",
        f"/repos/{{repo}}/code-scanning/alerts/{NO_ID}",
    ),
    WriteProbe(
        "Secret scanning alerts",
        "secret_scanning_alerts",
        "PATCH",
        f"/repos/{{repo}}/secret-scanning/alerts/{NO_ID}",
    ),
    WriteProbe(
        "Repository security advisories",
        "",
        "POST",
        "/repos/{repo}/security-advisories",
    ),
    WriteProbe("Attestations", "attestations", "POST", "/repos/{repo}/attestations"),
    WriteProbe("Pages", "pages", "POST", "/repos/{repo}/pages/deployments"),
    WriteProbe(
        "Custom properties",
        "repository_custom_properties",
        "PATCH",
        "/repos/{repo}/properties/values",
    ),
)
ACCOUNT_PROBES = (
    WriteProbe("Git SSH keys", "git_ssh_keys", "POST", "/user/keys"),
    WriteProbe("GPG keys", "gpg_keys", "POST", "/user/gpg_keys"),
    WriteProbe("SSH signing keys", "", "POST", "/user/ssh_signing_keys"),
    WriteProbe("Email addresses", "email_addresses", "POST", "/user/emails"),
    WriteProbe("Gists", "", "POST", "/gists"),
)
ORG_PROBES = (
    WriteProbe(
        "Organization administration",
        "organization_administration",
        "PUT",
        "/orgs/{org}/actions/permissions",
    ),
    WriteProbe("Members", "members", "POST", "/orgs/{org}/teams"),
    WriteProbe(
        "Organization secrets",
        "organization_secrets",
        "PUT",
        f"/orgs/{{org}}/actions/secrets/{PROBE_NAME}",
    ),
    WriteProbe("Organization variables", "", "POST", "/orgs/{org}/actions/variables"),
    WriteProbe(
        "Organization webhooks", "organization_hooks", "POST", "/orgs/{org}/hooks"
    ),
    WriteProbe(
        "Organization projects",
        "organization_projects",
        "POST",
        f"/orgs/{{org}}/projectsV2/{NO_PROJECT}/drafts",
    ),
    WriteProbe(
        "Self-hosted runners",
        "organization_self_hosted_runners",
        "POST",
        "/orgs/{org}/actions/runner-groups",
    ),
    WriteProbe(
        "Organization dependabot secrets",
        "",
        "PUT",
        f"/orgs/{{org}}/dependabot/secrets/{PROBE_NAME}",
    ),
    WriteProbe(
        "Organization custom property values",
        "",
        "PATCH",
        "/orgs/{org}/properties/values",
    ),
)
WRITE_PROBES = REPO_PROBES + ACCOUNT_PROBES + ORG_PROBES


def probes(organization: bool) -> tuple[WriteProbe, ...]:
    """
    Args:
        organization: whether the owner is an organization.

    Returns:
        The write probes to send: the repository and account ones, and for
        an organization its organization ones too.
    """
    return REPO_PROBES + ACCOUNT_PROBES + (ORG_PROBES if organization else ())


def alternatives(value: str) -> list[set[tuple[str, str]]]:
    """
    Args:
        value: an X-Accepted-GitHub-Permissions header: alternatives
            separated by a semicolon, each a comma separated set of
            PERMISSION=LEVEL entries that are all required together.

    Returns:
        Each alternative as its set of (permission, level) pairs.
    """
    found = []
    for group in value.split(";"):
        entries = (part.strip().partition("=") for part in group.split(","))
        pairs = {(key.strip(), level.strip()) for key, _, level in entries if key}
        if pairs:
            found.append(pairs)
    return found


def _proves_missing_write(pairs: set[tuple[str, str]], probe: WriteProbe) -> bool:
    """
    Args:
        pairs: one alternative the token failed to satisfy.
        probe: the write probe that was sent.

    Returns:
        Whether failing pairs can only mean the token lacks the probed
        write: pairs require one write permission and nothing else but
        Metadata read, which the readable probe repository already proved;
        that permission is the probe's slug when GitHub documents one.
    """
    rest = pairs - {METADATA_READ} if probe.on_repo() else pairs
    if len(rest) != 1:
        return False
    [(key, level)] = rest
    return level == WRITE and key == (probe.slug or key)


def permission_denied(answer: Answer, probe: WriteProbe) -> bool:
    """
    Args:
        answer: the answer to the probe's write request.
        probe: the write probe that was sent.

    Returns:
        Whether GitHub denied the write for lack of the token's permission:
        HTTP 403 with the message GitHub documents for a fine-grained token
        without the permission, and, where the answer names the permissions
        the endpoint accepts, one accepted alternative that requires the
        probed write permission alone. A 403 for any other reason (archived
        repository, rate limit) or for an alternative that also requires
        another permission proves nothing.
    """
    if answer.status != DENIED or answer.message() != PAT_DENIED:
        return False
    header = answer.headers.get(ACCEPTED)
    if header is None:
        return True
    return any(_proves_missing_write(pairs, probe) for pairs in alternatives(header))
