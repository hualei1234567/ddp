/**
 * 账号与权限管理（仅平台管理员）。
 *
 * 页面只负责展示与提交；角色/状态的合法性（不能停用自己、必须保留一个管理员、
 * 乐观锁版本）全部由服务端裁决，失败时如实展示服务端错误，不在前端另写一套规则。
 */

import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  Modal,
  Popconfirm,
  Radio,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "../../auth/authContext";
import { ApiError } from "../../services/api";
import {
  userAdminApi,
  type AccountStatus,
  type PlatformRole,
  type UserAccount,
} from "../../services/authApi";

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return error instanceof Error ? error.message : "操作失败，请稍后重试。";
}

export default function UsersPage() {
  const { user } = useAuth();
  const [rows, setRows] = useState<UserAccount[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<AccountStatus | "ALL">("ALL");
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [messageApi, contextHolder] = message.useMessage();
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm] = Form.useForm();
  const [resetTarget, setResetTarget] = useState<UserAccount | null>(null);
  const [resetForm] = Form.useForm();

  const isAdmin = user?.platform_role === "admin";

  const load = useCallback(
    async (cursor: string | null) => {
      setLoading(true);
      setError(null);
      try {
        const page = await userAdminApi.list({
          status: statusFilter === "ALL" ? undefined : statusFilter,
          cursor,
          limit: 20,
        });
        setRows((previous) => (cursor ? [...previous, ...page.items] : page.items));
        setNextCursor(page.next_cursor);
      } catch (caught) {
        setError(errorText(caught));
      } finally {
        setLoading(false);
      }
    },
    [statusFilter],
  );

  useEffect(() => {
    if (isAdmin) {
      void load(null);
    }
  }, [isAdmin, load]);

  if (!isAdmin) {
    return (
      <Alert
        type="warning"
        showIcon
        message="无权访问"
        description="账号管理仅对平台管理员开放。"
      />
    );
  }

  const handleCreate = async (values: {
    email: string;
    password: string;
    display_name: string;
    platform_role: PlatformRole;
  }) => {
    try {
      await userAdminApi.create(values);
      messageApi.success("账号已创建");
      setCreateOpen(false);
      createForm.resetFields();
      await load(null);
    } catch (caught) {
      messageApi.error(errorText(caught));
    }
  };

  const toggleStatus = async (record: UserAccount) => {
    const nextStatus: AccountStatus = record.status === "ACTIVE" ? "DISABLED" : "ACTIVE";
    try {
      await userAdminApi.patch(record.user_id, { status: nextStatus }, record.version);
      messageApi.success(nextStatus === "ACTIVE" ? "已启用" : "已停用");
      await load(null);
    } catch (caught) {
      messageApi.error(errorText(caught));
    }
  };

  const changeRole = async (record: UserAccount, role: PlatformRole) => {
    try {
      await userAdminApi.patch(record.user_id, { platform_role: role }, record.version);
      messageApi.success("角色已更新");
      await load(null);
    } catch (caught) {
      messageApi.error(errorText(caught));
    }
  };

  const handleReset = async (values: { new_password: string }) => {
    if (!resetTarget) {
      return;
    }
    try {
      await userAdminApi.resetPassword(resetTarget.user_id, values.new_password);
      messageApi.success("密码已重置，该账号的旧会话已失效");
      setResetTarget(null);
      resetForm.resetFields();
    } catch (caught) {
      messageApi.error(errorText(caught));
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      {contextHolder}
      <Card>
        <Space wrap align="center" style={{ justifyContent: "space-between", width: "100%" }}>
          <Space wrap>
            <Typography.Text strong>账号目录</Typography.Text>
            <Select
              value={statusFilter}
              style={{ width: 140 }}
              onChange={(value) => setStatusFilter(value)}
              options={[
                { value: "ALL", label: "全部状态" },
                { value: "ACTIVE", label: "启用中" },
                { value: "DISABLED", label: "已停用" },
              ]}
            />
            <Button onClick={() => void load(null)}>刷新</Button>
          </Space>
          <Button type="primary" onClick={() => setCreateOpen(true)}>
            新建账号
          </Button>
        </Space>
        {error ? (
          <Alert type="error" showIcon message={error} style={{ marginTop: 12 }} />
        ) : null}
        <Table<UserAccount>
          rowKey="user_id"
          style={{ marginTop: 12 }}
          loading={loading}
          dataSource={rows}
          pagination={false}
          locale={{ emptyText: "暂无账号" }}
          columns={[
            { title: "显示名称", dataIndex: "display_name" },
            {
              title: "邮箱",
              dataIndex: "email",
              render: (value: string | null) => value ?? <Tag>外部签发</Tag>,
            },
            {
              title: "平台角色",
              dataIndex: "platform_role",
              render: (value: PlatformRole, record) => (
                <Select
                  size="small"
                  value={value}
                  style={{ width: 110 }}
                  disabled={record.user_id === user?.user_id}
                  onChange={(next) => void changeRole(record, next as PlatformRole)}
                  options={[
                    { value: "member", label: "成员" },
                    { value: "admin", label: "管理员" },
                  ]}
                />
              ),
            },
            {
              title: "状态",
              dataIndex: "status",
              render: (value: AccountStatus) => (
                <Tag color={value === "ACTIVE" ? "green" : "red"}>
                  {value === "ACTIVE" ? "启用中" : "已停用"}
                </Tag>
              ),
            },
            {
              title: "最近登录",
              dataIndex: "last_login_at",
              render: (value: string | null) =>
                value ? new Date(value).toLocaleString() : "从未登录",
            },
            {
              title: "操作",
              key: "actions",
              render: (_, record) => (
                <Space>
                  <Popconfirm
                    title={
                      record.status === "ACTIVE" ? "确认停用该账号？" : "确认启用该账号？"
                    }
                    onConfirm={() => void toggleStatus(record)}
                  >
                    <Button size="small" danger={record.status === "ACTIVE"}>
                      {record.status === "ACTIVE" ? "停用" : "启用"}
                    </Button>
                  </Popconfirm>
                  <Button size="small" onClick={() => setResetTarget(record)}>
                    重置密码
                  </Button>
                </Space>
              ),
            },
          ]}
        />
        {nextCursor ? (
          <Button style={{ marginTop: 12 }} onClick={() => void load(nextCursor)}>
            加载更多
          </Button>
        ) : null}
      </Card>

      <Modal
        title="新建账号"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        okText="创建"
        destroyOnClose
      >
        <Form form={createForm} layout="vertical" onFinish={handleCreate} initialValues={{ platform_role: "member" }}>
          <Form.Item label="显示名称" name="display_name" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item
            label="邮箱"
            name="email"
            rules={[{ required: true, type: "email", message: "请输入合法邮箱" }]}
          >
            <Input />
          </Form.Item>
          <Form.Item label="初始密码" name="password" rules={[{ required: true }]}>
            <Input.Password placeholder="至少 10 个字符" />
          </Form.Item>
          <Form.Item label="平台角色" name="platform_role">
            <Radio.Group>
              <Radio.Button value="member">成员</Radio.Button>
              <Radio.Button value="admin">管理员</Radio.Button>
            </Radio.Group>
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={`重置密码：${resetTarget?.display_name ?? ""}`}
        open={resetTarget !== null}
        onCancel={() => setResetTarget(null)}
        onOk={() => resetForm.submit()}
        okText="重置"
        destroyOnClose
      >
        <Form form={resetForm} layout="vertical" onFinish={handleReset}>
          <Form.Item
            label="新密码"
            name="new_password"
            rules={[{ required: true, min: 10, message: "至少 10 个字符" }]}
          >
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
