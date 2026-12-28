"""设备、机器人、传感器与标定领域。"""

from app.domain.devices.bastion import validate_bastion_capability
from app.domain.devices.calibration import CalibrationProfile, CalibrationRecord
from app.domain.devices.enums import (
    CalibrationScope,
    CalibrationStatus,
    CalibrationTargetType,
    CalibrationType,
    DeviceType,
    LifecycleStatus,
    SensorSyncMode,
    SensorType,
)
from app.domain.devices.errors import (
    CalibrationActiveConflictError,
    CalibrationChecksumMismatchError,
    CalibrationInvalidError,
    CalibrationNotActiveError,
    CalibrationProfileInvalidError,
    CalibrationTargetInvalidError,
    DeviceDomainError,
    DomainValidationError,
    DuplicateResourceError,
    FourEyesViolationError,
    InvalidStateTransitionError,
    ResourceImmutableError,
    ResourceNotFoundError,
    VersionConflictError,
)
from app.domain.devices.models import Device, Robot, Sensor

__all__ = [
    "CalibrationActiveConflictError",
    "CalibrationChecksumMismatchError",
    "CalibrationInvalidError",
    "CalibrationNotActiveError",
    "CalibrationProfile",
    "CalibrationProfileInvalidError",
    "CalibrationRecord",
    "CalibrationScope",
    "CalibrationStatus",
    "CalibrationTargetInvalidError",
    "CalibrationTargetType",
    "CalibrationType",
    "Device",
    "DeviceDomainError",
    "DeviceType",
    "DomainValidationError",
    "DuplicateResourceError",
    "FourEyesViolationError",
    "InvalidStateTransitionError",
    "LifecycleStatus",
    "ResourceImmutableError",
    "ResourceNotFoundError",
    "Robot",
    "Sensor",
    "SensorSyncMode",
    "SensorType",
    "VersionConflictError",
    "validate_bastion_capability",
]
