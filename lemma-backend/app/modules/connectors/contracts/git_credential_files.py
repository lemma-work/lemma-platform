"""A decided GitHub credential, rendered as the files `git` and `gh` read.

Deciding which credential is ``git_credentials``'s; this only says what the
files hold. Writing them is each caller's, because where they go -- a session
directory, a process directory -- is theirs.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.modules.connectors.contracts.git_app_credentials import AppGitHelper
    from app.modules.connectors.contracts.git_credentials import GitCredential

#: The file `gh` reads its token from, in its ``GH_CONFIG_DIR``.
GH_HOSTS_NAME = "hosts.yml"


def git_credential_store(credential: GitCredential) -> str:
    """The line git's ``store`` helper reads."""
    return (
        "https://x-access-token:"
        f"{credential.access_token.get_secret_value()}@github.com\n"
    )


def gh_hosts(credential: GitCredential) -> str:
    """The same credential, in the file `gh` reads.

    `gh` does not understand git's credential file. Exporting ``GH_TOKEN``
    instead would put the raw token in the environment of every process
    started there, so an ordinary `env` would print it into a log or a
    transcript; a file keeps it where git's copy already is.
    """
    return (
        "github.com:\n"
        f"    oauth_token: {credential.access_token.get_secret_value()}\n"
        f"    user: {credential.login or 'x-access-token'}\n"
        "    git_protocol: https\n"
    )


def gitconfig(credential: GitCredential, credentials_path: str) -> str:
    """A git config with the credential helper and the commit identity.

    The empty helper first, because a helper is a list and every config file
    read before this one adds to it -- an older bridge left one in the durable
    ``~/.gitconfig`` pointing at a file another session may since have filled.
    The empty value clears what came before, so this one is the only one.
    No token in it.
    """
    lines = [
        "[credential]",
        '\thelper = ""',
        f"\thelper = {git_config_value(f'store --file={credentials_path}')}",
    ]
    identity = []
    if credential.login:
        identity.append(f"\tname = {git_config_value(credential.login)}")
    # GitHub withholds the address of an account that keeps it private: not
    # an error, so fall back to its own noreply convention rather than leave
    # the commit identity half-configured.
    git_email = credential.email or noreply_email(credential)
    if git_email:
        identity.append(f"\temail = {git_config_value(git_email)}")
    if identity:
        lines += ["[user]", *identity]
    return "\n".join(lines) + "\n"


def app_git_helper_script(helper: AppGitHelper) -> str:
    """The credential helper a session's git signs in with as the App.

    git hands it the repository it is about to reach (``useHttpPath``, set in
    ``app_gitconfig``), and it asks Lemma for the App's token on that one
    repository, with the session's own ``LEMMA_TOKEN``
    (``POST /pods/{pod_id}/connectors/{slug}/git-credential``). It prints the
    token to git and keeps no copy. Python's standard library only, run
    isolated (``-I``) so nothing in a cloned repository is imported by it.
    Refusals go to stderr, which git shows: the agent reads why.
    """
    return _HELPER_TEMPLATE.replace("{POD_ID}", json.dumps(str(helper.pod_id))).replace(
        "{SLUG}", json.dumps(helper.slug)
    )


_HELPER_TEMPLATE = """\
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

POD_ID = {POD_ID}
SLUG = {SLUG}


def say(text):
    sys.stderr.write("lemma: " + text + "\\n")


def refusal(error):
    try:
        body = json.load(error)
    except ValueError:
        body = {}
    if isinstance(body.get("error"), dict):
        body = body["error"]
    return body.get("message") or body.get("detail") or "HTTP %s" % error.code


def main():
    if len(sys.argv) < 2 or sys.argv[-1] != "get":
        return
    asked = {}
    for line in sys.stdin.read().splitlines():
        key, sep, value = line.partition("=")
        if sep:
            asked[key] = value
    if asked.get("protocol") != "https" or asked.get("host") != "github.com":
        return
    parts = [part for part in asked.get("path", "").split("/") if part]
    if len(parts) < 2:
        say("git did not say which repository it is reaching.")
        return
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    base = os.environ.get("LEMMA_BASE_URL", "").rstrip("/")
    token = os.environ.get("LEMMA_TOKEN", "")
    if not base or not token:
        say("no LEMMA_TOKEN here, so git cannot sign in as the GitHub App.")
        return
    request = urllib.request.Request(
        base
        + "/pods/" + POD_ID + "/connectors/"
        + urllib.parse.quote(SLUG, safe="") + "/git-credential",
        data=json.dumps(
            {"repository": owner + "/" + repo, "access": "write"}
        ).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        say("no GitHub App token for %s/%s: %s" % (owner, repo, refusal(error)))
        return
    except (urllib.error.URLError, OSError, ValueError) as error:
        say("could not reach Lemma for a GitHub App token: %s" % error)
        return
    sys.stdout.write(
        "username=%s\\npassword=%s\\n" % (body["username"], body["token"])
    )


main()
"""


def app_gitconfig(helper: AppGitHelper, script_path: str) -> str:
    """git's config for a session signing in as the App: the helper, asked
    with the repository's path, and the bot's commit identity. No token."""
    command = f"!python3 -I {script_path}"
    lines = [
        "[credential]",
        '\thelper = ""',
        f"\thelper = {git_config_value(command)}",
        '[credential "https://github.com"]',
        "\tuseHttpPath = true",
    ]
    identity = []
    if helper.login:
        identity.append(f"\tname = {git_config_value(helper.login)}")
    email = noreply_email(helper)
    if email:
        identity.append(f"\temail = {git_config_value(email)}")
    if identity:
        lines += ["[user]", *identity]
    return "\n".join(lines) + "\n"


def git_config_value(value: str) -> str:
    """A value quoted for a git config file, whatever it contains."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def noreply_email(credential: GitCredential | AppGitHelper) -> str | None:
    """GitHub's own address for an account that keeps its email private.

    The numeric id is part of the address on purpose: the bare ``{login}@``
    form stops associating commits with the account after a rename.
    """
    if not credential.login:
        return None
    if credential.user_id:
        return f"{credential.user_id}+{credential.login}@users.noreply.github.com"
    return f"{credential.login}@users.noreply.github.com"


__all__ = [
    "GH_HOSTS_NAME",
    "app_git_helper_script",
    "app_gitconfig",
    "gh_hosts",
    "git_config_value",
    "git_credential_store",
    "gitconfig",
    "noreply_email",
]
