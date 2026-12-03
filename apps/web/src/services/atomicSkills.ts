import { apiClient } from "./api";

export interface FpsInterval {
  min_fps: number;
  max_fps: number;
  min_inclusive: boolean;
  max_inclusive: boolean;
  label?: string;
}

export interface AtomicSkill {
  skill_id: string;
  project_id: string;
  action_id: string;
  name: string;
  description: string;
  fps_interval: FpsInterval & { label: string };
  expert_key: string;
  version: number;
  enabled: boolean;
  extension_config: Record<string, unknown>;
  match_level: "EXACT_COVER" | "PARTIAL_OVERLAP" | "DISJOINT" | null;
  overlap_warning: string | null;
  created_at: string;
  updated_at: string;
}

export interface AtomicSkillListResponse {
  total: number;
  items: AtomicSkill[];
}

export interface AtomicSkillCreatePayload {
  action_id: string;
  name: string;
  description?: string;
  fps_interval: FpsInterval;
  expert_key: string;
  version?: number;
  enabled?: boolean;
  extension_config?: Record<string, unknown>;
}

export interface AtomicSkillUpdatePayload {
  name?: string;
  description?: string;
  fps_interval?: FpsInterval;
  expert_key?: string;
  enabled?: boolean;
  extension_config?: Record<string, unknown>;
}

export interface IntervalOverlapWarning {
  binding_a_id: string;
  action_a_id: string;
  binding_b_id: string;
  action_b_id: string;
  message: string;
}

export interface AnnotationAtomicAction {
  binding_id: string;
  project_id: string;
  target_type: "ASSIGNMENT" | "EPISODE" | "RECORD";
  target_id: string;
  skill_id: string;
  action_id: string;
  skill_name: string;
  skill_version: number;
  expert_key: string;
  fps_interval: FpsInterval & { label: string };
  match_level: string;
  match_warning: string | null;
  notes: string | null;
  created_at: string;
}

export interface AnnotationAtomicActionListResponse {
  total: number;
  items: AnnotationAtomicAction[];
  interval_overlap_warnings: IntervalOverlapWarning[];
}

export const atomicSkillsApi = {
  listSkills(
    projectId: string,
    params?: {
      q?: string;
      expert_key?: string;
      enabled?: boolean;
      fps_min?: number;
      fps_max?: number;
      fps_min_inclusive?: boolean;
      fps_max_inclusive?: boolean;
    },
  ): Promise<AtomicSkillListResponse> {
    const query = new URLSearchParams();
    if (params?.q) query.set("q", params.q);
    if (params?.expert_key) query.set("expert_key", params.expert_key);
    if (params?.enabled !== undefined) query.set("enabled", String(params.enabled));
    if (params?.fps_min !== undefined) query.set("fps_min", String(params.fps_min));
    if (params?.fps_max !== undefined) query.set("fps_max", String(params.fps_max));
    if (params?.fps_min_inclusive !== undefined) {
      query.set("fps_min_inclusive", String(params.fps_min_inclusive));
    }
    if (params?.fps_max_inclusive !== undefined) {
      query.set("fps_max_inclusive", String(params.fps_max_inclusive));
    }
    const qs = query.toString();
    return apiClient.get<AtomicSkillListResponse>(
      `/api/v1/projects/${projectId}/atomic-skills${qs ? `?${qs}` : ""}`,
    );
  },

  createSkill(
    projectId: string,
    payload: AtomicSkillCreatePayload,
  ): Promise<AtomicSkill> {
    return apiClient.request<AtomicSkill>(
      `/api/v1/projects/${projectId}/atomic-skills`,
      { method: "POST", body: payload },
    );
  },

  updateSkill(
    projectId: string,
    skillId: string,
    payload: AtomicSkillUpdatePayload,
  ): Promise<AtomicSkill> {
    return apiClient.request<AtomicSkill>(
      `/api/v1/projects/${projectId}/atomic-skills/${skillId}`,
      { method: "PATCH", body: payload },
    );
  },

  disableSkill(projectId: string, skillId: string): Promise<AtomicSkill> {
    return apiClient.request<AtomicSkill>(
      `/api/v1/projects/${projectId}/atomic-skills/${skillId}/disable`,
      { method: "POST", body: {} },
    );
  },

  publishVersion(
    projectId: string,
    skillId: string,
    payload: AtomicSkillUpdatePayload,
  ): Promise<AtomicSkill> {
    return apiClient.request<AtomicSkill>(
      `/api/v1/projects/${projectId}/atomic-skills/${skillId}/versions`,
      { method: "POST", body: payload },
    );
  },

  listBindings(
    projectId: string,
    targetId: string,
    targetType: "ASSIGNMENT" | "EPISODE" | "RECORD" = "ASSIGNMENT",
  ): Promise<AnnotationAtomicActionListResponse> {
    const query = new URLSearchParams({
      target_id: targetId,
      target_type: targetType,
    });
    return apiClient.get<AnnotationAtomicActionListResponse>(
      `/api/v1/projects/${projectId}/annotation-atomic-actions?${query.toString()}`,
    );
  },

  bindAction(
    projectId: string,
    payload: {
      target_type?: "ASSIGNMENT" | "EPISODE" | "RECORD";
      target_id: string;
      skill_id: string;
      fps_interval: FpsInterval;
      notes?: string;
    },
  ): Promise<AnnotationAtomicAction> {
    return apiClient.request<AnnotationAtomicAction>(
      `/api/v1/projects/${projectId}/annotation-atomic-actions`,
      { method: "POST", body: payload },
    );
  },

  deleteBinding(projectId: string, bindingId: string): Promise<void> {
    return apiClient.request<void>(
      `/api/v1/projects/${projectId}/annotation-atomic-actions/${bindingId}`,
      { method: "DELETE" },
    );
  },

  listCompositeSkills(
    projectId: string,
    params?: { q?: string; category?: string; enabled?: boolean },
  ): Promise<{ items: CompositeSkill[] }> {
    const query = new URLSearchParams();
    if (params?.q) query.set("q", params.q);
    if (params?.category) query.set("category", params.category);
    if (params?.enabled !== undefined) query.set("enabled", String(params.enabled));
    const qs = query.toString();
    return apiClient.get<{ items: CompositeSkill[] }>(
      `/api/v1/projects/${projectId}/composite-skills${qs ? `?${qs}` : ""}`,
    );
  },

  createCompositeSkill(
    projectId: string,
    payload: CompositeSkillCreatePayload,
  ): Promise<CompositeSkill> {
    return apiClient.request<CompositeSkill>(
      `/api/v1/projects/${projectId}/composite-skills`,
      { method: "POST", body: payload },
    );
  },

  updateCompositeSkill(
    projectId: string,
    compositeSkillId: string,
    payload: Partial<CompositeSkillCreatePayload>,
  ): Promise<CompositeSkill> {
    return apiClient.request<CompositeSkill>(
      `/api/v1/projects/${projectId}/composite-skills/${compositeSkillId}`,
      { method: "PATCH", body: payload },
    );
  },

  deleteCompositeSkill(projectId: string, compositeSkillId: string): Promise<void> {
    return apiClient.request<void>(
      `/api/v1/projects/${projectId}/composite-skills/${compositeSkillId}`,
      { method: "DELETE" },
    );
  },

  applyCompositeSkill(
    projectId: string,
    compositeSkillId: string,
    payload: {
      target_type: "ASSIGNMENT" | "EPISODE" | "RECORD";
      target_id: string;
      include_optional?: boolean;
    },
  ): Promise<{
    composite_skill_id: string;
    composite_name: string;
    created_count: number;
    skipped_count: number;
    overlap_warnings: string[];
  }> {
    return apiClient.request(
      `/api/v1/projects/${projectId}/composite-skills/${compositeSkillId}/apply`,
      { method: "POST", body: payload },
    );
  },
};

export type CompositeExecutionMode = "SEQ" | "PARALLEL" | "RECOVERY";

export interface CompositeSkillStep {
  step_id: string;
  step_order: number;
  atomic_skill_id: string;
  action_id: string;
  skill_name: string;
  expert_key: string;
  fps_min: number;
  fps_max: number;
  execution_mode: CompositeExecutionMode;
  parallel_group: string | null;
  optional: boolean;
  transition_note: string;
}

export interface CompositeSkill {
  composite_skill_id: string;
  project_id: string;
  composite_key: string;
  name: string;
  description: string;
  category: string;
  version: number;
  enabled: boolean;
  pre_condition: string;
  post_condition: string;
  extension_config: Record<string, unknown>;
  step_count: number;
  steps: CompositeSkillStep[];
  created_at: string;
  updated_at: string;
}

export interface CompositeSkillCreatePayload {
  composite_key: string;
  name: string;
  description?: string;
  category?: string;
  pre_condition?: string;
  post_condition?: string;
  enabled?: boolean;
  steps: Array<{
    atomic_skill_id: string;
    execution_mode: CompositeExecutionMode;
    parallel_group?: string | null;
    optional?: boolean;
    transition_note?: string;
  }>;
}
