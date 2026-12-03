import { Alert, Tag, Typography } from "antd";
import { useEffect, useMemo, useRef, useState } from "react";

import { currentApiBase } from "../../services/apiBase";
import type { EpisodeCameraStream } from "../../services/episodeMediaStreams";
import { formatPlaybackClock } from "../../services/media";

interface RealMultiviewVideoGridProps {
  streams: readonly EpisodeCameraStream[];
  layout: "1x1" | "1x2" | "3-view" | "2x2";
  playing: boolean;
  playbackRate: number;
  playheadSeconds: number;
  durationSeconds: number;
  onTimeChange: (seconds: number) => void;
  onDurationChange: (seconds: number) => void;
  onPlayingChange: (playing: boolean) => void;
}

function resolveStreamUrl(streamPath: string): string {
  if (/^https?:\/\//i.test(streamPath)) {
    return streamPath;
  }
  return `${currentApiBase()}${streamPath}`;
}

export default function RealMultiviewVideoGrid({
  streams,
  layout,
  playing,
  playbackRate,
  playheadSeconds,
  durationSeconds,
  onTimeChange,
  onDurationChange,
  onPlayingChange,
}: RealMultiviewVideoGridProps) {
  const videoRefs = useRef<Record<string, HTMLVideoElement | null>>({});
  const masterCameraId = streams[0]?.camera_id ?? null;
  const [loadedCameraIds, setLoadedCameraIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [failedCameraIds, setFailedCameraIds] = useState<Set<string>>(
    () => new Set(),
  );

  const visibleStreams = useMemo(() => {
    if (layout === "1x1") return streams.slice(0, 1);
    if (layout === "1x2") return streams.slice(0, 2);
    if (layout === "3-view") return streams.slice(0, 3);
    return streams.slice(0, 4);
  }, [layout, streams]);

  useEffect(() => {
    Object.values(videoRefs.current).forEach((video) => {
      if (!video) return;
      video.playbackRate = playbackRate;
      if (playing) {
        void video.play().catch(() => {
          const cameraId = Object.entries(videoRefs.current).find(
            ([, current]) => current === video,
          )?.[0];
          if (cameraId) {
            setFailedCameraIds((previous) => new Set(previous).add(cameraId));
          }
        });
      } else {
        video.pause();
      }
    });
  }, [playbackRate, playing]);

  useEffect(() => {
    Object.values(videoRefs.current).forEach((video) => {
      if (!video) return;
      if (Math.abs(video.currentTime - playheadSeconds) > 0.25) {
        video.currentTime = Math.max(0, playheadSeconds);
      }
    });
  }, [masterCameraId, playheadSeconds]);

  useEffect(() => {
    setLoadedCameraIds(new Set());
    setFailedCameraIds(new Set());
    Object.values(videoRefs.current).forEach((video) => {
      if (video) video.pause();
    });
  }, [streams]);

  if (streams.length === 0) {
    return (
      <Alert
        type="warning"
        showIcon
        message="当前 Episode 没有可播放的真实视频"
        description="请先将 Hugging Face 真机视频入库并关联到该 Episode；系统不会用示意图冒充真实数据。"
      />
    );
  }

  return (
    <div>
      <div
        style={{
          display: "grid",
          gap: 10,
          gridTemplateColumns: layout === "1x1" ? "1fr" : "1fr 1fr",
        }}
      >
        {visibleStreams.map((stream, index) => {
          const isMaster = index === 0;
          return (
            <div
              key={stream.camera_id}
              style={
                layout === "3-view" && index === 0
                  ? { gridColumn: "1 / span 2" }
                  : undefined
              }
            >
              <div
                style={{
                  position: "relative",
                  overflow: "hidden",
                  border: "1px solid #1e293b",
                  borderRadius: 8,
                  background: "#020617",
                }}
              >
                <video
                  ref={(element) => {
                    videoRefs.current[stream.camera_id] = element;
                  }}
                  src={resolveStreamUrl(stream.stream_path)}
                  muted
                  playsInline
                  preload="metadata"
                  controls
                  aria-label={`真实视频：${stream.label}`}
                  style={{ width: "100%", display: "block", minHeight: 165 }}
                  onPlay={() => onPlayingChange(true)}
                  onPause={() => onPlayingChange(false)}
                  onTimeUpdate={(event) => {
                    if (isMaster) onTimeChange(event.currentTarget.currentTime);
                  }}
                  onSeeking={(event) => {
                    if (!isMaster) onTimeChange(event.currentTarget.currentTime);
                  }}
                  onSeeked={(event) => {
                    if (isMaster) onTimeChange(event.currentTarget.currentTime);
                  }}
                  onLoadedMetadata={(event) => {
                    const video = event.currentTarget;
                    setLoadedCameraIds((previous) => {
                      const next = new Set(previous);
                      next.add(stream.camera_id);
                      return next;
                    });
                    if (isMaster && Number.isFinite(video.duration)) {
                      onDurationChange(video.duration);
                    }
                  }}
                  onError={() =>
                    setFailedCameraIds((previous) =>
                      new Set(previous).add(stream.camera_id),
                    )
                  }
                />
                <Tag
                  color="blue"
                  style={{
                    position: "absolute",
                    top: 8,
                    left: 8,
                    margin: 0,
                    pointerEvents: "none",
                  }}
                >
                  {stream.label}
                </Tag>
                {failedCameraIds.has(stream.camera_id) ? (
                  <Typography.Text
                    type="danger"
                    style={{
                      position: "absolute",
                      left: 8,
                      bottom: 8,
                      padding: "2px 6px",
                      background: "rgba(127, 29, 29, 0.9)",
                    }}
                  >
                    该视角加载失败，其余视角仍可继续审看
                  </Typography.Text>
                ) : null}
                <Typography.Text
                  style={{
                    position: "absolute",
                    right: 8,
                    top: 8,
                    padding: "2px 6px",
                    color: "#e2e8f0",
                    background: "rgba(15, 23, 42, 0.78)",
                    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                    fontSize: 11,
                    pointerEvents: "none",
                  }}
                >
                  F{Math.round(playheadSeconds * (stream.fps ?? 30))} ·{" "}
                  {formatPlaybackClock(playheadSeconds)}
                </Typography.Text>
              </div>
            </div>
          );
        })}
      </div>
      <Typography.Text type="secondary" style={{ display: "block", marginTop: 6 }}>
        已加载 {loadedCameraIds.size}/{visibleStreams.length} 路真实视频 · 主时钟 {formatPlaybackClock(playheadSeconds)} /{" "}
        {formatPlaybackClock(durationSeconds)} · 所有视角跟随主视角同步
      </Typography.Text>
    </div>
  );
}
