"""A decided GitHub credential, rendered as the files `git` and `gh` read.

Deciding which credential is ``git_credentials``'s; this only says what the
files hold. Writing them is each caller's, because where they go -- a session
directory, a process directory -- is theirs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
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


def git_config_value(value: str) -> str:
    """A value quoted for a git config file, whatever it contains."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def noreply_email(credential: GitCredential) -> str | None:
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
    "gh_hosts",
    "git_config_value",
    "git_credential_store",
    "gitconfig",
    "noreply_email",
]
