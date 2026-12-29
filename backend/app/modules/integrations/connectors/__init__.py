"""Provider-Independent Enterprise Connector Framework (Phase 1, Task 12)."""
from app.modules.integrations.connectors.authentication import (
    ConnectorAuthProvider,
    EncryptedCredentialRef,
)
from app.modules.integrations.connectors.base import BaseSourceConnector
from app.modules.integrations.connectors.capabilities import (
    AuthScheme,
    ConnectorCapability,
    ConnectorCapabilityManifest,
    ConnectorKind,
)
from app.modules.integrations.connectors.cursor import (
    IngestionCursor,
    PageResult,
    SourceFileDescriptor,
    SourceRecordEnvelope,
)
from app.modules.integrations.connectors.dms import ApexDmsConnector
from app.modules.integrations.connectors.erp import ApexErpConnector
from app.modules.integrations.connectors.file_client import (
    RetrievedFilePayload,
    SecureFileClient,
    sanitize_filename,
)
from app.modules.integrations.connectors.http_client import (
    HttpResponse,
    HttpTransport,
    ResilientHttpClient,
)
from app.modules.integrations.connectors.mail import ApexMailConnector
from app.modules.integrations.connectors.qms import ApexQmsConnector
from app.modules.integrations.connectors.registry import (
    ConnectorRegistry,
    build_default_connector_registry,
)
from app.modules.integrations.connectors.retry import (
    CancellationToken,
    CircuitBreaker,
    CircuitBreakerOpenError,
    ConnectorError,
    JobCancelledError,
    PermanentConnectorError,
    RateLimitError,
    RetryPolicy,
    TransientConnectorError,
)

__all__ = [
    "ApexDmsConnector",
    "ApexErpConnector",
    "ApexMailConnector",
    "ApexQmsConnector",
    "AuthScheme",
    "BaseSourceConnector",
    "CancellationToken",
    "CircuitBreaker",
    "CircuitBreakerOpenError",
    "ConnectorAuthProvider",
    "ConnectorCapability",
    "ConnectorCapabilityManifest",
    "ConnectorError",
    "ConnectorKind",
    "ConnectorRegistry",
    "EncryptedCredentialRef",
    "HttpResponse",
    "HttpTransport",
    "IngestionCursor",
    "JobCancelledError",
    "PageResult",
    "PermanentConnectorError",
    "RateLimitError",
    "ResilientHttpClient",
    "RetrievedFilePayload",
    "RetryPolicy",
    "SecureFileClient",
    "SourceFileDescriptor",
    "SourceRecordEnvelope",
    "TransientConnectorError",
    "build_default_connector_registry",
    "sanitize_filename",
]
