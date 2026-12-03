import {
  BranchesOutlined,
  PlusOutlined,
  ReloadOutlined,
  StopOutlined,
} from "@ant-design/icons";
import {
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import { useCallback, useEffect, useState } from "react";

import CompositeSkillTab from "../../components/annotation/CompositeSkillTab";
import PageContainer from "../../components/ui/PageContainer";
import ProjectScopeRequired from "../../components/ui/ProjectScopeRequired";
import { useProjectId } from "../../hooks/useProjectId";
import {
  atomicSkillsApi,
  type AtomicSkill,
} from "../../services/atomicSkills";

function AtomicSkillLibraryContent({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<AtomicSkill[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [onlyEnabled, setOnlyEnabled] = useState<boolean | undefined>(undefined);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AtomicSkill | null>(null);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await atomicSkillsApi.listSkills(projectId, {
        q: searchText || undefined,
        enabled: onlyEnabled,
      });
      setItems(res.items);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载原子技能库失败");
    } finally {
      setLoading(false);
    }
  }, [projectId, searchText, onlyEnabled]);

  useEffect(() => {
    void load();
  }, [load]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({
      fps_min: 10,
      fps_max: 60,
      min_inclusive: true,
      max_inclusive: true,
      enabled: true,
      extension_config_text: "{}",
    });
    setModalOpen(true);
  };

  const openEdit = (record: AtomicSkill) => {
    setEditing(record);
    form.setFieldsValue({
      action_id: record.action_id,
      name: record.name,
      description: record.description,
      expert_key: record.expert_key,
      fps_min: record.fps_interval.min_fps,
      fps_max: record.fps_interval.max_fps,
      min_inclusive: record.fps_interval.min_inclusive,
      max_inclusive: record.fps_interval.max_inclusive,
      enabled: record.enabled,
      extension_config_text: JSON.stringify(record.extension_config || {}, null, 2),
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    let extConfig: Record<string, unknown> = {};
    if (values.extension_config_text?.trim()) {
      try {
        extConfig = JSON.parse(values.extension_config_text);
      } catch {
        message.error("扩展配置必须是合法 JSON");
        return;
      }
    }
    const fps_interval = {
      min_fps: Number(values.fps_min),
      max_fps: Number(values.fps_max),
      min_inclusive: Boolean(values.min_inclusive),
      max_inclusive: Boolean(values.max_inclusive),
    };
    try {
      if (editing) {
        await atomicSkillsApi.updateSkill(projectId, editing.skill_id, {
          name: values.name,
          description: values.description || "",
          expert_key: values.expert_key,
          fps_interval,
          enabled: Boolean(values.enabled),
          extension_config: extConfig,
        });
        message.success("已更新原子技能专家");
      } else {
        await atomicSkillsApi.createSkill(projectId, {
          action_id: values.action_id,
          name: values.name,
          description: values.description || "",
          expert_key: values.expert_key,
          fps_interval,
          enabled: Boolean(values.enabled),
          extension_config: extConfig,
        });
        message.success("已注册新原子技能专家");
      }
      setModalOpen(false);
      await load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    }
  };

  const handleDisable = async (record: AtomicSkill) => {
    try {
      await atomicSkillsApi.disableSkill(projectId, record.skill_id);
      message.success(`已停用 ${record.name}`);
      await load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "停用失败");
    }
  };

  const handlePublishVersion = async (record: AtomicSkill) => {
    try {
      const next = await atomicSkillsApi.publishVersion(projectId, record.skill_id, {});
      message.success(`已发布 ${next.action_id} v${next.version}`);
      await load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "发布新版本失败");
    }
  };

  return (
    <PageContainer
      title="原子技能库"
      extra={
        <Space>
          <Input.Search
            placeholder="搜索动作名称 / ID"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            onSearch={() => void load()}
            style={{ width: 220 }}
            allowClear
          />
          <Select
            style={{ width: 120 }}
            placeholder="全部状态"
            allowClear
            value={onlyEnabled}
            onChange={setOnlyEnabled}
            options={[
              { label: "仅启用", value: true },
              { label: "仅停用", value: false },
            ]}
          />
          <Button icon={<ReloadOutlined />} onClick={() => void load()}>
            刷新
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            注册技能专家
          </Button>
        </Space>
      }
    >
      <Tabs
        defaultActiveKey="atomic"
        items={[
          {
            key: "atomic",
            label: `原子技能专家 (${items.length})`,
            children: (
              <Table<AtomicSkill>
                rowKey="skill_id"
                loading={loading}
                dataSource={items}
        columns={[
          { title: "原子动作 ID", dataIndex: "action_id", key: "action_id" },
          { title: "名称", dataIndex: "name", key: "name" },
          { title: "所属专家", dataIndex: "expert_key", key: "expert_key" },
          {
            title: "适用帧率区间",
            key: "fps",
            render: (_, r) => <Tag color="geekblue">{r.fps_interval.label}</Tag>,
          },
          {
            title: "版本",
            dataIndex: "version",
            key: "version",
            render: (v: number) => <Tag>v{v}</Tag>,
          },
          {
            title: "状态",
            dataIndex: "enabled",
            key: "enabled",
            render: (v: boolean) => (
              <Tag color={v ? "green" : "default"}>{v ? "启用" : "已停用"}</Tag>
            ),
          },
          {
            title: "功能描述",
            dataIndex: "description",
            key: "description",
            ellipsis: true,
          },
          {
            title: "操作",
            key: "actions",
            render: (_, r) => (
              <Space>
                <Button type="link" size="small" onClick={() => openEdit(r)}>
                  编辑
                </Button>
                <Button
                  type="link"
                  size="small"
                  icon={<BranchesOutlined />}
                  onClick={() => void handlePublishVersion(r)}
                >
                  新版本
                </Button>
                {r.enabled && (
                  <Button
                    type="link"
                    danger
                    size="small"
                    icon={<StopOutlined />}
                    onClick={() => void handleDisable(r)}
                  >
                    停用
                  </Button>
                )}
              </Space>
            ),
          },
        ]}
      />
            ),
          },
          {
            key: "composite",
            label: "组合技能编排 (Macro Skills)",
            children: <CompositeSkillTab projectId={projectId} atomicSkills={items} />,
          },
        ]}
      />

      <Modal
        open={modalOpen}
        title={editing ? `编辑 ${editing.action_id} v${editing.version}` : "注册原子技能专家"}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleSubmit()}
        width={600}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="action_id"
            label="原子动作 ID"
            rules={[{ required: true, message: "请输入原子动作 ID" }]}
          >
            <Input disabled={Boolean(editing)} placeholder="如 grasp_cube" />
          </Form.Item>
          <Form.Item
            name="name"
            label="名称"
            rules={[{ required: true, message: "请输入名称" }]}
          >
            <Input placeholder="如 抓取方块" />
          </Form.Item>
          <Form.Item
            name="expert_key"
            label="所属专家标识"
            rules={[{ required: true, message: "请输入所属专家标识" }]}
          >
            <Input placeholder="如 manipulation.grasp" />
          </Form.Item>
          <Form.Item name="description" label="功能描述">
            <Input.TextArea rows={2} placeholder="动作语义、适用场景说明" />
          </Form.Item>
          <Space wrap>
            <Form.Item name="min_inclusive" label="下限开闭">
              <Select
                options={[
                  { label: "[ 闭", value: true },
                  { label: "( 开", value: false },
                ]}
              />
            </Form.Item>
            <Form.Item
              name="fps_min"
              label="帧率下限 (fps)"
              rules={[{ required: true }]}
            >
              <InputNumber min={0.1} />
            </Form.Item>
            <Form.Item
              name="fps_max"
              label="帧率上限 (fps)"
              rules={[{ required: true }]}
            >
              <InputNumber min={0.1} />
            </Form.Item>
            <Form.Item name="max_inclusive" label="上限开闭">
              <Select
                options={[
                  { label: "] 闭", value: true },
                  { label: ") 开", value: false },
                ]}
              />
            </Form.Item>
          </Space>
          <Form.Item name="enabled" label="启用状态" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item
            name="extension_config_text"
            label={
              <Typography.Text>扩展配置入口 (JSON)</Typography.Text>
            }
          >
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
    </PageContainer>
  );
}

export default function AtomicSkillLibraryPage() {
  const projectId = useProjectId();
  if (!projectId) {
    return (
      <PageContainer title="原子技能库" description="可扩展的原子技能专家库">
        <ProjectScopeRequired scope="原子技能库" />
      </PageContainer>
    );
  }
  return <AtomicSkillLibraryContent projectId={projectId} />;
}
