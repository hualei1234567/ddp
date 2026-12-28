"""机器人、设备、传感器领域实体。

实体为不可变 dataclass；状态只能通过 `transition_to` 迁移，
迁移失败抛 :class:`InvalidStateTransitionError`，不存在通用状态字段写入入口。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import ClassVar, Self
from uuid import UUID

from app.domain.devices.bastion import validate_bastion_capability
from app.domain.devices.enums import (
    DeviceType,
    FrameConvention,
    LifecycleStatus,
    SensorSyncMode,
    SensorType,
)
from app.domain.devices.errors import DomainValidationError
from app.domain.devices.state_machines import assert_lifecycle_transition
from app.domain.devices.validation import (
    CODE_MAX_LENGTH,
    FRAME_MAX_LENGTH,
    LABEL_MAX_LENGTH,
    NAME_MAX_LENGTH,
    VERSION_MAX_LENGTH,
    coerce_enum,
    frozen_mapping,
    normalized_text,
    optional_text,
    positive_float,
    positive_int,
)


class _LifecycleActions:
    """机器人/设备/传感器共用的具名状态动作。

    只暴露契约允许的动作；“任意非终态→SUSPENDED/RETIRED”等前置条件
    仍由具体用例校验（如无在途任务），领域层只保证状态机合法。
    """

    __slots__ = ()

    _domain_label: ClassVar[str] = "资源"

    def transition_to(self, target: LifecycleStatus | str) -> Self:
        target_status = coerce_enum(target, LifecycleStatus, "target_status")
        assert_lifecycle_transition(self._domain_label, self.status, target_status)
        return replace(self, status=target_status)

    def activate(self) -> Self:
        return self.transition_to(LifecycleStatus.ACTIVE)

    def enter_maintenance(self) -> Self:
        return self.transition_to(LifecycleStatus.IN_MAINTENANCE)

    def report_fault(self) -> Self:
        return self.transition_to(LifecycleStatus.FAULT)

    def suspend(self) -> Self:
        return self.transition_to(LifecycleStatus.SUSPENDED)

    def retire(self) -> Self:
        return self.transition_to(LifecycleStatus.RETIRED)


@dataclass(frozen=True, slots=True)
class Robot(_LifecycleActions):
    """机器人聚合根。"""

    _domain_label: ClassVar[str] = "机器人"

    robot_id: UUID
    project_id: UUID
    code: str
    name: str
    robot_type: str
    status: LifecycleStatus | str = LifecycleStatus.PROVISIONED
    vendor: str | None = None
    model: str | None = None
    serial_number: str | None = None
    firmware_version: str | None = None
    hardware_version: str | None = None
    calibration_profile_id: UUID | None = None
    capability_profile: Mapping[str, object] = field(default_factory=dict)
    location_id: UUID | None = None
    owner_user_id: UUID | None = None
    version: int = 1
    # 状态语义（G-09/G-10）：与 Device/Sensor 对齐——动作请求体的 reason/fault
    # 必须落库，否则"为什么挂起/故障"无从追溯。Robot 此前缺这些字段，
    # 导致 G-01 的补路由工作必须先补模型，否则状态动作语义无处持久化。
    status_reason: str | None = None
    fault_code: str | None = None
    fault_detail: str | None = None
    fault_occurred_at: datetime | None = None
    status_changed_at: datetime | None = None
    status_changed_by: UUID | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "code",
            normalized_text(self.code, "code", max_length=CODE_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "name",
            normalized_text(self.name, "name", max_length=NAME_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "robot_type",
            normalized_text(
                self.robot_type,
                "robot_type",
                max_length=CODE_MAX_LENGTH,
            ),
        )
        object.__setattr__(
            self,
            "status",
            coerce_enum(self.status, LifecycleStatus, "status"),
        )
        for name in ("vendor", "model", "serial_number"):
            object.__setattr__(
                self,
                name,
                optional_text(getattr(self, name), name, max_length=LABEL_MAX_LENGTH),
            )
        for name in ("firmware_version", "hardware_version"):
            object.__setattr__(
                self,
                name,
                optional_text(getattr(self, name), name, max_length=VERSION_MAX_LENGTH),
            )
        object.__setattr__(
            self,
            "capability_profile",
            frozen_mapping(self.capability_profile, "capability_profile"),
        )
        if self.version < 1:
            raise DomainValidationError("version 必须大于等于 1")


@dataclass(frozen=True, slots=True)
class Device(_LifecycleActions):
    """设备聚合根；设备可独立存在，也可挂载到机器人。"""

    _domain_label: ClassVar[str] = "设备"

    device_id: UUID
    project_id: UUID
    code: str
    name: str
    device_type: DeviceType | str
    robot_id: UUID | None = None
    status: LifecycleStatus | str = LifecycleStatus.PROVISIONED
    vendor: str | None = None
    model: str | None = None
    serial_number: str | None = None
    firmware_version: str | None = None
    hardware_version: str | None = None
    calibration_profile_id: UUID | None = None
    capability_profile: Mapping[str, object] = field(default_factory=dict)
    location_id: UUID | None = None
    owner_user_id: UUID | None = None
    version: int = 1
    # 状态语义（G-09/G-10）：动作请求体的 reason/fault 信息必须落库，
    # 否则"为什么挂起/故障"无从追溯，审计也只能看到状态迁移。
    status_reason: str | None = None
    fault_code: str | None = None
    fault_detail: str | None = None
    fault_occurred_at: datetime | None = None
    status_changed_at: datetime | None = None
    status_changed_by: UUID | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "code",
            normalized_text(self.code, "code", max_length=CODE_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "name",
            normalized_text(self.name, "name", max_length=NAME_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "device_type",
            coerce_enum(self.device_type, DeviceType, "device_type"),
        )
        object.__setattr__(
            self,
            "status",
            coerce_enum(self.status, LifecycleStatus, "status"),
        )
        for name in ("vendor", "model", "serial_number"):
            object.__setattr__(
                self,
                name,
                optional_text(getattr(self, name), name, max_length=LABEL_MAX_LENGTH),
            )
        for name in ("firmware_version", "hardware_version"):
            object.__setattr__(
                self,
                name,
                optional_text(getattr(self, name), name, max_length=VERSION_MAX_LENGTH),
            )
        object.__setattr__(
            self,
            "capability_profile",
            frozen_mapping(self.capability_profile, "capability_profile"),
        )
        if self.device_type is DeviceType.BASTION_HOST:
            validate_bastion_capability(self.capability_profile)
        if self.version < 1:
            raise DomainValidationError("version 必须大于等于 1")


@dataclass(frozen=True, slots=True)
class Sensor(_LifecycleActions):
    """传感器聚合根。

    ``robot_id`` 与 ``device_id`` 至少提供一个；二者可同时提供，
    表示传感器安装在挂载于机器人的设备上。
    """

    _domain_label: ClassVar[str] = "传感器"

    sensor_id: UUID
    project_id: UUID
    code: str
    sensor_type: SensorType | str
    sample_rate_hz: float
    coordinate_frame: str
    # ADR-0019 阶段 1：frame_id 为坐标系标识，frame_convention 为坐标约定。
    # coordinate_frame 保留并继续写入（DEPRECATED），阶段 2 移除。
    frame_id: str | None = None
    frame_convention: FrameConvention | str = FrameConvention.UNSPECIFIED
    robot_id: UUID | None = None
    device_id: UUID | None = None
    status: LifecycleStatus | str = LifecycleStatus.PROVISIONED
    vendor: str | None = None
    model: str | None = None
    serial_number: str | None = None
    resolution_w: int | None = None
    resolution_h: int | None = None
    bit_depth: int | None = None
    channels: int | None = None
    intrinsic_calibration_id: UUID | None = None
    extrinsic_calibration_id: UUID | None = None
    sync_mode: SensorSyncMode | str = SensorSyncMode.NONE
    sync_group: str | None = None
    firmware_version: str | None = None
    calibration_profile_id: UUID | None = None
    mount_position: str | None = None
    version: int = 1
    # 状态语义（G-09/G-10）：动作请求体的 reason/fault 信息必须落库，
    # 否则"为什么挂起/故障"无从追溯，审计也只能看到状态迁移。
    status_reason: str | None = None
    fault_code: str | None = None
    fault_detail: str | None = None
    fault_occurred_at: datetime | None = None
    status_changed_at: datetime | None = None
    status_changed_by: UUID | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "code",
            normalized_text(self.code, "code", max_length=CODE_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "sensor_type",
            coerce_enum(self.sensor_type, SensorType, "sensor_type"),
        )
        object.__setattr__(
            self,
            "status",
            coerce_enum(self.status, LifecycleStatus, "status"),
        )
        object.__setattr__(
            self,
            "sync_mode",
            coerce_enum(self.sync_mode, SensorSyncMode, "sync_mode"),
        )
        object.__setattr__(
            self,
            "sample_rate_hz",
            positive_float(self.sample_rate_hz, "sample_rate_hz"),
        )
        # ADR-0019：frame_id 缺省回落到 coordinate_frame（向后兼容）；
        # 两者都给且不一致时报错——不静默择一。
        raw_frame_id = getattr(self, "frame_id", None)
        if raw_frame_id:
            resolved = normalized_text(raw_frame_id, "frame_id", max_length=200)
            if resolved != self.coordinate_frame.strip():
                raise DomainValidationError(
                    "frame_id 与 coordinate_frame 不一致；阶段 1 二者必须表达同一坐标系"
                )
            object.__setattr__(self, "frame_id", resolved)
        else:
            object.__setattr__(self, "frame_id", self.coordinate_frame.strip())
        convention = getattr(self, "frame_convention", FrameConvention.UNSPECIFIED)
        object.__setattr__(
            self,
            "frame_convention",
            (
                convention
                if isinstance(convention, FrameConvention)
                else FrameConvention(convention)
            ),
        )

        object.__setattr__(
            self,
            "coordinate_frame",
            normalized_text(
                self.coordinate_frame,
                "coordinate_frame",
                max_length=FRAME_MAX_LENGTH,
            ),
        )
        for name in ("vendor", "model", "serial_number"):
            object.__setattr__(
                self,
                name,
                optional_text(getattr(self, name), name, max_length=LABEL_MAX_LENGTH),
            )
        object.__setattr__(
            self,
            "sync_group",
            optional_text(self.sync_group, "sync_group", max_length=CODE_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "firmware_version",
            optional_text(
                self.firmware_version,
                "firmware_version",
                max_length=VERSION_MAX_LENGTH,
            ),
        )
        object.__setattr__(
            self,
            "mount_position",
            optional_text(
                self.mount_position,
                "mount_position",
                max_length=FRAME_MAX_LENGTH,
            ),
        )

        if self.robot_id is None and self.device_id is None:
            raise DomainValidationError("传感器必须至少关联机器人或设备")
        self._validate_resolution()
        for name in ("bit_depth", "channels"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, positive_int(value, name))
        if self.version < 1:
            raise DomainValidationError("version 必须大于等于 1")

    def _validate_resolution(self) -> None:
        if (self.resolution_w is None) != (self.resolution_h is None):
            raise DomainValidationError("resolution_w 与 resolution_h 必须同时提供")
        if self.resolution_w is not None:
            object.__setattr__(
                self,
                "resolution_w",
                positive_int(self.resolution_w, "resolution_w"),
            )
        if self.resolution_h is not None:
            object.__setattr__(
                self,
                "resolution_h",
                positive_int(self.resolution_h, "resolution_h"),
            )
