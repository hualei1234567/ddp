import { apiClient, type ApiClient } from "./api";
import {
  asRecord,
  ContractValidationError,
  readBoolean,
  readOptionalNumber,
  readOptionalString,
  readString,
  readUuid,
} from "./validation";
import { projectPath, requireIdentifier } from "./projectScope";

export interface EpisodeCameraStream {
  camera_id: string;
  label: string;
  asset_id: string;
  stream_path: string;
  width: number | null;
  height: number | null;
  fps: number | null;
  duration_seconds: number | null;
  source_dataset: string | null;
  hf_video_key: string | null;
}

export interface EpisodeCameraStreams {
  episode_id: string;
  source_dataset: string | null;
  robot_type: string | null;
  fps: number | null;
  duration_seconds: number | null;
  inherited_from_project: boolean;
  streams: EpisodeCameraStream[];
}

function parseStream(value: unknown, path: string): EpisodeCameraStream {
  const record = asRecord(value, path);
  return {
    camera_id: readString(record, "camera_id", `${path}.camera_id`),
    label: readString(record, "label", `${path}.label`),
    asset_id: readUuid(record, "asset_id", `${path}.asset_id`),
    stream_path: readString(record, "stream_path", `${path}.stream_path`),
    width: readOptionalNumber(record, "width", `${path}.width`),
    height: readOptionalNumber(record, "height", `${path}.height`),
    fps: readOptionalNumber(record, "fps", `${path}.fps`),
    duration_seconds: readOptionalNumber(
      record,
      "duration_seconds",
      `${path}.duration_seconds`,
    ),
    source_dataset: readOptionalString(
      record,
      "source_dataset",
      `${path}.source_dataset`,
    ),
    hf_video_key: readOptionalString(
      record,
      "hf_video_key",
      `${path}.hf_video_key`,
    ),
  };
}

export function parseEpisodeCameraStreams(value: unknown): EpisodeCameraStreams {
  const record = asRecord(value, "Episode 多视角媒体");
  const rawStreams = record.streams;
  if (!Array.isArray(rawStreams)) {
    throw new ContractValidationError("Episode 多视角媒体.streams 必须是数组");
  }
  return {
    episode_id: readUuid(record, "episode_id", "Episode 多视角媒体.episode_id"),
    source_dataset: readOptionalString(
      record,
      "source_dataset",
      "Episode 多视角媒体.source_dataset",
    ),
    robot_type: readOptionalString(
      record,
      "robot_type",
      "Episode 多视角媒体.robot_type",
    ),
    fps: readOptionalNumber(record, "fps", "Episode 多视角媒体.fps"),
    duration_seconds: readOptionalNumber(
      record,
      "duration_seconds",
      "Episode 多视角媒体.duration_seconds",
    ),
    inherited_from_project: readBoolean(
      record,
      "inherited_from_project",
      "Episode 多视角媒体.inherited_from_project",
    ),
    streams: rawStreams.map((item, index) =>
      parseStream(item, `Episode 多视角媒体.streams[${index}]`),
    ),
  };
}

export interface EpisodeMediaStreamsApi {
  getCameraStreams: (
    projectId: string,
    episodeId: string,
    options?: { signal?: AbortSignal },
  ) => Promise<EpisodeCameraStreams>;
}

export function createEpisodeMediaStreamsApi(
  client: ApiClient,
): EpisodeMediaStreamsApi {
  return {
    getCameraStreams(projectId, episodeId, options) {
      return client.get(
        projectPath(
          projectId,
          `/episodes/${requireIdentifier(episodeId, "episode_id")}/camera-streams`,
        ),
        {
          signal: options?.signal,
          validate: parseEpisodeCameraStreams,
        },
      );
    },
  };
}

export const episodeMediaStreamsApi = createEpisodeMediaStreamsApi(apiClient);
