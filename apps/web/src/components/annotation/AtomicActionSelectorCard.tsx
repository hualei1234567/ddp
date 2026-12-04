import {
  DeleteOutlined,
  PlusOutlined,
  ScissorOutlined,
} from "@ant-design/icons";
import {
  Alert,
  Button,
  Collapse,
  Input,
  InputNumber,
  List,
  Select,
  Slider,
  Space,
  Tag,
  Typography,
  message,
} from "antd";
import { useCallback, useEffect, useState } from "react";

import {
  atomicSkillsApi,
  type AnnotationAtomicAction,
  type AtomicSkill,
  type CompositeSkill,
  type IntervalOverlapWarning,
} from "../../services/atomicSkills";

interface Props {
  projectId: string;
  targetId: string;
  targetType?: "ASSIGNMENT" | "EPISODE" | "RECORD";
  disabled?: boolean;
}

export default function AtomicActionSelectorCard({
  projectId,
  targetId,
  targetType = "ASSIGNMENT",
  disabled = false,
}: Props) {
  const [searchText, setSearchText] = useState("");
  const [fpsMin, setFpsMin] = useState<number>(15);
  const [fpsMax, setFpsMax] = useState<number>(30);
  const [minInclusive, setMinInclusive] = useState<boolean>(true);
  const [maxInclusive, setMaxInclusive] = useState<boolean>(true);
  const [selectedSkillId, setSelectedSkillId] = useState<string | undefined>();
  const [notes, setNotes] = useState("");

  const [skills, setSkills] = useState<AtomicSkill[]>([]);
  const [compositeSkills, setCompositeSkills] = useState<CompositeSkill[]>([]);
  const [selectedCompositeId, setSelectedCompositeId] = useState<
    string | undefined
  >();
  const [applyingComposite, setApplyingComposite] = useState(false);
  const [bindings, setBindings] = useState<AnnotationAtomicAction[]>([]);
  const [warnings, setWarnings] = useState<IntervalOverlapWarning[]>([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const fpsError =
    fpsMin <= 0 || fpsMax <= 0
      ? "帧率上下限必须大于 0"
      : fpsMin > fpsMax
        ? "帧率下限不能大于上限"
        : fpsMin === fpsMax && (!minInclusive || !maxInclusive)
          ? "上下限相等时必须为闭区间 [x, x]"
          : null;

  const loadSkills = useCallback(async () => {
    if (fpsError) return;
    try {
      const res = await atomicSkillsApi.listSkills(projectId, {
        q: searchText || undefined,
        enabled: true,
        fps_min: fpsMin,
        fps_max: fpsMax,
        fps_min_inclusive: minInclusive,
        fps_max_inclusive: maxInclusive,
      });
      setSkills(res.items);
    } catch {
      // 忽略静默加载错误
    }
  }, [
    projectId,
    searchText,
    fpsMin,
    fpsMax,
    minInclusive,
    maxInclusive,
    fpsError,
  ]);

  const loadBindings = useCallback(async () => {
    setLoading(true);
    try {
      const res = await atomicSkillsApi.listBindings(
        projectId,
        targetId,
        targetType,
      );
      setBindings(res.items);
      setWarnings(res.interval_overlap_warnings);
    } catch {
      // 忽略
    } finally {
      setLoading(false);
    }
  }, [projectId, targetId, targetType]);

  useEffect(() => {
    void loadSkills();
  }, [loadSkills]);

  useEffect(() => {
    void loadBindings();
  }, [loadBindings]);

  useEffect(() => {
    atomicSkillsApi
      .listCompositeSkills(projectId, { enabled: true })
      .then((res) => setCompositeSkills(res.items))
      .catch(() => setCompositeSkills([]));
  }, [projectId]);

  const handleApplyComposite = async () => {
    if (!selectedCompositeId) return;
    setApplyingComposite(true);
    try {
      const res = await atomicSkillsApi.applyCompositeSkill(
        projectId,
        selectedCompositeId,
        {
          target_type: targetType,
          target_id: targetId,
          include_optional: true,
        },
      );
      message.success(
        `已套用组合技能「${res.composite_name}」：新增 ${res.created_count} 步，跳过重复 ${res.skipped_count} 步`,
      );
      setSelectedCompositeId(undefined);
      await loadBindings();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "套用组合技能失败");
    } finally {
      setApplyingComposite(false);
    }
  };

  const selectedSkill = skills.find((s) => s.skill_id === selectedSkillId);

  const handleBind = async () => {
    if (!selectedSkillId || fpsError) return;
    setSubmitting(true);
    try {
      await atomicSkillsApi.bindAction(projectId, {
        target_type: targetType,
        target_id: targetId,
        skill_id: selectedSkillId,
        fps_interval: {
          min_fps: fpsMin,
          max_fps: fpsMax,
          min_inclusive: minInclusive,
          max_inclusive: maxInclusive,
        },
        notes: notes.trim() || undefined,
      });
      message.success("已关联原子动作与帧率区间");
      setNotes("");
      await loadBindings();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "关联失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (bindingId: string) => {
    try {
      await atomicSkillsApi.deleteBinding(projectId, bindingId);
      message.success("已移除关联");
      await loadBindings();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "移除失败");
    }
  };

  return (
    <Collapse
      size="small"
      style={{ marginTop: 16 }}
      items={[
        {
          key: "atomic-actions",
          label: "原子动作与帧率区间标注",
          extra: <Tag color="blue">{bindings.length} 条已关联</Tag>,
          children: (
            <Space direction="vertical" style={{ width: "100%" }} size="middle">
              {compositeSkills.length > 0 && (
                <Space wrap>
                  <Typography.Text strong>组合技能模板:</Typography.Text>
                  <Select
                    size="small"
                    showSearch
                    allowClear
                    optionFilterProp="label"
                    style={{ minWidth: 260 }}
                    placeholder="选择组合技能一键展开子步骤"
                    disabled={disabled}
                    value={selectedCompositeId}
                    onChange={setSelectedCompositeId}
                    options={compositeSkills.map((c) => ({
                      value: c.composite_skill_id,
                      label: `[${c.category}] ${c.name} (${c.step_count} 步)`,
                    }))}
                  />
                  <Button
                    size="small"
                    type="primary"
                    ghost
                    disabled={disabled || !selectedCompositeId}
                    loading={applyingComposite}
                    onClick={() => void handleApplyComposite()}
                  >
                    一键套用组合技能
                  </Button>
                </Space>
              )}

              <div
                style={{
                  padding: "10px 14px 4px",
                  background: "#f8fafc",
                  borderRadius: 8,
                  border: "1px solid #e2e8f0",
                }}
              >
                <Space
                  wrap
                  style={{
                    width: "100%",
                    justifyContent: "space-between",
                    marginBottom: 4,
                  }}
                >
                  <Space wrap size={6}>
                    <Typography.Text strong>
                      鼠标拖拽切分帧率区间 (fps):
                    </Typography.Text>
                    <Tag color="geekblue">
                      {minInclusive ? "[" : "("}
                      {fpsMin}, {fpsMax}
                      {maxInclusive ? "]" : ")"} fps
                    </Tag>
                  </Space>
                  <Space wrap size={4}>
                    {[
                      { label: "5~15", min: 5, max: 15 },
                      { label: "15~30", min: 15, max: 30 },
                      { label: "30~60", min: 30, max: 60 },
                      { label: "60~120", min: 60, max: 120 },
                    ].map((preset) => (
                      <Button
                        key={preset.label}
                        size="small"
                        type="text"
                        disabled={disabled}
                        onClick={() => {
                          setFpsMin(preset.min);
                          setFpsMax(preset.max);
                        }}
                      >
                        {preset.label}
                      </Button>
                    ))}
                    <Button
                      size="small"
                      icon={<ScissorOutlined />}
                      disabled={disabled || fpsMax - fpsMin < 2}
                      onClick={() => {
                        const mid = Math.round((fpsMin + fpsMax) / 2);
                        setFpsMax(mid);
                        message.info(
                          `已按中点切分为前半段 [${fpsMin}, ${mid}] fps，关联后可继续标后半段 (${mid}, ${fpsMax}]`,
                        );
                      }}
                    >
                      中点切分
                    </Button>
                  </Space>
                </Space>
                <Slider
                  range
                  min={1}
                  max={120}
                  step={1}
                  disabled={disabled}
                  value={[
                    Math.max(1, Math.min(120, fpsMin)),
                    Math.max(1, Math.min(120, fpsMax)),
                  ]}
                  onChange={(val) => {
                    if (Array.isArray(val) && val.length === 2) {
                      setFpsMin(val[0] ?? 1);
                      setFpsMax(val[1] ?? 30);
                    }
                  }}
                  marks={{
                    1: "1",
                    15: "15",
                    30: "30",
                    60: "60",
                    90: "90",
                    120: "120 fps",
                  }}
                />
                <Space wrap style={{ marginTop: 4 }}>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    精确边界:
                  </Typography.Text>
                  <Select
                    size="small"
                    value={minInclusive}
                    onChange={setMinInclusive}
                    disabled={disabled}
                    options={[
                      { label: "[ 闭", value: true },
                      { label: "( 开", value: false },
                    ]}
                  />
                  <InputNumber
                    size="small"
                    min={0.1}
                    step={1}
                    value={fpsMin}
                    disabled={disabled}
                    onChange={(v) => setFpsMin(Number(v ?? 1))}
                    placeholder="下限"
                  />
                  <span>~</span>
                  <InputNumber
                    size="small"
                    min={0.1}
                    step={1}
                    value={fpsMax}
                    disabled={disabled}
                    onChange={(v) => setFpsMax(Number(v ?? 30))}
                    placeholder="上限"
                  />
                  <Select
                    size="small"
                    value={maxInclusive}
                    onChange={setMaxInclusive}
                    disabled={disabled}
                    options={[
                      { label: "] 闭", value: true },
                      { label: ") 开", value: false },
                    ]}
                  />
                </Space>
              </div>

              {fpsError && <Alert type="error" showIcon message={fpsError} />}

              <Space wrap style={{ width: "100%" }}>
                <Input
                  size="small"
                  style={{ width: 200 }}
                  placeholder="按动作名称 / ID 搜索"
                  value={searchText}
                  disabled={disabled}
                  onChange={(e) => setSearchText(e.target.value)}
                  allowClear
                />
                <Select
                  size="small"
                  style={{ minWidth: 280 }}
                  placeholder="选择适配当前帧率区间的原子动作"
                  value={selectedSkillId}
                  disabled={disabled || Boolean(fpsError)}
                  onChange={setSelectedSkillId}
                  allowClear
                  options={skills.map((s) => ({
                    value: s.skill_id,
                    label: `${s.name} (${s.action_id} v${s.version}) · ${s.fps_interval.label}${
                      s.match_level === "PARTIAL_OVERLAP" ? " [部分重叠]" : ""
                    }`,
                  }))}
                />
                <Input
                  size="small"
                  style={{ width: 180 }}
                  placeholder="备注（可选）"
                  value={notes}
                  disabled={disabled}
                  onChange={(e) => setNotes(e.target.value)}
                />
                <Button
                  size="small"
                  type="primary"
                  icon={<PlusOutlined />}
                  loading={submitting}
                  disabled={disabled || !selectedSkillId || Boolean(fpsError)}
                  onClick={() => void handleBind()}
                >
                  关联动作
                </Button>
              </Space>

              {selectedSkill && (
                <Alert
                  type={
                    selectedSkill.match_level === "PARTIAL_OVERLAP"
                      ? "warning"
                      : "info"
                  }
                  showIcon
                  message={`${selectedSkill.name}（${selectedSkill.action_id} v${selectedSkill.version} · 专家：${selectedSkill.expert_key}）`}
                  description={
                    <>
                      <div>{selectedSkill.description || "无额外功能描述"}</div>
                      {selectedSkill.overlap_warning && (
                        <div style={{ marginTop: 4 }}>
                          {selectedSkill.overlap_warning}
                        </div>
                      )}
                    </>
                  }
                />
              )}

              {warnings.length > 0 && (
                <Alert
                  type="warning"
                  showIcon
                  message="检测到帧率区间重叠"
                  description={warnings.map((w, idx) => (
                    <div key={idx}>{w.message}</div>
                  ))}
                />
              )}

              <List
                size="small"
                loading={loading}
                locale={{ emptyText: "暂未关联原子动作" }}
                dataSource={bindings}
                renderItem={(item) => (
                  <List.Item
                    actions={
                      disabled
                        ? []
                        : [
                            <Button
                              key="del"
                              type="link"
                              danger
                              size="small"
                              icon={<DeleteOutlined />}
                              onClick={() => void handleDelete(item.binding_id)}
                            >
                              移除
                            </Button>,
                          ]
                    }
                  >
                    <Space wrap>
                      <Typography.Text strong>
                        {item.skill_name}
                      </Typography.Text>
                      <Tag>
                        {item.action_id} v{item.skill_version}
                      </Tag>
                      <Tag color="geekblue">{item.fps_interval.label}</Tag>
                      <Tag
                        color={
                          item.match_level === "EXACT_COVER"
                            ? "green"
                            : "orange"
                        }
                      >
                        {item.match_level === "EXACT_COVER"
                          ? "完全覆盖"
                          : "部分重叠"}
                      </Tag>
                      {item.notes && (
                        <Typography.Text type="secondary">
                          {item.notes}
                        </Typography.Text>
                      )}
                    </Space>
                  </List.Item>
                )}
              />
            </Space>
          ),
        },
      ]}
    />
  );
}
