import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
  PauseCircleOutlined,
  PlayCircleOutlined,
  ScissorOutlined,
  StepBackwardOutlined,
  StepForwardOutlined,
  StopOutlined,
  VideoCameraOutlined,
} from "@ant-design/icons";
import {
  Button,
  Card,
  Checkbox,
  Segmented,
  Select,
  Slider,
  Space,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  atomicSkillsApi,
  type AtomicSkill,
  type CompositeSkill,
} from "../../services/atomicSkills";
import { formatPlaybackClock } from "../../services/media";
import {
  TRACK_LANE_DEFS,
  validateTrackOverlap,
  type TrackKey,
  type TrackSegmentItem,
} from "../../services/multiTrackTimeline";
import MultiTrackTimelineEditor from "./MultiTrackTimelineEditor";

export interface StudioEpisodeItem {
  episode_id: string;
  code?: string | null;
  duration_ms?: number | null;
}

type ViewLayout = "1x1" | "1x2" | "3-view" | "2x2";
type MarkerLevel = "L2" | "L3";

interface CameraSpec {
  id: string;
  label: string;
  accent: string;
  phaseOffset: number;
}

const CAMERAS: readonly CameraSpec[] = [
  { id: "cam_head", label: "主视角 / 顶视 (cam_head)", accent: "#38bdf8", phaseOffset: 0 },
  { id: "cam_wrist_left", label: "左腕相机 (cam_wrist_left)", accent: "#34d399", phaseOffset: 1.4 },
  { id: "cam_wrist_right", label: "右腕相机 (cam_wrist_right)", accent: "#a78bfa", phaseOffset: 2.8 },
  { id: "cam_third_person", label: "第三视角全局 (cam_third_person)", accent: "#fbbf24", phaseOffset: 4.1 },
];

const SUCCESS_ACTIONS = [
  "抓取成功",
  "放置成功",
  "对准到位",
  "开合/铰接完成",
  "插接/装配到位",
  "倾倒/注水完成",
  "展平/折叠完成",
  "双臂交接成功",
  "异常恢复成功",
  "终态验收达标",
];

const FAILURE_REASONS = [
  "抓空 / 未闭合",
  "物体滑移掉落",
  "碰撞超力矩",
  "装配卡滞",
  "视觉严重遮挡",
  "末端姿态偏移",
  "放置歪斜/翻倒",
  "双臂协同失步",
];

const DEFAULT_VISIBLE_TRACKS: TrackKey[] = ["L1", "L2", "L3"];
const DEFAULT_FPS = 30;
const DEFAULT_DURATION = 12;

function storageKey(projectId: string, assignmentId: string, episodeId: string): string {
  return `ddp.workbench.multitrack.v3:${projectId}:${assignmentId}:${episodeId}`;
}

function loadSegments(key: string): TrackSegmentItem[] {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as TrackSegmentItem[]) : [];
  } catch {
    return [];
  }
}

function saveSegments(key: string, items: TrackSegmentItem[]): void {
  try {
    localStorage.setItem(key, JSON.stringify(items));
  } catch {
    // 忽略配额异常
  }
}

function CameraCanvasViewport({
  camera,
  playheadSeconds,
  durationSeconds,
  fps,
  activeStatusSeg,
}: {
  camera: CameraSpec;
  playheadSeconds: number;
  durationSeconds: number;
  fps: number;
  activeStatusSeg: TrackSegmentItem | null;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const frameIndex = Math.round(playheadSeconds * fps);
  const isSuccess = activeStatusSeg?.track === "l2_success" || activeStatusSeg?.track === "l3_success";
  const isFailure = activeStatusSeg?.track === "l2_failure" || activeStatusSeg?.track === "l3_failure";

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = canvas.width;
    const h = canvas.height;
    const t = playheadSeconds + camera.phaseOffset;
    const progress = durationSeconds > 0 ? playheadSeconds / durationSeconds : 0;

    ctx.fillStyle = "#0b1120";
    ctx.fillRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = 1;
    for (let x = 0; x <= w; x += 32) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = 0; y <= h; y += 28) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    const cx = w * 0.5 + Math.sin(t * 1.4) * (w * 0.22);
    const cy = h * 0.52 + Math.cos(t * 1.1) * (h * 0.2);

    ctx.strokeStyle = camera.accent;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(w * 0.12, h * 0.85);
    ctx.quadraticCurveTo(w * 0.36, h * 0.32, cx, cy);
    ctx.stroke();

    ctx.strokeStyle = isFailure ? "#ef4444" : isSuccess ? "#22c55e" : camera.accent;
    ctx.lineWidth = 2;
    ctx.strokeRect(cx - 18, cy - 14, 36, 28);

    ctx.beginPath();
    ctx.moveTo(cx - 8, cy);
    ctx.lineTo(cx + 8, cy);
    ctx.moveTo(cx, cy - 8);
    ctx.lineTo(cx, cy + 8);
    ctx.stroke();

    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.fillRect(10, h - 10, w - 20, 4);
    ctx.fillStyle = camera.accent;
    ctx.fillRect(10, h - 10, (w - 20) * Math.min(Math.max(progress, 0), 1), 4);
  }, [camera, playheadSeconds, durationSeconds, isSuccess, isFailure]);

  return (
    <div
      style={{
        position: "relative",
        borderRadius: 8,
        overflow: "hidden",
        border: isSuccess
          ? "2px solid #22c55e"
          : isFailure
            ? "2px solid #ef4444"
            : "1px solid #1e293b",
        background: "#0b1120",
      }}
    >
      <canvas
        ref={canvasRef}
        width={420}
        height={210}
        style={{ width: "100%", height: "100%", display: "block", minHeight: 165 }}
      />
      <div
        style={{
          position: "absolute",
          top: 8,
          left: 8,
          display: "flex",
          gap: 6,
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <Tag color="geekblue" style={{ margin: 0, fontSize: 11 }}>
          {camera.label}
        </Tag>
        {activeStatusSeg && (
          <Tag color={isSuccess ? "success" : "error"} style={{ margin: 0, fontSize: 11 }}>
            {activeStatusSeg.label}
          </Tag>
        )}
      </div>
      <div
        style={{
          position: "absolute",
          top: 8,
          right: 8,
          background: "rgba(15, 23, 42, 0.78)",
          color: "#e2e8f0",
          padding: "2px 8px",
          borderRadius: 4,
          fontSize: 11,
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        }}
      >
        F{String(frameIndex).padStart(4, "0")} · {formatPlaybackClock(playheadSeconds)}
      </div>
    </div>
  );
}

interface Props {
  projectId: string;
  assignmentId: string;
  episodes: readonly StudioEpisodeItem[];
}

export default function EpisodeMultiviewAnnotationStudio({
  projectId,
  assignmentId,
  episodes,
}: Props) {
  const [selectedEpisodeId, setSelectedEpisodeId] = useState<string>(
    episodes[0]?.episode_id ?? "default-episode",
  );
  const [layout, setLayout] = useState<ViewLayout>("2x2");
  const [playing, setPlaying] = useState(false);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [playheadSeconds, setPlayheadSeconds] = useState<number>(0);

  const [markerLevel, setMarkerLevel] = useState<MarkerLevel>("L3");
  const [successAction, setSuccessAction] = useState<string>(
    SUCCESS_ACTIONS[0] ?? "抓取成功",
  );
  const [failureReason, setFailureReason] = useState<string>(
    FAILURE_REASONS[0] ?? "抓空 / 未闭合",
  );
  const [visibleTracks, setVisibleTracks] = useState<TrackKey[]>(DEFAULT_VISIBLE_TRACKS);
  const [atomicSkills, setAtomicSkills] = useState<AtomicSkill[]>([]);
  const [compositeSkills, setCompositeSkills] = useState<CompositeSkill[]>([]);

  useEffect(() => {
    const first = episodes[0];
    if (first && !episodes.some((e) => e.episode_id === selectedEpisodeId)) {
      setSelectedEpisodeId(first.episode_id);
    }
  }, [episodes, selectedEpisodeId]);

  useEffect(() => {
    atomicSkillsApi
      .listSkills(projectId, { enabled: true })
      .then((res) => setAtomicSkills(res.items))
      .catch(() => setAtomicSkills([]));
    atomicSkillsApi
      .listCompositeSkills(projectId, { enabled: true })
      .then((res) => setCompositeSkills(res.items))
      .catch(() => setCompositeSkills([]));
  }, [projectId]);

  const currentEpisode = useMemo(
    () => episodes.find((e) => e.episode_id === selectedEpisodeId) ?? null,
    [episodes, selectedEpisodeId],
  );

  const durationSeconds = useMemo(() => {
    if (currentEpisode && currentEpisode.duration_ms && currentEpisode.duration_ms > 0) {
      return Math.max(2, Number((currentEpisode.duration_ms / 1000).toFixed(2)));
    }
    return DEFAULT_DURATION;
  }, [currentEpisode]);

  const fps = DEFAULT_FPS;
  const totalFrames = Math.max(1, Math.round(durationSeconds * fps));
  const currentFrame = Math.min(totalFrames, Math.round(playheadSeconds * fps));

  const stateKey = storageKey(projectId, assignmentId, selectedEpisodeId);
  const [segments, setSegments] = useState<TrackSegmentItem[]>(() => loadSegments(stateKey));

  useEffect(() => {
    setSegments(loadSegments(stateKey));
    setPlayheadSeconds(0);
    setPlaying(false);
  }, [stateKey]);

  const updateSegments = useCallback(
    (updater: (prev: TrackSegmentItem[]) => TrackSegmentItem[]) => {
      setSegments((prev) => {
        const next = updater(prev);
        saveSegments(stateKey, next);
        return next;
      });
    },
    [stateKey],
  );

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let rafId = 0;
    const tick = (now: number) => {
      const dt = ((now - last) / 1000) * playbackRate;
      last = now;
      setPlayheadSeconds((prev) => {
        const next = prev + dt;
        if (next >= durationSeconds) {
          setPlaying(false);
          return durationSeconds;
        }
        return next;
      });
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [playing, playbackRate, durationSeconds]);

  const stepFrame = useCallback(
    (delta: number) => {
      setPlaying(false);
      setPlayheadSeconds((prev) => Math.min(Math.max(0, prev + delta / fps), durationSeconds));
    },
    [fps, durationSeconds],
  );

  const togglePlay = useCallback(() => {
    setPlaying((p) => {
      if (!p && playheadSeconds >= durationSeconds) setPlayheadSeconds(0);
      return !p;
    });
  }, [playheadSeconds, durationSeconds]);

  const markFrame = useCallback(
    (kind: "success" | "failure") => {
      const track: TrackKey =
        markerLevel === "L2"
          ? kind === "success"
            ? "l2_success"
            : "l2_failure"
          : kind === "success"
            ? "l3_success"
            : "l3_failure";
      const half = Math.max(0.25, Number((durationSeconds * 0.025).toFixed(2)));
      const startSec = Number(Math.max(0, playheadSeconds - half).toFixed(2));
      const endSec = Number(Math.min(durationSeconds, playheadSeconds + half).toFixed(2));

      const err = validateTrackOverlap(track, startSec, endSec, segments);
      if (err) {
        message.error(err);
        return;
      }
      const frame = Math.round(playheadSeconds * fps);
      const label =
        kind === "success"
          ? `✓ ${markerLevel} 成功 F${frame} · ${successAction}`
          : `✕ ${markerLevel} 失败 F${frame} · ${failureReason}`;
      updateSegments((prev) => [
        ...prev,
        {
          id: `${track}-${Date.now()}`,
          track,
          label,
          startSeconds: startSec,
          endSeconds: endSec,
          note: kind === "success" ? successAction : failureReason,
        },
      ]);
      message.success(`已标记 ${label}`);
    },
    [
      markerLevel,
      durationSeconds,
      playheadSeconds,
      segments,
      fps,
      successAction,
      failureReason,
      updateSegments,
    ],
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.code === "Space") {
        event.preventDefault();
        togglePlay();
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        stepFrame(-1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        stepFrame(1);
      } else if (event.key === "s" || event.key === "S") {
        event.preventDefault();
        markFrame("success");
      } else if (event.key === "f" || event.key === "F") {
        event.preventDefault();
        markFrame("failure");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [togglePlay, stepFrame, markFrame]);

  const visibleCameras = useMemo(() => {
    if (layout === "1x1") return CAMERAS.slice(0, 1);
    if (layout === "1x2") return CAMERAS.slice(0, 2);
    if (layout === "3-view") return CAMERAS.slice(0, 3);
    return CAMERAS;
  }, [layout]);

  const activeStatusSeg = useMemo(() => {
    return (
      segments.find(
        (s) =>
          (s.track === "l2_success" ||
            s.track === "l2_failure" ||
            s.track === "l3_success" ||
            s.track === "l3_failure") &&
          playheadSeconds >= s.startSeconds &&
          playheadSeconds <= s.endSeconds,
      ) ?? null
    );
  }, [segments, playheadSeconds]);

  const l2Ok = segments.filter((s) => s.track === "l2_success").length;
  const l2Fail = segments.filter((s) => s.track === "l2_failure").length;
  const l3Ok = segments.filter((s) => s.track === "l3_success").length;
  const l3Fail = segments.filter((s) => s.track === "l3_failure").length;

  return (
    <Card
      size="small"
      style={{ marginTop: 16, marginBottom: 16 }}
      title={
        <Space wrap>
          <VideoCameraOutlined />
          <span>Episode 多视角视频播放器与 L1/L2/L3 多轨道标注工作区</span>
          <Tag color="blue">{fps} fps</Tag>
          <Tag color="green">L2 成/败: {l2Ok}/{l2Fail}</Tag>
          <Tag color="purple">L3 成/败: {l3Ok}/{l3Fail}</Tag>
        </Space>
      }
      extra={
        <Space wrap>
          {episodes.length > 0 && (
            <Select
              size="small"
              style={{ width: 220 }}
              value={selectedEpisodeId}
              onChange={setSelectedEpisodeId}
              options={episodes.map((ep) => ({
                value: ep.episode_id,
                label: ep.code || ep.episode_id.slice(0, 8),
              }))}
            />
          )}
          <Segmented
            size="small"
            value={layout}
            onChange={(val) => setLayout(val as ViewLayout)}
            options={[
              { label: "单视图", value: "1x1" },
              { label: "双视图", value: "1x2" },
              { label: "三视图 (1+2)", value: "3-view" },
              { label: "四视图 (2×2)", value: "2x2" },
            ]}
          />
        </Space>
      }
    >
      {/* 1. 多视角画布（点击随时启停） */}
      <div
        onClick={togglePlay}
        style={{
          cursor: "pointer",
          display: "grid",
          gap: 10,
          gridTemplateColumns: layout === "1x1" ? "1fr" : "1fr 1fr",
        }}
      >
        {visibleCameras.map((cam, idx) => (
          <div
            key={cam.id}
            style={layout === "3-view" && idx === 0 ? { gridColumn: "1 / span 2" } : undefined}
          >
            <CameraCanvasViewport
              camera={cam}
              playheadSeconds={playheadSeconds}
              durationSeconds={durationSeconds}
              fps={fps}
              activeStatusSeg={activeStatusSeg}
            />
          </div>
        ))}
      </div>

      {/* 2. 实时 Scrubbing 播放进度拖动条 */}
      <div style={{ marginTop: 10, padding: "4px 12px 2px", background: "#0f172a", borderRadius: 6 }}>
        <Slider
          min={0}
          max={durationSeconds}
          step={Number((1 / fps).toFixed(4))}
          value={playheadSeconds}
          tooltip={{
            formatter: (v) =>
              v === undefined ? "" : `F${Math.round(v * fps)} · ${formatPlaybackClock(v)}`,
          }}
          onChange={(val) => {
            setPlaying(false);
            setPlayheadSeconds(val);
          }}
          style={{ margin: "6px 0" }}
        />
      </div>

      {/* 3. 播控与打点工具栏 */}
      <Space
        wrap
        style={{
          width: "100%",
          justifyContent: "space-between",
          marginTop: 10,
          padding: "8px 12px",
          background: "#f8fafc",
          borderRadius: 8,
          border: "1px solid #e2e8f0",
        }}
      >
        <Space wrap>
          <Button
            type="primary"
            size="small"
            icon={playing ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
            onClick={togglePlay}
          >
            {playing ? "暂停 (Space)" : "播放 (Space)"}
          </Button>
          <Button
            size="small"
            icon={<StopOutlined />}
            onClick={() => {
              setPlaying(false);
              setPlayheadSeconds(0);
            }}
          >
            停止
          </Button>
          <Tooltip title="上一帧 (←)">
            <Button size="small" icon={<StepBackwardOutlined />} onClick={() => stepFrame(-1)} />
          </Tooltip>
          <Tooltip title="下一帧 (→)">
            <Button size="small" icon={<StepForwardOutlined />} onClick={() => stepFrame(1)} />
          </Tooltip>
          <Select
            size="small"
            style={{ width: 78 }}
            value={playbackRate}
            onChange={setPlaybackRate}
            options={[
              { value: 0.25, label: "0.25x" },
              { value: 0.5, label: "0.5x" },
              { value: 1, label: "1.0x" },
              { value: 2, label: "2.0x" },
            ]}
          />
          <Typography.Text code>
            帧 {currentFrame}/{totalFrames} · {formatPlaybackClock(playheadSeconds)} /{" "}
            {formatPlaybackClock(durationSeconds)}
          </Typography.Text>
        </Space>

        <Space wrap>
          <Button
            size="small"
            icon={<ScissorOutlined />}
            onClick={() => {
              const t = Number(playheadSeconds.toFixed(2));
              const target = segments.find(
                (s) => t > s.startSeconds + 0.15 && t < s.endSeconds - 0.15,
              );
              if (!target) {
                message.info("请先将播放头移至某个已标注片段内部再点击切分");
                return;
              }
              updateSegments((prev) =>
                prev.flatMap((s) =>
                  s.id !== target.id
                    ? [s]
                    : [
                        { ...s, id: `${s.id}-a`, endSeconds: t },
                        { ...s, id: `${s.id}-b`, startSeconds: t },
                      ],
                ),
              );
              message.success(`已在 ${formatPlaybackClock(t)} 将「${target.label}」切分为两段`);
            }}
          >
            当前帧切分
          </Button>
          <Select
            size="small"
            style={{ width: 102 }}
            value={markerLevel}
            onChange={(v) => setMarkerLevel(v as MarkerLevel)}
            options={[
              { value: "L2", label: "归属: L2层" },
              { value: "L3", label: "归属: L3层" },
            ]}
          />
          <Select
            size="small"
            style={{ width: 130 }}
            value={successAction}
            onChange={setSuccessAction}
            options={SUCCESS_ACTIONS.map((a) => ({ value: a, label: a }))}
          />
          <Button
            size="small"
            style={{ background: "#16a34a", borderColor: "#16a34a", color: "#fff" }}
            icon={<CheckCircleOutlined />}
            onClick={() => markFrame("success")}
          >
            标记 {markerLevel} 成功帧
          </Button>
          <Select
            size="small"
            style={{ width: 130 }}
            value={failureReason}
            onChange={setFailureReason}
            options={FAILURE_REASONS.map((r) => ({ value: r, label: r }))}
          />
          <Button
            size="small"
            danger
            type="primary"
            icon={<CloseCircleOutlined />}
            onClick={() => markFrame("failure")}
          >
            标记 {markerLevel} 失败帧
          </Button>
          {segments.length > 0 && (
            <Button
              size="small"
              icon={<DeleteOutlined />}
              onClick={() => updateSegments(() => [])}
            >
              清空轨道
            </Button>
          )}
        </Space>
      </Space>

      {/* 4. 轨道显示勾选栏（L2/L3 成败帧轨道默认隐藏，可随时勾选） */}
      <div
        style={{
          marginTop: 12,
          marginBottom: 10,
          padding: "6px 10px",
          background: "#f8fafc",
          borderRadius: 6,
          border: "1px dashed #cbd5e1",
        }}
      >
        <Space wrap size={8}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            轨道显示勾选（L2/L3 成功/失败帧轨道默认隐藏，勾选即展开）：
          </Typography.Text>
          <Checkbox.Group
            value={visibleTracks}
            onChange={(vals) => setVisibleTracks(vals as TrackKey[])}
            options={TRACK_LANE_DEFS.map((l) => ({ label: l.label, value: l.key }))}
          />
        </Space>
      </div>

      {/* 5. 全独立可视化多轨道拖拽标注时间轴 */}
      <MultiTrackTimelineEditor
        durationSeconds={durationSeconds}
        fps={fps}
        playheadSeconds={playheadSeconds}
        visibleTracks={visibleTracks}
        segments={segments}
        atomicSkills={atomicSkills}
        compositeSkills={compositeSkills}
        onSeek={(sec) => {
          setPlaying(false);
          setPlayheadSeconds(sec);
        }}
        onAddSegment={(item) => updateSegments((prev) => [...prev, item])}
        onUpdateSegment={(item) =>
          updateSegments((prev) => prev.map((s) => (s.id === item.id ? item : s)))
        }
        onDeleteSegment={(id) => updateSegments((prev) => prev.filter((s) => s.id !== id))}
      />
    </Card>
  );
}
