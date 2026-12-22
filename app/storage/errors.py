"""Storage errors with safe messages for future API handlers."""


class StorageError(Exception):
    """Base class for invoice storage failures."""


class ConfigurationError(StorageError):
    pass


class InvalidInvoiceId(StorageError):
    pass


class InvalidRecord(StorageError):
    pass


class InvoiceNotFound(StorageError):
    pass


class InvoiceConflict(StorageError):
    pass


class DuplicateInvoice(InvoiceConflict):
    pass


class AccessDenied(StorageError):
    pass


class StorageUnavailable(StorageError):
    pass
