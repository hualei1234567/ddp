"""scrypt 密码哈希适配器单测（生产参数，只跑必要次数以控制耗时）。"""

from __future__ import annotations

from app.infrastructure.auth.password import ScryptParams, ScryptPasswordHasher


def test_hash_is_salted_and_verifiable() -> None:
    hasher = ScryptPasswordHasher()
    first = hasher.hash("一个足够长的密码-2026")
    second = hasher.hash("一个足够长的密码-2026")

    assert first != second, "同一密码两次哈希必须因随机盐而不同"
    assert first.startswith("scrypt$")
    assert hasher.verify("一个足够长的密码-2026", first)
    assert not hasher.verify("错误密码-xxxxxx", first)


def test_needs_rehash_detects_weaker_stored_params() -> None:
    weak = ScryptPasswordHasher(ScryptParams(n=2**10, r=8, p=1))
    strong = ScryptPasswordHasher()

    encoded = weak.hash("legacy-password-2026")
    assert strong.verify("legacy-password-2026", encoded)
    assert strong.needs_rehash(encoded)
    assert not weak.needs_rehash(encoded)


def test_malformed_encoded_string_is_not_verified() -> None:
    hasher = ScryptPasswordHasher()
    for bad in [
        "",
        "plaintext",
        "bcrypt$10$abc",
        "scrypt$x$8$3$abc$def",
        # 参数被篡改成超大 N：必须拒绝而不是尝试计算
        "scrypt$1073741824$8$3$AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 43 + "=",
    ]:
        assert hasher.verify("whatever-password", bad) is False
        assert hasher.needs_rehash(bad) is True
