# ADR-0052：用标准库 scrypt 承担密码哈希

- 状态：已采纳
- 日期：2026-11-29
- 关联：V61-AUTH（账号密码登录）、`backend/app/infrastructure/auth/password.py`

## 背景

DDP 此前只有「外部签发 Bearer JWT」一种认证方式，`users` 表也没有任何凭据字段。
V61-AUTH 引入账号密码登录，需要选一个密码哈希方案。候选：

1. **`argon2-cffi`**：OWASP 首推的 Argon2id 实现；
2. **`bcrypt` / `passlib[bcrypt]`**：生态成熟，但 passlib 维护活跃度下降；
3. **`hashlib.scrypt`**：CPython 标准库对 OpenSSL scrypt 的封装（RFC 7914）。

## 决策

采用 **`hashlib.scrypt`**，参数 N=2¹⁵、r=8、p=3（OWASP《Password Storage
Cheat Sheet》列出的可接受档位之一），每用户 16 字节随机盐，编码格式
`scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>`，校验用 `hmac.compare_digest`。

## 理由

- **不是自研密码学**：scrypt 由 OpenSSL 实现，CPython 只做参数绑定；CLAUDE.md
  「不得手写已知有标准解法的底层协议」约束的是自己实现算法，不适用于标准库封装。
- **零新增依赖**：Argon2id 需要编译型扩展，会给镜像构建、供应链审计与
  多平台发布各加一层成本；本项目当前规模下收益不足以抵消。
- **参数可升级**：编码串自带参数，`needs_rehash` 在登录成功时按新参数就地升级，
  将来提高成本因子不需要迁移脚本。
- **抗 DoS**：解析时对 n/r/p 设上限（n≤2²⁰ 等），被篡改的哈希串不会让服务器
  做超大计算。

## 后果

- 单次哈希约数十毫秒：登录接口的 CPU 成本高于 JWT 校验，这是密码认证的固有代价；
  已在依赖层做进程级单例，避免每个请求重复构造哈希器或重算诱饵哈希。
- 若将来需要 Argon2id（例如合规要求），只需替换 `PasswordHasher` 端口的实现，
  `needs_rehash` 会驱动存量密码在用户下次登录时平滑迁移。

## 替代方案与不采用原因

| 方案 | 不采用原因 |
|---|---|
| Argon2id（argon2-cffi） | 编译依赖带来的构建/审计成本；当前威胁模型下 scrypt 已足够 |
| bcrypt（passlib） | 72 字节密码截断；passlib 维护活跃度下降 |
| PBKDF2 | 抗 GPU 能力弱于 scrypt/Argon2id |
| 自研加盐 SHA-256 | 不满足抗暴力破解要求，禁止 |
