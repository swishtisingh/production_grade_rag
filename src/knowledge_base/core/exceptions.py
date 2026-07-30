"""Custom exceptions for the knowledge base builder."""


class KnowledgeBaseError(Exception):
    """Base class for all expected knowledge base builder failures."""


class ConfigurationError(KnowledgeBaseError):
    """Base class for configuration and registry failures."""


class ConfigurationFileNotFoundError(ConfigurationError):
    """Raised when a required configuration file does not exist."""


class ConfigurationParseError(ConfigurationError):
    """Raised when a YAML configuration file cannot be parsed."""


class ConfigurationValidationError(ConfigurationError):
    """Raised when parsed configuration data is invalid."""


class HashingError(KnowledgeBaseError):
    """Raised when content hashing cannot be completed."""


class CollectionError(KnowledgeBaseError):
    """Base class for source collection failures."""


class RetryableCollectionError(CollectionError):
    """Raised for transient failures that should be retried."""


class ResponseTooLargeError(CollectionError):
    """Raised when a response exceeds the configured safety limit."""


class StorageError(KnowledgeBaseError):
    """Raised when raw artifacts or manifests cannot be persisted."""
