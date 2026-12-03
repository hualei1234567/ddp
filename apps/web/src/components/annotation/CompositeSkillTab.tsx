import { DeleteOutlined, MinusCircleOutlined, PlusOutlined } from "@ant-design/icons";
import {
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import { useCallback, useEffect, useState } from "react";

import {
  atomicSkillsApi,
  type AtomicSkill,
  type CompositeExecutionMode,
  type CompositeSkill,
} from "../../services/atomicSkills";

const MODE_COLOR: Record<CompositeExecutionMode, string> = {
  SEQ: "blue",
  PARALLEL: "purple",
  RECOVERY: "orange",
};

const MODE_LABEL: Record<CompositeExecutionMode, string> = {
  SEQ: "串行",
  PARALLEL: "双臂/并行",
  RECOVERY: "异常恢复",
};

interface Props {
  projectId: string;
  atomicSkills: AtomicSkill[];
}

export default function CompositeSkillTab({ projectId, atomicSkills }: Props) {
  const [items, setItems] = useState<CompositeSkill[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<CompositeSkill | null>(null);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await atomicSkillsApi.listCompositeSkills(projectId, {
        q: searchText || undefined,
      });
      setItems(res.items);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载组合技能失败");
    } finally {
      setLoading(false);
    }
  }, [projectId, searchText]);

  useEffect(() => {
    void load();
  }, [load]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({
      category: "通用抓取",
      enabled: true,
      steps: [{ execution_mode: "SEQ", optional: false }],
    });
    setModalOpen(true);
  };

  const openEdit = (record: CompositeSkill) => {
    setEditing(record);
    form.setFieldsValue({
      composite_key: record.composite_key,
      name: record.name,
      category: record.category,
      description: record.description,
      pre_condition: record.pre_condition,
      post_condition: record.post_condition,
      enabled: record.enabled,
      steps: record.steps.map((s) => ({
        atomic_skill_id: s.atomic_skill_id,
        execution_mode: s.execution_mode,
        parallel_group: s.parallel_group ?? undefined,
        optional: s.optional,
        transition_note: s.transition_note,
      })),
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      if (editing) {
        await atomicSkillsApi.updateCompositeSkill(projectId, editing.composite_skill_id, {
          name: values.name,
          category: values.category,
          description: values.description ?? "",
          pre_condition: values.pre_condition ?? "",
          post_condition: values.post_condition ?? "",
          enabled: values.enabled,
          steps: values.steps,
        });
        message.success("组合技能已更新");
      } else {
        await atomicSkillsApi.createCompositeSkill(projectId, {
          composite_key: values.composite_key,
          name: values.name,
          category: values.category ?? "通用任务",
          description: values.description ?? "",
          pre_condition: values.pre_condition ?? "",
          post_condition: values.post_condition ?? "",
          enabled: values.enabled ?? true,
          steps: values.steps,
        });
        message.success("组合技能已创建");
      }
      setModalOpen(false);
      await load();
    } catch (err) {
      if (err && typeof err === "object" && "errorFields" in err) return;
      message.error(err instanceof Error ? err.message : "保存组合技能失败");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await atomicSkillsApi.deleteCompositeSkill(projectId, id);
      message.success("已删除组合技能");
      await load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "删除失败");
    }
  };

  const skillOptions = atomicSkills
    .filter((s) => s.enabled)
    .map((s) => ({
      value: s.skill_id,
      label: `${s.name} (${s.action_id}) · ${s.fps_interval.label}`,
    }));

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Space wrap style={{ width: "100%", justifyContent: "space-between" }}>
        <Space wrap>
          <Input.Search
            allowClear
            placeholder="搜索组合技能名称 / 键 / 分类"
            style={{ width: 280 }}
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            onSearch={() => void load()}
          />
          <Typography.Text type="secondary">
            共 {items.length} 个组合技能（支持串行 SEQ / 双臂并行 PARALLEL / 异常恢复 RECOVERY）
          </Typography.Text>
        </Space>
        <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
          新建组合技能
        </Button>
      </Space>

      <Table<CompositeSkill>
        rowKey="composite_skill_id"
        loading={loading}
        dataSource={items}
        pagination={{ pageSize: 10 }}
        columns={[
          {
            title: "组合技能",
            key: "name",
            width: 220,
            render: (_, r) => (
              <Space direction="vertical" size={2}>
                <Typography.Text strong>{r.name}</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {r.composite_key}
                </Typography.Text>
              </Space>
            ),
          },
          {
            title: "分类",
            dataIndex: "category",
            width: 110,
            render: (v: string) => <Tag color="cyan">{v}</Tag>,
          },
          {
            title: "原子技能编排流",
            key: "steps",
            render: (_, r) => (
              <Space wrap size={[4, 6]}>
                {r.steps.map((st, idx) => (
                  <Tooltip
                    key={st.step_id}
                    title={`#${st.step_order} ${st.skill_name} (${st.action_id}) | ${MODE_LABEL[st.execution_mode]} | [${st.fps_min}, ${st.fps_max}] fps${st.transition_note ? ` · ${st.transition_note}` : ""}`}
                  >
                    <Tag color={MODE_COLOR[st.execution_mode]}>
                      {idx + 1}. {st.skill_name}
                      {st.execution_mode !== "SEQ" ? ` [${MODE_LABEL[st.execution_mode]}]` : ""}
                      {st.optional ? " (可选)" : ""}
                    </Tag>
                  </Tooltip>
                ))}
              </Space>
            ),
          },
          {
            title: "状态",
            dataIndex: "enabled",
            width: 80,
            render: (v: boolean) => (
              <Tag color={v ? "green" : "default"}>{v ? "启用" : "停用"}</Tag>
            ),
          },
          {
            title: "操作",
            key: "actions",
            width: 130,
            render: (_, r) => (
              <Space>
                <Button type="link" size="small" onClick={() => openEdit(r)}>
                  编辑
                </Button>
                <Popconfirm title="确认删除该组合技能？" onConfirm={() => void handleDelete(r.composite_skill_id)}>
                  <Button type="link" size="small" danger icon={<DeleteOutlined />} />
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title={editing ? `编辑组合技能：${editing.name}` : "新建组合原子技能"}
        open={modalOpen}
        width={760}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleSubmit()}
        okText="保存"
      >
        <Form form={form} layout="vertical">
          <Space style={{ display: "flex" }} size={12}>
            <Form.Item
              name="composite_key"
              label="组合技能键"
              rules={[{ required: true, message: "请输入唯一键（如 make_coffee）" }]}
              style={{ flex: 1 }}
            >
              <Input disabled={Boolean(editing)} placeholder="make_pour_over_coffee" />
            </Form.Item>
            <Form.Item
              name="name"
              label="显示名称"
              rules={[{ required: true, message: "请输入显示名称" }]}
              style={{ flex: 1 }}
            >
              <Input placeholder="手冲咖啡全流程" />
            </Form.Item>
            <Form.Item name="category" label="分类" style={{ width: 140 }}>
              <Input placeholder="双手与餐饮" />
            </Form.Item>
          </Space>
          <Form.Item name="description" label="任务描述">
            <Input.TextArea rows={2} placeholder="描述长程组合技能的目标与适用场景" />
          </Form.Item>
          <Space style={{ display: "flex" }} size={12}>
            <Form.Item name="pre_condition" label="前置条件 (Pre-condition)" style={{ flex: 1 }}>
              <Input placeholder="例：水瓶与空杯均直立于桌面" />
            </Form.Item>
            <Form.Item name="post_condition" label="后置验收 (Post-condition)" style={{ flex: 1 }}>
              <Input placeholder="例：倒满目标水量且拧紧瓶盖" />
            </Form.Item>
            <Form.Item name="enabled" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Space>

          <Form.List name="steps">
            {(fields, { add, remove }) => (
              <div>
                <Typography.Text strong style={{ display: "block", marginBottom: 8 }}>
                  子原子技能步骤编排（按执行顺序）
                </Typography.Text>
                {fields.map(({ key, name, ...restField }, idx) => (
                  <Space
                    key={key}
                    align="baseline"
                    style={{ display: "flex", marginBottom: 8 }}
                  >
                    <Tag>{idx + 1}</Tag>
                    <Form.Item
                      {...restField}
                      name={[name, "atomic_skill_id"]}
                      rules={[{ required: true, message: "请选择原子技能" }]}
                      style={{ width: 290, marginBottom: 0 }}
                    >
                      <Select showSearch optionFilterProp="label" placeholder="选择原子技能" options={skillOptions} />
                    </Form.Item>
                    <Form.Item
                      {...restField}
                      name={[name, "execution_mode"]}
                      initialValue="SEQ"
                      style={{ width: 120, marginBottom: 0 }}
                    >
                      <Select
                        options={[
                          { value: "SEQ", label: "串行 SEQ" },
                          { value: "PARALLEL", label: "并行 PARALLEL" },
                          { value: "RECOVERY", label: "恢复 RECOVERY" },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item
                      {...restField}
                      name={[name, "transition_note"]}
                      style={{ flex: 1, marginBottom: 0 }}
                    >
                      <Input placeholder="步骤衔接说明（可选）" />
                    </Form.Item>
                    {fields.length > 1 && (
                      <MinusCircleOutlined onClick={() => remove(name)} style={{ color: "#ff4d4f" }} />
                    )}
                  </Space>
                ))}
                <Button
                  type="dashed"
                  block
                  icon={<PlusOutlined />}
                  onClick={() => add({ execution_mode: "SEQ", optional: false })}
                >
                  添加一步原子技能
                </Button>
              </div>
            )}
          </Form.List>
        </Form>
      </Modal>
    </Space>
  );
}
