"""Which GitHub account a pod's sandbox holds, and for whom.

The rule lives in ``connectors/contracts/git_credentials``, which a process
started over HTTP on a machine asks too; these are the names the agent's
bridge and a conversation opened in a repository have always used for it.
``github_credential_bridge`` writes the answer into a workspace.
"""

from __future__ import annotations

from app.modules.connectors.contracts.git_app_credentials import (
    AppGitHelper,
    MintAppGit,
)
from app.modules.connectors.contracts.git_credentials import (
    GITHUB_POD_CONNECTOR_SLUG as _POD_CONNECTOR_SLUG,
    GitCredential as _GithubCredential,
    GitCredentialRefusal as GithubRefusal,
    ResolveConnector as _ResolveConnector,
    github_credential_as,
)

__all__ = [
    "GithubRefusal",
    "AppGitHelper",
    "MintAppGit",
    "_GithubCredential",
    "_POD_CONNECTOR_SLUG",
    "_ResolveConnector",
    "github_credential_as",
]
