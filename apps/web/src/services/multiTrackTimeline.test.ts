import { describe, expect, it } from "vitest";

import {
  getTrackFrameRange,
  validateTrackOverlap,
  type TrackSegmentItem,
} from "./multiTrackTimeline";

const segment = (startFrame: number, endFrame: number): TrackSegmentItem => ({
  id: `${startFrame}-${endFrame}`,
  track: "l2_success",
  label: "已有标注",
  startSeconds: startFrame / 30,
  endSeconds: endFrame / 30,
  startFrame,
  endFrame,
});

describe("多轨道帧区间校验", () => {
  it("允许相邻闭区间从上一段结束帧加一开始", () => {
    expect(
      validateTrackOverlap(
        "l2_failure",
        61,
        70,
        [segment(48, 60)],
        undefined,
        30,
      ),
    ).toBeNull();
  });

  it("拒绝共享边界帧，避免 60/60 重叠", () => {
    const error = validateTrackOverlap(
      "l2_failure",
      60,
      70,
      [segment(48, 60)],
      undefined,
      30,
    );
    expect(error).toContain("F48~F60");
    expect(error).toContain("下一段必须从上一段结束帧+1开始");
  });

  it("兼容旧草稿并按 fps 推导帧范围", () => {
    expect(
      getTrackFrameRange(
        {
          id: "legacy",
          track: "L2",
          label: "旧草稿",
          startSeconds: 48 / 30,
          endSeconds: 60 / 30,
        },
        30,
      ),
    ).toEqual({ startFrame: 48, endFrame: 60 });
  });
});
