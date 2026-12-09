"""Pod bundle module domain/application errors."""

from app.core.domain.errors import DomainError


class PodBundleDomainError(DomainError):
    def __init__(
        self,
        message: str,
        code: str = "POD_BUNDLE_ERROR",
        status_code: int = 400,
        details: object | None = None,
    ):
        super().__init__(message, code=code, status_code=status_code, details=details)


class BundleJobExpiredError(PodBundleDomainError):
    """The Redis state for this import/export/publish id is gone (TTL or never
    existed). The remedy is always to start over — re-upload / re-run — which
    is safe because apply is a diff against current pod state."""

    def __init__(
        self, message: str = "This operation has expired. Start it again to continue."
    ):
        super().__init__(message, code="POD_BUNDLE_EXPIRED", status_code=410)


class BundleJobNotFoundError(PodBundleDomainError):
    """No import of this id that the caller started.

    An import is its starter's: its plan was computed with their authority
    and lists their own accounts, so nobody else may read, apply, re-plan or
    cancel it. Said as "not found" rather than "forbidden", so an id seen
    elsewhere tells nobody else that the import exists."""

    def __init__(self, message: str = "No such import in this pod."):
        super().__init__(message, code="POD_BUNDLE_IMPORT_NOT_FOUND", status_code=404)


class BundleInvalidError(PodBundleDomainError):
    def __init__(self, message: str, details: object | None = None):
        super().__init__(
            message, code="POD_BUNDLE_INVALID", status_code=422, details=details
        )


class BundleTemplateNotFoundError(PodBundleDomainError):
    """No template of this name ships with this server. A 404 rather than the
    422 a malformed request gets: the request is well formed and names
    something that is not here."""

    def __init__(self, name: str, *, available: list[str]):
        listed = ", ".join(available) or "none"
        super().__init__(
            f"There is no template named '{name}'. Templates available: {listed}.",
            code="POD_BUNDLE_TEMPLATE_NOT_FOUND",
            status_code=404,
            details={"template": name, "available": available},
        )


class BundleTooLargeError(PodBundleDomainError):
    def __init__(self, message: str):
        super().__init__(message, code="POD_BUNDLE_TOO_LARGE", status_code=413)


class BundleJobConflictError(PodBundleDomainError):
    """The operation cannot run in the job's current status (e.g. apply while
    already applying, or before planning finished)."""

    def __init__(self, message: str):
        super().__init__(message, code="POD_BUNDLE_CONFLICT", status_code=409)


class BundleStateConflictError(BundleJobConflictError):
    """A stale worker attempted to overwrite a newer durable job state."""

    def __init__(self, message: str = "The pod bundle job changed concurrently."):
        super().__init__(message)
        self.code = "POD_BUNDLE_STATE_CONFLICT"


class BundleRateLimitExceededError(PodBundleDomainError):
    """The user hit their per-UTC-day cap on export or import jobs. Retriable
    tomorrow (or once an operator raises the limit) — not a bug, so 429 with a
    clear message rather than a generic 400."""

    def __init__(self, message: str, details: object | None = None):
        super().__init__(
            message,
            code="POD_BUNDLE_RATE_LIMITED",
            status_code=429,
            details=details,
        )


class BundleConfirmationRequiredError(PodBundleDomainError):
    """Destructive steps present without ``confirm_destructive``, or required
    variables missing."""

    def __init__(self, message: str, details: object | None = None):
        super().__init__(
            message,
            code="POD_BUNDLE_CONFIRMATION_REQUIRED",
            status_code=422,
            details=details,
        )


class PartKeptError(PodBundleDomainError):
    """A step found its part already in the pod and not the import's own.

    It is kept as it is: the step is marked SKIPPED with this reason, and the
    import goes on. The plan keeps what the pod had when it was made; this is
    the same rule for a part that arrived between plan and apply, and for the
    access or rows of one this import did not create."""

    def __init__(self, message: str):
        super().__init__(message, code="POD_BUNDLE_PART_KEPT", status_code=409)


class BundleStagingMissingError(PodBundleDomainError):
    """The staged archive was swept; replan/apply need a fresh upload."""

    def __init__(
        self,
        message: str = "The staged bundle is no longer available. Upload it again.",
    ):
        super().__init__(message, code="POD_BUNDLE_STAGING_MISSING", status_code=410)


class StepNotApplicableError(PodBundleDomainError):
    """A step the apply does not carry out: a kind this slice does not apply
    yet, or a connector the import leaves out. Marked SKIPPED with the reason
    rather than failing the whole import."""

    def __init__(self, message: str):
        super().__init__(message, code="POD_BUNDLE_STEP_UNSUPPORTED", status_code=422)


class AppBuildFailedError(PodBundleDomainError):
    """A bundled app could not be built/deployed in the target pod (a non-zero
    build, a missing ``dist/index.html``, or an invalid dist archive). Terminal:
    the build ran and failed, so retrying identically fails the same way — the
    fix is to correct the app source and re-export."""

    def __init__(self, message: str, details: object | None = None):
        super().__init__(
            message,
            code="POD_BUNDLE_APP_BUILD_FAILED",
            status_code=422,
            details=details,
        )


class GithubRepositoryExistsError(PodBundleDomainError):
    def __init__(self, repo_name: str):
        super().__init__(
            f"GitHub repository '{repo_name}' already exists. Choose Update mode "
            "to replace Lemma-managed files.",
            code="POD_BUNDLE_REPOSITORY_EXISTS",
            status_code=409,
        )


class GithubRepositoryNotFoundError(PodBundleDomainError):
    """The repository to publish into is not there, or not reachable.

    Both readings matter and the message cannot tell them apart, because GitHub
    cannot: an App that is not installed on an owner gets the same 404 for a
    repository that exists as for one that does not. Naming both is what turns
    it from a dead end into a next step.

    Lemma does not create the repository itself, and that is a property of the
    GitHub App rather than a gap: creating one goes through `POST /user/repos`,
    which needs the OAuth `repo` scope, and App user tokens carry no scopes at
    all. Neither identity the App has can call it.
    """

    def __init__(self, repo_name: str, *, install_url: str | None = None):
        where = f" Then check it is covered by the app's installation{f': {install_url}' if install_url else ''}."
        super().__init__(
            f"Cannot reach the GitHub repository '{repo_name}'. Create it at "
            "https://github.com/new if it does not exist yet, then publish "
            "again." + where,
            code="POD_BUNDLE_REPOSITORY_NOT_FOUND",
            status_code=404,
        )


class GithubPublishCapabilityUnavailableError(PodBundleDomainError):
    def __init__(self, operation_name: str):
        super().__init__(
            "The connected GitHub provider cannot perform atomic repository "
            "publishing right now.",
            code="GITHUB_PUBLISH_CAPABILITY_UNAVAILABLE",
            status_code=503,
            details={"operation": operation_name},
        )


class GithubBranchRaceError(PodBundleDomainError):
    def __init__(self):
        super().__init__(
            "The GitHub branch changed while Lemma was publishing. Review the "
            "new commits, then retry Update mode.",
            code="POD_BUNDLE_GITHUB_BRANCH_CHANGED",
            status_code=409,
        )


class GithubImportError(PodBundleDomainError):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int,
        details: object | None = None,
    ):
        super().__init__(
            message,
            code=code,
            status_code=status_code,
            details=details,
        )


class BundleGrantsRefusedError(PodBundleDomainError):
    """The plan holds grants the importer could not make themselves.

    The bundle would hand an agent or a function permissions its importer
    does not hold -- the escalation the conferral bound exists to stop (PS-ACCESS-010) -- so the
    apply is refused while the pod is still untouched, with the code and the
    list the permissions routes refuse with."""

    def __init__(self, refused: list[str]):
        super().__init__(
            "This bundle grants permissions you could not use yourself, so you "
            "may not grant them: "
            + "; ".join(refused)
            + ". Ask someone who holds them to import it, or remove those "
            "grants from the bundle.",
            code="CONFERRAL_EXCEEDS_HOLDER",
            status_code=403,
            details={"refused": refused},
        )


class BundleInstallNotFoundError(PodBundleDomainError):
    """No bundle of this key is recorded as installed in the pod."""

    def __init__(self, bundle_key: str):
        super().__init__(
            f"No bundle '{bundle_key}' is installed in this pod.",
            code="BUNDLE_INSTALL_NOT_FOUND",
            status_code=404,
        )


class BundleInstallPartUnknownError(PodBundleDomainError):
    """Parts named for recording that the pod does not have."""

    def __init__(self, missing: list[str]):
        super().__init__(
            "This pod has no "
            + ", ".join(missing)
            + "; only parts the pod holds can be recorded.",
            code="BUNDLE_INSTALL_PART_UNKNOWN",
            status_code=400,
            details={"missing": missing},
        )


class BundleInstallPartHeldError(PodBundleDomainError):
    """Parts named for claiming that another installed bundle made."""

    def __init__(self, held: list[str]):
        super().__init__(
            "Another installed bundle made "
            + ", ".join(held)
            + "; a part is claimed only by the bundle that made it, or one "
            "nobody claims yet.",
            code="BUNDLE_INSTALL_PART_HELD",
            status_code=409,
            details={"held": held},
        )


class BundleGrantTargetsMissingError(PodBundleDomainError):
    """Grants on resources neither the bundle nor the pod provides."""

    def __init__(self, missing: list[str]):
        super().__init__(
            "This bundle grants access to resources that are neither in the "
            "bundle nor in this pod: "
            + "; ".join(missing)
            + ". Install what provides them first, or remove those grants.",
            code="POD_BUNDLE_GRANT_TARGET_MISSING",
            status_code=422,
            details={"missing": missing},
        )
