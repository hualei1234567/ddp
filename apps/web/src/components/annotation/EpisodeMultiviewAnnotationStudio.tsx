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
  Collapse,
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
import {
  episodeMediaStreamsApi,
  type EpisodeCameraStreams,
} from "../../services/episodeMediaStreams";
import { formatPlaybackClock } from "../../services/media";
import {
  TRACK_LANE_DEFS,
  parseTrackSegments,
  validateTrackOverlap,
  type TimelineSegmentsByEpisode,
  type TrackKey,
  type TrackSegmentItem,
} from "../../services/multiTrackTimeline";
import MultiTrackTimelineEditor from "./MultiTrackTimelineEditor";
import RealMultiviewVideoGrid from "./RealMultiviewVideoGrid";

export interface StudioEpisodeItem {
  episode_id: string;
  code?: string | null;
  duration_ms?: number | null;
}

type ViewLayout = "1x1" | "1x2" | "3-view" | "2x2";
type MarkerLevel = "L2" | "L3";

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

function storageKey(
  projectId: string,
  assignmentId: string,
  episodeId: string,
): string {
  return `ddp.workbench.multitrack.v3:${projectId}:${assignmentId}:${episodeId}`;
}

function loadLegacySegments(key: string): TrackSegmentItem[] {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return parseTrackSegments(parsed) ?? [];
  } catch {
    return [];
  }
}

interface Props {
  projectId: string;
  assignmentId: string;
  episodes: readonly StudioEpisodeItem[];
  draftReady: boolean;
  segmentsByEpisode: TimelineSegmentsByEpisode;
  onSegmentsChange: (
    episodeId: string,
    segments: readonly TrackSegmentItem[],
  ) => void;
}

export default function EpisodeMultiviewAnnotationStudio({
  projectId,
  assignmentId,
  episodes,
  draftReady,
  segmentsByEpisode,
  onSegmentsChange,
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
  const [visibleTracks, setVisibleTracks] = useState<TrackKey[]>(
    DEFAULT_VISIBLE_TRACKS,
  );
  const [atomicSkills, setAtomicSkills] = useState<AtomicSkill[]>([]);
  const [compositeSkills, setCompositeSkills] = useState<CompositeSkill[]>([]);
  const [media, setMedia] = useState<EpisodeCameraStreams | null>(null);
  const [mediaLoading, setMediaLoading] = useState(false);
  const [mediaError, setMediaError] = useState<string | null>(null);
  const [mediaDurationSeconds, setMediaDurationSeconds] = useState<
    number | null
  >(null);

  useEffect(() => {
    const first = episodes[0];
    if (first && !episodes.some((e) => e.episode_id === selectedEpisodeId)) {
      setSelectedEpisodeId(first.episode_id);
    }
  }, [episodes, selectedEpisodeId]);

  useEffect(() => {
    if (!selectedEpisodeId || selectedEpisodeId === "default-episode") {
      setMedia(null);
      setMediaError(null);
      setMediaLoading(false);
      return;
    }
    const controller = new AbortController();
    setMedia(null);
    setMediaError(null);
    setMediaLoading(true);
    setMediaDurationSeconds(null);
    setPlaying(false);
    episodeMediaStreamsApi
      .getCameraStreams(projectId, selectedEpisodeId, {
        signal: controller.signal,
      })
      .then((result) => {
        if (controller.signal.aborted) return;
        setMedia(result);
        setMediaDurationSeconds(result.duration_seconds);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setMediaError(
          error instanceof Error ? error.message : "真实媒体读取失败",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setMediaLoading(false);
      });
    return () => controller.abort();
  }, [projectId, selectedEpisodeId]);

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
    if (mediaDurationSeconds && mediaDurationSeconds > 0) {
      return Math.max(2, Number(mediaDurationSeconds.toFixed(2)));
    }
    if (
      currentEpisode &&
      currentEpisode.duration_ms &&
      currentEpisode.duration_ms > 0
    ) {
      return Math.max(
        2,
        Number((currentEpisode.duration_ms / 1000).toFixed(2)),
      );
    }
    return DEFAULT_DURATION;
  }, [currentEpisode, mediaDurationSeconds]);

  const fps =
    media?.fps ??
    media?.streams.find((stream) => stream.fps)?.fps ??
    DEFAULT_FPS;
  const totalFrames = Math.max(1, Math.round(durationSeconds * fps));
  const currentFrame = Math.min(totalFrames, Math.round(playheadSeconds * fps));

  const stateKey = storageKey(projectId, assignmentId, selectedEpisodeId);
  const segments = useMemo(
    () => segmentsByEpisode[selectedEpisodeId] ?? [],
    [segmentsByEpisode, selectedEpisodeId],
  );
  const legacyMigrationAttempted = useRef<Set<string>>(new Set());

  useEffect(() => {
    setPlayheadSeconds(0);
    setPlaying(false);
  }, [stateKey]);

  useEffect(() => {
    if (
      !draftReady ||
      selectedEpisodeId === "" ||
      Object.prototype.hasOwnProperty.call(
        segmentsByEpisode,
        selectedEpisodeId,
      ) ||
      legacyMigrationAttempted.current.has(stateKey)
    ) {
      return;
    }
    legacyMigrationAttempted.current.add(stateKey);
    const legacySegments = loadLegacySegments(stateKey);
    if (legacySegments.length > 0) {
      onSegmentsChange(selectedEpisodeId, legacySegments);
    }
    try {
      localStorage.removeItem(stateKey);
    } catch {
      // 一次性迁移清理失败不影响正式草稿已接收的片段。
    }
  }, [
    draftReady,
    onSegmentsChange,
    segmentsByEpisode,
    selectedEpisodeId,
    stateKey,
  ]);

  const updateSegments = useCallback(
    (updater: (prev: readonly TrackSegmentItem[]) => TrackSegmentItem[]) => {
      const next = updater(segments);
      onSegmentsChange(selectedEpisodeId, next);
    },
    [onSegmentsChange, segments, selectedEpisodeId],
  );

  const stepFrame = useCallback(
    (delta: number) => {
      setPlaying(false);
      setPlayheadSeconds((prev) =>
        Math.min(Math.max(0, prev + delta / fps), durationSeconds),
      );
    },
    [fps, durationSeconds],
  );

  const togglePlay = useCallback(() => {
    if (!media || media.streams.length === 0) {
      message.info("当前 Episode 尚未加载真实视频，不能播放示意内容。");
      return;
    }
    setPlaying((p) => {
      if (!p && playheadSeconds >= durationSeconds) setPlayheadSeconds(0);
      return !p;
    });
  }, [durationSeconds, media, playheadSeconds]);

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
      const frame = Math.round(playheadSeconds * fps);
      const halfFrames = Math.max(1, Math.round(durationSeconds * fps * 0.025));
      const startFrame = Math.max(0, frame - halfFrames);
      const endFrame = Math.min(totalFrames, frame + halfFrames);
      const startSec = Number((startFrame / fps).toFixed(4));
      const endSec = Number((endFrame / fps).toFixed(4));

      const err = validateTrackOverlap(
        track,
        startFrame,
        endFrame,
        segments,
        undefined,
        fps,
      );
      if (err) {
        message.error(err);
        return;
      }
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
          startFrame,
          endFrame,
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
      totalFrames,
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
          <Tag color="green">
            L2 成/败: {l2Ok}/{l2Fail}
          </Tag>
          <Tag color="purple">
            L3 成/败: {l3Ok}/{l3Fail}
          </Tag>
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
      <Collapse
        size="small"
        defaultActiveKey={["episode-multiview"]}
        items={[
          {
            key: "episode-multiview",
            label: "Episode 多视角",
            children: (
              <div>
                {/* Hugging Face 真机多视角视频；没有真实视频时明确展示空态。 */}
                {mediaLoading ? (
                  <Typography.Text type="secondary">
                    正在读取真实多视角视频地址…
                  </Typography.Text>
                ) : mediaError ? (
                  <Typography.Text type="danger">
                    真实媒体读取失败：{mediaError}
                  </Typography.Text>
                ) : (
                  <RealMultiviewVideoGrid
                    streams={media?.streams ?? []}
                    layout={layout}
                    playing={playing}
                    playbackRate={playbackRate}
                    playheadSeconds={playheadSeconds}
                    durationSeconds={durationSeconds}
                    onTimeChange={setPlayheadSeconds}
                    onDurationChange={setMediaDurationSeconds}
                    onPlayingChange={setPlaying}
                  />
                )}

                {/* 播放控制与打点 */}
                <div style={{ marginTop: 12 }}>
                  {/* 实时 Scrubbing 播放进度拖动条 */}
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
                        icon={
                          playing ? (
                            <PauseCircleOutlined />
                          ) : (
                            <PlayCircleOutlined />
                          )
                        }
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
                        <Button
                          size="small"
                          icon={<StepBackwardOutlined />}
                          onClick={() => stepFrame(-1)}
                        />
                      </Tooltip>
                      <Tooltip title="下一帧 (→)">
                        <Button
                          size="small"
                          icon={<StepForwardOutlined />}
                          onClick={() => stepFrame(1)}
                        />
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
                        帧 {currentFrame}/{totalFrames} ·{" "}
                        {formatPlaybackClock(playheadSeconds)} /{" "}
                        {formatPlaybackClock(durationSeconds)}
                      </Typography.Text>
                    </Space>

                    <Space wrap>
                      <Button
                        size="small"
                        icon={<ScissorOutlined />}
                        onClick={() => {
                          const splitFrame = Math.round(playheadSeconds * fps);
                          const target = segments.find((s) => {
                            const startFrame =
                              s.startFrame ?? Math.round(s.startSeconds * fps);
                            const endFrame =
                              s.endFrame ?? Math.round(s.endSeconds * fps);
                            return (
                              splitFrame > startFrame && splitFrame < endFrame
                            );
                          });
                          if (!target) {
                            message.info(
                              "请先将播放头移至某个已标注片段内部再点击切分",
                            );
                            return;
                          }
                          const splitSeconds = Number(
                            (splitFrame / fps).toFixed(4),
                          );
                          updateSegments((prev) =>
                            prev.flatMap((s) => {
                              if (s.id !== target.id) return [s];
                              const startFrame =
                                s.startFrame ??
                                Math.round(s.startSeconds * fps);
                              const endFrame =
                                s.endFrame ?? Math.round(s.endSeconds * fps);
                              return [
                                {
                                  ...s,
                                  id: `${s.id}-a`,
                                  endSeconds: splitSeconds,
                                  startFrame,
                                  endFrame: splitFrame,
                                },
                                {
                                  ...s,
                                  id: `${s.id}-b`,
                                  startSeconds: Number(
                                    ((splitFrame + 1) / fps).toFixed(4),
                                  ),
                                  startFrame: splitFrame + 1,
                                  endFrame,
                                },
                              ];
                            }),
                          );
                          message.success(
                            `已在 F${splitFrame} 将「${target.label}」切分为两段，后一段从 F${splitFrame + 1} 开始`,
                          );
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
                        options={SUCCESS_ACTIONS.map((a) => ({
                          value: a,
                          label: a,
                        }))}
                      />
                      <Button
                        size="small"
                        style={{
                          background: "#16a34a",
                          borderColor: "#16a34a",
                          color: "#fff",
                        }}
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
                        options={FAILURE_REASONS.map((r) => ({
                          value: r,
                          label: r,
                        }))}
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
                </div>

                {/* 多轨道时间轴 */}
                <div style={{ marginTop: 12 }}>
                  {/* 轨道显示勾选栏（L2/L3 成败帧轨道默认隐藏，可随时勾选） */}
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
                      <Typography.Text
                        type="secondary"
                        style={{ fontSize: 12 }}
                      >
                        轨道显示勾选（L2/L3
                        成功/失败帧轨道默认隐藏，勾选即展开）：
                      </Typography.Text>
                      <Checkbox.Group
                        value={visibleTracks}
                        onChange={(vals) =>
                          setVisibleTracks(vals as TrackKey[])
                        }
                        options={TRACK_LANE_DEFS.map((l) => ({
                          label: l.label,
                          value: l.key,
                        }))}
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
                    onAddSegment={(item) =>
                      updateSegments((prev) => [...prev, item])
                    }
                    onUpdateSegment={(item) =>
                      updateSegments((prev) =>
                        prev.map((s) => (s.id === item.id ? item : s)),
                      )
                    }
                    onDeleteSegment={(id) =>
                      updateSegments((prev) => prev.filter((s) => s.id !== id))
                    }
                  />
                </div>
              </div>
            ),
          },
        ]}
      />
    </Card>
  );
}
