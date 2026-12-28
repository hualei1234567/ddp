"""跳板机设备档案：只允许连接拓扑，不允许凭据或命令进入数据库。"""

from uuid import uuid4

import pytest
from app.domain.devices import Device, DeviceType, DomainValidationError


def _device(capability: dict[str, object]) -> Device:
    return Device(
        device_id=uuid4(),
        project_id=uuid4(),
        code="bastion-1",
        name="G1 跳板机",
        device_type=DeviceType.BASTION_HOST,
        capability_profile=capability,
    )


def test_bastion_profile_accepts_safe_connection_reference() -> None:
    device = _device(
        {
            "bastion": {
                "host": "bastion.example.com",
                "port": 22,
                "protocol": "SSH",
                "credential_ref": "vault://ddp/g1-bastion",
                "network_zone": "robot-lan",
                "purpose": "G1 采集工作站跳转入口",
            }
        }
    )
    assert device.device_type is DeviceType.BASTION_HOST


@pytest.mark.parametrize(
    "bastion",
    [
        {"host": "bastion.example.com", "port": 22, "protocol": "SSH"},
        {
            "host": "bastion.example.com",
            "port": 22,
            "protocol": "SSH",
            "credential_ref": "vault://x",
            "password": "must-not-persist",
        },
        {
            "host": "bastion.example.com",
            "port": 22,
            "protocol": "SSH",
            "credential_ref": "vault://x",
            "command": "reboot",
        },
        {
            "host": "bastion.example.com",
            "port": 0,
            "protocol": "SSH",
            "credential_ref": "vault://x",
        },
    ],
)
def test_bastion_profile_rejects_secrets_commands_and_invalid_ports(
    bastion: dict[str, object],
) -> None:
    with pytest.raises(DomainValidationError):
        _device({"bastion": bastion})
