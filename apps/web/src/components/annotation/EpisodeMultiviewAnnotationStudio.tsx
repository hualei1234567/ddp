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
  Input,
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

import { atomicSkillsApi, type AnnotationAtomicAction } from "../../services/atomicSkills";
import { formatPlaybackClock } from "../../services/media";
import AnnotationTimeline, { type TimelineSegment } from "./AnnotationTimeline";

export interface StudioEpisodeItem {
  episode_id: string;
  code?: string | null;
  duration_ms?: number | null;
}

type ViewLayout = "1x1" | "1x2" | "3-view" | "2x2";
type AnnotationLevel = "L1" | "L2" | "L3";
type MarkerLevel = "L2" | "L3";
type TrackKey =
  | "L1"
  | "L2"
  | "L3"
  | "l2_success"
  | "l2_failure"
  | "l3_success"
  | "l3_failure";

interface FrameMarker {
  id: string;
  level: MarkerLevel;
  kind: "success" | "failure";
  frameIndex: number;
  seconds: number;
  reason?: string;
}

interface CustomSegment {
  id: string;
  label: string;
  level: AnnotationLevel;
  startSeconds: number;
  endSeconds: number;
}

interface StudioState {
  markers: FrameMarker[];
  segments: CustomSegment[];
}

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

const FAILURE_REASONS = [
  "抓空 / 未闭合",
  "物体滑移掉落",
  "碰撞超力矩",
  "装配卡滞",
  "视觉严重遮挡",
  "末端姿态偏移",
];

const ALL_LANES: readonly { key: TrackKey; label: string; defaultVisible: boolean }[] = [
  { key: "L1", label: "L1 任务层", defaultVisible: true },
  { key: "L2", label: "L2 组合技能层", defaultVisible: true },
  { key: "L3", label: "L3 原子技能层", defaultVisible: true },
  { key: "l2_success", label: "L2 成功帧轨道", defaultVisible: false },
  { key: "l2_failure", label: "L2 失败帧轨道", defaultVisible: false },
  { key: "l3_success", label: "L3 成功帧轨道", defaultVisible: false },
  { key: "l3_failure", label: "L3 失败帧轨道", defaultVisible: false },
];

const DEFAULT_FPS = 30;
const DEFAULT_DURATION = 12;

function storageKey(projectId: string, assignmentId: string, episodeId: string): string {
  return `ddp.workbench.studio.v2:${projectId}:${assignmentId}:${episodeId}`;
}

function loadStudioState(key: string): StudioState {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return { markers: [], segments: [] };
    const parsed = JSON.parse(raw) as Partial<StudioState>;
    return {
      markers: Array.isArray(parsed.markers) ? parsed.markers : [],
      segments: Array.isArray(parsed.segments) ? parsed.segments : [],
    };
  } catch {
    return { markers: [], segments: [] };
  }
}

function saveStudioState(key: string, state: StudioState): void {
  try {
    localStorage.setItem(key, JSON.stringify(state));
  } catch {
    // 忽略配额异常
  }
}

function CameraCanvasViewport({
  camera,
  playheadSeconds,
  durationSeconds,
  fps,
  activeMarker,
}: {
  camera: CameraSpec;
  playheadSeconds: number;
  durationSeconds: number;
  fps: number;
  activeMarker: FrameMarker | null;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const frameIndex = Math.round(playheadSeconds * fps);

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

    ctx.strokeStyle =
      activeMarker?.kind === "failure"
        ? "#ef4444"
        : activeMarker?.kind === "success"
          ? "#22c55e"
          : camera.accent;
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
  }, [camera, playheadSeconds, durationSeconds, activeMarker]);

  return (
    <div
      style={{
        position: "relative",
        borderRadius: 8,
        overflow: "hidden",
        border:
          activeMarker?.kind === "success"
            ? "2px solid #22c55e"
            : activeMarker?.kind === "failure"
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
        {activeMarker && (
          <Tag
            color={activeMarker.kind === "success" ? "success" : "error"}
            style={{ margin: 0, fontSize: 11 }}
          >
            [{activeMarker.level}]{" "}
            {activeMarker.kind === "success"
              ? `✓ 成功帧 #${activeMarker.frameIndex}`
              : `✕ 失败帧 #${activeMarker.frameIndex}${activeMarker.reason ? ` · ${activeMarker.reason}` : ""}`}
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

  // L1 / L2 / L3 标注层级与 L2/L3 成功失败帧打点状态
  const [activeLevel, setActiveLevel] = useState<AnnotationLevel>("L3");
  const [markerLevel, setMarkerLevel] = useState<MarkerLevel>("L3");
  const [segmentLabel, setSegmentLabel] = useState<string>("抓取与搬运片段");
  const [failureReason, setFailureReason] = useState<string>(
    FAILURE_REASONS[0] ?? "抓空 / 未闭合",
  );

  // 默认仅展示 L1/L2/L3 主轨道；L2/L3 成功帧与失败帧轨道默认隐藏，可随时勾选展示
  const [visibleTracks, setVisibleTracks] = useState<TrackKey[]>(
    ALL_LANES.filter((l) => l.defaultVisible).map((l) => l.key),
  );
  const [bindings, setBindings] = useState<AnnotationAtomicAction[]>([]);

  useEffect(() => {
    const first = episodes[0];
    if (first && !episodes.some((e) => e.episode_id === selectedEpisodeId)) {
      setSelectedEpisodeId(first.episode_id);
    }
  }, [episodes, selectedEpisodeId]);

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
  const [studio, setStudio] = useState<StudioState>(() => loadStudioState(stateKey));

  useEffect(() => {
    setStudio(loadStudioState(stateKey));
    setPlayheadSeconds(0);
    setPlaying(false);
  }, [stateKey]);

  const updateStudio = useCallback(
    (updater: (prev: StudioState) => StudioState) => {
      setStudio((prev) => {
        const next = updater(prev);
        saveStudioState(stateKey, next);
        return next;
      });
    },
    [stateKey],
  );

  useEffect(() => {
    atomicSkillsApi
      .listBindings(projectId, assignmentId, "ASSIGNMENT")
      .then((res) => setBindings(res.items))
      .catch(() => setBindings([]));
  }, [projectId, assignmentId]);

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

  const markFrame = useCallback(
    (kind: "success" | "failure") => {
      const sec = Number(playheadSeconds.toFixed(3));
      const frame = Math.round(sec * fps);
      const marker: FrameMarker = {
        id: `${markerLevel}-${kind}-${Date.now()}`,
        level: markerLevel,
        kind,
        frameIndex: frame,
        seconds: sec,
        reason: kind === "failure" ? failureReason : undefined,
      };
      updateStudio((prev) => ({
        ...prev,
        markers: [...prev.markers, marker].sort((a, b) => a.seconds - b.seconds),
      }));
      message.success(
        kind === "success"
          ? `已标记 [${markerLevel}] 成功帧 F${frame} (${formatPlaybackClock(sec)})`
          : `已标记 [${markerLevel}] 失败帧 F${frame}：${failureReason}`,
      );
    },
    [playheadSeconds, fps, markerLevel, failureReason, updateStudio],
  );

  const stepFrame = useCallback(
    (delta: number) => {
      setPlaying(false);
      setPlayheadSeconds((prev) => {
        const next = prev + delta / fps;
        return Math.min(Math.max(0, next), durationSeconds);
      });
    },
    [fps, durationSeconds],
  );

  const togglePlay = useCallback(() => {
    setPlaying((p) => {
      if (!p && playheadSeconds >= durationSeconds) {
        setPlayheadSeconds(0);
      }
      return !p;
    });
  }, [playheadSeconds, durationSeconds]);

  // 键盘快捷键：Space 播放/暂停，←/→ 逐帧步进，S 成功帧，F 失败帧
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

  const activeMarker = useMemo(() => {
    return (
      studio.markers.find((m) => Math.abs(m.seconds - playheadSeconds) <= 0.15) ?? null
    );
  }, [studio.markers, playheadSeconds]);

  const visibleSet = useMemo(() => new Set<TrackKey>(visibleTracks), [visibleTracks]);

  const timelineLanes = useMemo(
    () => ALL_LANES.filter((l) => visibleSet.has(l.key)).map(({ key, label }) => ({ key, label })),
    [visibleSet],
  );

  const timelineSegments = useMemo<TimelineSegment[]>(() => {
    const segs: TimelineSegment[] = [];
    if (visibleSet.has("L3")) {
      const span = durationSeconds / Math.max(bindings.length, 1);
      bindings.forEach((b, idx) => {
        segs.push({
          key: `bind-${b.binding_id}`,
          label: `[L3] ${b.action_id} (${b.fps_interval.label})`,
          startSeconds: Number((idx * span).toFixed(2)),
          endSeconds: Number(Math.min(durationSeconds, (idx + 1) * span).toFixed(2)),
          tone: "primary",
          track: "L3",
        });
      });
    }
    studio.segments.forEach((s) => {
      if (!visibleSet.has(s.level)) return;
      segs.push({
        key: s.id,
        segmentId: s.id,
        label: `[${s.level}] ${s.label}`,
        startSeconds: s.startSeconds,
        endSeconds: s.endSeconds,
        tone: s.level === "L1" ? "warning" : s.level === "L2" ? "primary" : "success",
        track: s.level,
      });
    });
    studio.markers.forEach((m) => {
      const trackKey: TrackKey =
        m.level === "L2"
          ? m.kind === "success"
            ? "l2_success"
            : "l2_failure"
          : m.kind === "success"
            ? "l3_success"
            : "l3_failure";
      if (!visibleSet.has(trackKey)) return;
      const half = Math.max(0.35, durationSeconds * 0.03);
      segs.push({
        key: m.id,
        segmentId: m.id,
        label:
          m.kind === "success"
            ? `✓ ${m.level} 成功 F${m.frameIndex}`
            : `✕ ${m.level} 失败 F${m.frameIndex}${m.reason ? ` · ${m.reason}` : ""}`,
        startSeconds: Math.max(0, m.seconds - half),
        endSeconds: Math.min(durationSeconds, m.seconds + half),
        tone: m.kind === "success" ? "success" : "warning",
        track: trackKey,
      });
    });
    return segs;
  }, [bindings, studio.segments, studio.markers, durationSeconds, visibleSet]);

  const l2Ok = studio.markers.filter((m) => m.level === "L2" && m.kind === "success").length;
  const l2Fail = studio.markers.filter((m) => m.level === "L2" && m.kind === "failure").length;
  const l3Ok = studio.markers.filter((m) => m.level === "L3" && m.kind === "success").length;
  const l3Fail = studio.markers.filter((m) => m.level === "L3" && m.kind === "failure").length;

  return (
    <Card
      size="small"
      style={{ marginTop: 16, marginBottom: 16 }}
      title={
        <Space wrap>
          <VideoCameraOutlined />
          <span>Episode 多视角视频播放器与 L1/L2/L3 分层时间轴工作区</span>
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
      {/* 1. 多视角同步视图画布（点击画面可随时切换播放/暂停） */}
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
              activeMarker={activeMarker}
            />
          </div>
        ))}
      </div>

      {/* 1.5 实时 Scrubbing 视频进度拖动条（拖动时画面零延迟实时跟随） */}
      <div
        style={{
          marginTop: 10,
          padding: "4px 12px 2px",
          background: "#0f172a",
          borderRadius: 6,
        }}
      >
        <Slider
          min={0}
          max={durationSeconds}
          step={Number((1 / fps).toFixed(4))}
          value={playheadSeconds}
          tooltip={{
            formatter: (v) =>
              v === undefined
                ? ""
                : `F${Math.round(v * fps)} · ${formatPlaybackClock(v)}`,
          }}
          onChange={(val) => {
            setPlaying(false);
            setPlayheadSeconds(val);
          }}
          style={{ margin: "6px 0" }}
        />
      </div>

      {/* 2. 播控与 L2/L3 成功帧/失败帧打点工具栏 */}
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
          <Tooltip title="停止并回到第 0 帧">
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
          </Tooltip>
          <Tooltip title="上一帧">
            <Button size="small" icon={<StepBackwardOutlined />} onClick={() => stepFrame(-1)} />
          </Tooltip>
          <Tooltip title="下一帧">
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
              const target = studio.segments.find(
                (s) => t > s.startSeconds + 0.15 && t < s.endSeconds - 0.15,
              );
              if (!target) {
                message.info("请先将播放头移至某个已框选片段内部，再点击切分");
                return;
              }
              updateStudio((prev) => ({
                ...prev,
                segments: prev.segments.flatMap((s) =>
                  s.id !== target.id
                    ? [s]
                    : [
                        { ...s, id: `${s.id}-a`, endSeconds: t },
                        { ...s, id: `${s.id}-b`, startSeconds: t },
                      ],
                ),
              }));
              message.success(`已在 ${formatPlaybackClock(t)} 将 [${target.level}] 片段切分为两段`);
            }}
          >
            当前帧切分
          </Button>
          <Select
            size="small"
            style={{ width: 105 }}
            value={markerLevel}
            onChange={(v) => setMarkerLevel(v as MarkerLevel)}
            options={[
              { value: "L2", label: "归属: L2层" },
              { value: "L3", label: "归属: L3层" },
            ]}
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
            style={{ width: 132 }}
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
        </Space>
      </Space>

      {/* 3. 已打点关键帧快捷跳转条 */}
      {studio.markers.length > 0 && (
        <Space wrap style={{ marginTop: 10 }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            已打点关键帧（点击跳帧）：
          </Typography.Text>
          {studio.markers.map((m) => (
            <Tag
              key={m.id}
              color={m.kind === "success" ? "success" : "error"}
              style={{ cursor: "pointer" }}
              onClick={() => {
                setPlaying(false);
                setPlayheadSeconds(m.seconds);
              }}
              closable
              onClose={(e) => {
                e.preventDefault();
                updateStudio((prev) => ({
                  ...prev,
                  markers: prev.markers.filter((x) => x.id !== m.id),
                }));
              }}
            >
              [{m.level}] {m.kind === "success" ? "✓ 成功" : "✕ 失败"} F{m.frameIndex} (
              {formatPlaybackClock(m.seconds)}){m.reason ? ` · ${m.reason}` : ""}
            </Tag>
          ))}
        </Space>
      )}

      {/* 4. L1/L2/L3 区间标注控制栏 + 轨道显隐勾选栏 */}
      <div style={{ marginTop: 14 }}>
        <Space
          wrap
          style={{
            marginBottom: 8,
            width: "100%",
            justifyContent: "space-between",
          }}
        >
          <Space wrap size={6}>
            <Typography.Text strong>鼠标拖拽框选标注区间 →</Typography.Text>
            <Segmented
              size="small"
              value={activeLevel}
              onChange={(val) => {
                const lv = val as AnnotationLevel;
                setActiveLevel(lv);
                if (lv === "L2" || lv === "L3") setMarkerLevel(lv);
              }}
              options={[
                { label: "L1 任务层", value: "L1" },
                { label: "L2 组合层", value: "L2" },
                { label: "L3 原子层", value: "L3" },
              ]}
            />
            <Input
              size="small"
              style={{ width: 190 }}
              value={segmentLabel}
              onChange={(e) => setSegmentLabel(e.target.value)}
              placeholder="输入当前框选片段标签名"
            />
            {studio.segments.length > 0 && (
              <Button
                size="small"
                icon={<DeleteOutlined />}
                onClick={() => updateStudio((prev) => ({ ...prev, segments: [] }))}
              >
                清空区间
              </Button>
            )}
          </Space>
        </Space>

        <div
          style={{
            marginBottom: 8,
            padding: "6px 10px",
            background: "#f8fafc",
            borderRadius: 6,
            border: "1px dashed #cbd5e1",
          }}
        >
          <Space wrap size={8}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              轨道显示勾选（L2/L3 成败帧轨道默认隐藏）：
            </Typography.Text>
            <Checkbox.Group
              value={visibleTracks}
              onChange={(vals) => setVisibleTracks(vals as TrackKey[])}
              options={ALL_LANES.map((l) => ({ label: l.label, value: l.key }))}
            />
          </Space>
        </div>

        <AnnotationTimeline
          durationSeconds={durationSeconds}
          playheadSeconds={playheadSeconds}
          segments={timelineSegments}
          lanes={timelineLanes}
          onSeek={(sec) => {
            setPlaying(false);
            setPlayheadSeconds(sec);
          }}
          onSelectRange={(start, end) => {
            if (end - start < 0.1) return;
            const label = segmentLabel.trim() || `${activeLevel} 标注片段`;
            const seg: CustomSegment = {
              id: `seg-${activeLevel}-${Date.now()}`,
              label,
              level: activeLevel,
              startSeconds: Number(start.toFixed(2)),
              endSeconds: Number(end.toFixed(2)),
            };
            updateStudio((prev) => ({ ...prev, segments: [...prev.segments, seg] }));
            message.success(
              `已在「${activeLevel}」轨道标注区间「${label}」(${formatPlaybackClock(start)} ~ ${formatPlaybackClock(end)})`,
            );
          }}
          onSegmentResize={(segmentId, start, end) => {
            updateStudio((prev) => ({
              ...prev,
              segments: prev.segments.map((s) =>
                s.id === segmentId
                  ? { ...s, startSeconds: Number(start.toFixed(2)), endSeconds: Number(end.toFixed(2)) }
                  : s,
              ),
            }));
          }}
          onSegmentDelete={(segmentId) => {
            updateStudio((prev) => ({
              ...prev,
              segments: prev.segments.filter((s) => s.id !== segmentId),
              markers: prev.markers.filter((m) => m.id !== segmentId),
            }));
          }}
        />
      </div>
    </Card>
  );
}
