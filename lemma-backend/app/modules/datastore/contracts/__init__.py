"""Public datastore DTOs used by resource consumers."""

from app.modules.datastore.api.schemas.datastore_schemas import RecordFilter
from app.modules.datastore.api.schemas.table_schemas import TableResponse
from app.modules.datastore.domain.column_description import (
    ColumnDescription,
    describe_column,
)
from app.modules.datastore.domain.datastore_entities import ColumnSchema
from app.modules.datastore.domain.errors import (
    DatastoreAccessDeniedError,
    DatastoreConflictError,
    DatastoreFileNotFoundError,
    DatastoreTableNotFoundError,
    DatastoreValidationError,
)
from app.modules.datastore.domain.events import (
    DATASTORE_EVENTS_STREAM,
    DatastoreFileCreatedEvent,
    DatastoreFileDeletedEvent,
    DatastoreFileUpdatedEvent,
)
from app.modules.datastore.domain.file_entities import DatastoreFileUpdateEntity
from app.modules.datastore.domain.row_rules import RowAccess
from app.modules.datastore.services.table_context import TableContext
from app.modules.datastore.services.files.paths import (
    normalize_datastore_name,
    normalize_datastore_path,
)

__all__ = [
    # File-write events, published on the one unified datastore stream. Exported
    # so a consumer in another module can subscribe without reaching into
    # `datastore.domain` -- the agent module watches these to drop the cached
    # memory section when the file behind it changes.
    "DATASTORE_EVENTS_STREAM",
    "DatastoreFileCreatedEvent",
    "DatastoreFileDeletedEvent",
    "DatastoreFileUpdatedEvent",
    "DatastoreAccessDeniedError",
    "DatastoreConflictError",
    "DatastoreFileNotFoundError",
    # Exported so a caller normalising a name can catch the one error
    # `normalize_datastore_name` raises. Without it the only reachable spelling
    # from another module was `except Exception`, which also swallows the
    # TypeError from handing it the wrong thing.
    "DatastoreValidationError",
    # Exported so a consumer asking "does this table exist" can catch the one
    # error that means "no" instead of everything. `get_table` checks
    # authorization *after* the lookup, so a broad catch there turns a denial
    # into "absent" -- and the pod bundle applier answers that by creating a
    # second table.
    "DatastoreTableNotFoundError",
    "DatastoreFileUpdateEntity",
    "RecordFilter",
    "RowAccess",
    "ColumnSchema",
    # One rendering of a column for every reader that writes to it -- the
    # agent's brief and its `pod_tables` tool -- so the two cannot disagree on
    # a length, an enum's values or a name that needs quoting.
    "ColumnDescription",
    "describe_column",
    "TableResponse",
    "TableContext",
    "normalize_datastore_name",
    "normalize_datastore_path",
]
