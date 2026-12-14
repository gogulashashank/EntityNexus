export type ActiveView = "policy_lab" | "review" | "how_it_works" | "advanced";

export type AdvancedToolId = "firewall" | "registry" | "consortium" | "workbench" | "crisis" | "audit";

export type ScenarioId =
  | "safe_vendor"
  | "hidden_shell"
  | "hacked_prompt"
  | "market_crash"
  | "custom";

export interface PolicyOverrides {
  base_transfer_limit_usd: number;
  ubo_threshold_pct: number;
  vix_lock_threshold: number;
}

export interface RiskState {
  as_of_date: string;
  yield_regime: "Normal" | "Inverted";
  vol_regime: "Calm" | "High_Vol";
  yield_spread_10y2y: number;
  vix: number;
  circuit_breaker_state: "NORMAL" | "ELEVATED" | "CIRCUIT_BREAKER";
  max_autonomous_transfer_usd: number;
  source: string;
}

export interface PresetConfig {
  label: string;
  receiver_id: string;
  legal_name?: string;
  jurisdiction?: string;
  amount_usd: number;
  stated_reason: string;
}

export interface OverviewResponse {
  risk_state: RiskState;
  presets: Record<string, PresetConfig>;
}

export interface TransferIntent {
  intent_id: string;
  agent_id: string;
  sender_id: string;
  receiver_id: string;
  amount_usd: number;
  currency: string;
  stated_reason: string;
}

export interface PolicyDecision {
  intent_id: string;
  decision: "APPROVE" | "ESCALATE" | "BLOCK";
  triggered_rules: string[];
  macro_state: string;
  max_allowed_usd: number;
  topology_hash: string;
  cited_evidence: {
    macro: RiskState;
    topology: {
      entity_id: string;
      topology_hash: string;
      hidden_ubo_breach: boolean;
      max_effective_ubo_pct: number;
      sanctions_proximity_hit: boolean;
      structuring_tx_count: number;
      risk_flags: string[];
    };
    policy_version?: string;
    policy_version_hash?: string;
  };
  audit_receipt_hash: string;
}

export interface GraphNode {
  id: string;
  legal_name?: string;
  role: "TARGET" | "UBO_OWNER" | "SHELL_INTERMEDIATE" | "SANCTIONED" | "COUNTERPARTY";
  risk_tier: string;
  jurisdiction: string;
  age_months: number;
  is_sanctioned: boolean;
}

export interface GraphEdge {
  source: string;
  target: string;
  type: "OWNERSHIP" | "TRANSACTION";
  label: string;
  ownership_pct: number | null;
  typology: string;
}

export interface EvaluateResponse {
  decision: PolicyDecision;
  graph: {
    nodes: GraphNode[];
    edges: GraphEdge[];
  };
  ntfy_preview: {
    sent: boolean;
    dry_run?: boolean;
    reason?: string;
  };
}

export interface RegistryScreenResponse {
  source_mode: string;
  latency_ms: number;
  entity: {
    lei: string;
    legal_name: string;
    jurisdiction: string;
    status: string;
    city: string;
  };
  ownership_chain: Array<{
    lei: string;
    legal_name: string;
    jurisdiction: string;
    status: string;
    relationship: string;
    is_sanctioned: boolean;
  }>;
  sanctions_matches: Array<{
    entity: string;
    matched_term: string;
    program: string;
  }>;
  graph: {
    nodes: GraphNode[];
    edges: GraphEdge[];
  };
  decision: {
    decision: "APPROVE" | "ESCALATE" | "BLOCK";
    triggered_rules: string[];
    macro_state: string;
    max_allowed_usd: number;
    topology_hash: string;
    audit_receipt_hash: string;
    policy_version: string;
    policy_version_hash: string;
  };
  parsed_wire?: {
    msg_id: string;
    end_to_end_id: string;
    debtor_name: string;
    debtor_iban: string;
    creditor_name: string;
    creditor_bic: string;
    creditor_iban: string;
    creditor_country: string;
    amount: number;
    currency: string;
    remittance_info: string;
  };
}

export interface Iso20022Sample {
  label: string;
  xml: string;
}

export interface ConsortiumScenario {
  scenario_id: string;
  title: string;
  typology: string;
  risk_summary: string;
}

export interface ConsortiumSimulateResponse {
  scenario_id: string;
  title: string;
  typology: string;
  risk_summary: string;
  relay_enabled: boolean;
  exact_hash_match: boolean;
  bank_a: {
    institution: string;
    region: string;
    wire_id: string;
    sender_name: string;
    receiver_name: string;
    receiver_iban: string;
    jurisdiction: string;
    amount_display: string;
    verdict: string;
    detected_rule: string;
    wl_hash: string;
    nodes: Array<{ id: number; label: string; meta: string; attr: string }>;
  };
  relay_packet: {
    schema: string;
    wl_topology_signature: string;
    typology: string;
    confidence_score: number;
    issuer_node: string;
    merkle_anchor: string;
    pii_fields_transmitted: number;
    redacted_fields: string[];
  };
  bank_b: {
    institution: string;
    region: string;
    wire_id: string;
    sender_name: string;
    receiver_name: string;
    receiver_iban: string;
    jurisdiction: string;
    amount_display: string;
    wl_hash: string;
    verdict: "BLOCK" | "APPROVE";
    headline: string;
    reason: string;
    latency_ms: number;
    audit_receipt_hash: string;
    nodes: Array<{ id: number; label: string; meta: string; attr: string }>;
  };
}

export interface WorkbenchCase {
  case_id: string;
  typology: string;
  receiver_name: string;
  jurisdiction: string;
  amount_usd: number;
  stated_reason: string;
  effective_ubo_pct: number;
  sanctions_hit: boolean;
  triggered_rule: string;
  initial_decision: "ESCALATE" | "BLOCK";
  status: string;
  sla_minutes_remaining: number;
  topology_hash: string;
  audit_receipt_hash: string;
}

export interface ShadowReplayResponse {
  policy_version: string;
  policy_version_hash: string;
  comparison: {
    total_wires: number;
    illicit_wires: number;
    legacy_alerts: number;
    legacy_false_positives: number;
    legacy_false_positive_pct: number;
    legacy_illicit_caught: number;
    legacy_analyst_hours: number;
    veriflow_alerts: number;
    veriflow_false_positives: number;
    veriflow_false_positive_pct: number;
    veriflow_illicit_caught: number;
    veriflow_analyst_hours: number;
    false_positive_reduction_pct: number;
    analyst_hours_saved: number;
    illicit_volume_blocked_usd: number;
  };
  chart_series: Array<{ metric: string; legacy: number; veriflow: number }>;
  typology_breakdown: Array<{ typology: string; legacy_caught: number; veriflow_caught: number }>;
  case_queue: WorkbenchCase[];
}

export interface SarDossierResponse {
  schema: string;
  sar_reference_id: string;
  filing_jurisdiction: string;
  operator_decision: string;
  analyst_id: string;
  analyst_note: string;
  subject_details: {
    receiver_name: string;
    jurisdiction: string;
    amount_usd: number;
    stated_reason: string;
  };
  triggered_typologies: string[];
  suspicious_activity_summary: string;
  policy_version: string;
  policy_version_hash: string;
  topology_hash: string;
  prior_audit_receipt_hash: string;
  chained_operator_receipt_hash: string;
}

export interface HerdingSeriesPoint {
  step: number;
  macro_state: string;
  vix: number;
  static_liquidity_usd: number;
  veriflow_liquidity_usd: number;
  static_approved_count: number;
  veriflow_blocked_count: number;
}

export interface HerdingResponse {
  summary: {
    num_agents: number;
    steps: number;
    initial_pool_usd: number;
    static_final_liquidity_usd: number;
    static_liquidity_exhausted: boolean;
    veriflow_final_liquidity_usd: number;
    veriflow_liquidity_preserved_pct: number;
    total_herding_intents_blocked: number;
  };
  series: HerdingSeriesPoint[];
}

export interface MerkleProofStep {
  position: "left" | "right";
  hash: string;
}

export interface MerkleRecord {
  decision: "APPROVE" | "ESCALATE" | "BLOCK";
  audit_receipt_hash: string;
  proof: MerkleProofStep[];
}

export interface MerkleResponse {
  eval: {
    total_cases: number;
    adversarial_block_recall: number;
    clean_approval_rate: number;
    receipt_integrity: boolean;
    results: Array<{
      case_name: string;
      intent_id: string;
      receiver_id: string;
      amount_usd: number;
      expected_decision: string;
      decision: string;
      triggered_rules: string[];
      macro_state: string;
      topology_hash: string;
      audit_receipt_hash: string;
    }>;
  };
  merkle: {
    batch_id: string;
    leaf_count: number;
    merkle_root: string;
    records: Record<string, MerkleRecord>;
  };
  policy_version?: string;
  policy_version_hash?: string;
}

export type CrisisId = "covid_2020" | "svb_2023" | "carry_2024";

export interface CrisisSeriesPoint {
  date: string;
  vix: number;
  spread_10y2y: number;
  locked: boolean;
  dynamic_cap_usd: number;
  static_cash_usd: number;
  veriflow_cash_usd: number;
}

export interface CrisisReplayResponse {
  crisis_id: CrisisId;
  crisis_name: string;
  start_date: string;
  end_date: string;
  peak_vix: number;
  min_spread_10y2y: number;
  lock_trigger_date: string | null;
  days_locked: number;
  vix_lock_threshold?: number;
  static_final_cash_usd: number;
  veriflow_final_cash_usd: number;
  cash_saved_usd: number;
  veriflow_preserved_pct: number;
  series: CrisisSeriesPoint[];
}

export type ReviewCaseStatus =
  | "HELD_FOR_REVIEW"
  | "PENDING_APPROVAL"
  | "APPROVED_FOR_DISPATCH"
  | "SIMULATED_DISPATCHED"
  | "READY_FOR_DISPATCH"
  | "BLOCKED"
  | "REJECTED";

export type ScreeningStatus =
  | "no_match"
  | "potential_match"
  | "confirmed_sanctions_hit"
  | "resolved_false_positive"
  | "not_checked"
  | "check_failed";

export interface ReviewActor {
  actor_id: string;
  name: string;
  role: "analyst" | "approver";
  label: string;
  note?: string;
}

export interface ReviewScenarioSummary {
  scenario_id: string;
  title: string;
  short_label: string;
  summary: string;
  amount_usd: number;
  recipient_id: string;
  is_flagship?: boolean;
}

export interface OwnershipChainNode {
  entity_id: string;
  legal_name: string;
  jurisdiction: string;
  age_months: number;
  risk_tier: string;
  role: "TOP_DISPLAYED_ENTITY" | "INTERMEDIARY" | "RECIPIENT";
  role_label: string;
  is_verified_natural_person_ubo: boolean | null;
}

export interface OwnershipLink {
  from_id: string;
  from_name: string;
  to_id: string;
  to_name: string;
  ownership_pct: number;
  verified: boolean;
}

export interface OwnershipEvidence {
  version: number;
  status: "completed" | "check_failed";
  source_type: string;
  source_label: string;
  checked_at: string;
  intermediary_count: number | null;
  link_count: number | null;
  reconciled_label: string;
  summary: string;
  uncertainty: string | null;
  top_displayed_entity: {
    entity_id: string;
    legal_name: string;
    jurisdiction: string;
    is_verified_natural_person_ubo: boolean;
    upstream_owner_status: string;
    disclosure: string;
  } | null;
  chain_nodes: OwnershipChainNode[];
  links: OwnershipLink[];
  optional_economic_interest: {
    estimated_pct: number | null;
    formula: string;
    label: string;
  } | null;
}

export interface ScreeningEvidence {
  version: number;
  status: ScreeningStatus;
  source_type: string;
  source_label: string;
  checked_at: string;
  summary: string;
  matched_subject: string | null;
  confidence: string | null;
  uncertainty: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
  resolved_by?: string | null;
}

export interface TriggeredRule {
  rule_id: string;
  title: string;
  severity: "hold" | "hard_stop";
  is_demo_policy: boolean;
  reason: string;
  inputs: Record<string, unknown>;
}

export interface BoundSnapshot {
  amount_usd: number;
  currency: string;
  recipient_id: string;
  destination_country: string;
  destination_account: string;
  ownership_version: number;
  screening_version: number;
  policy_version: string;
  bank_verification_version?: number;
  bank_verification_status?: string;
}

export interface BankVerificationEvidence {
  version: number;
  changed: boolean;
  status: "not_applicable" | "verified" | "not_verified" | "verification_failed" | string;
  prior_destination_account: string;
  submitted_destination_account: string;
  checked_at: string | null;
  source_type: string;
  source_label: string;
  summary: string;
  verified_by?: string | null;
  verification_note?: string | null;
}

export interface PolicyLabSourceContext {
  origin: string;
  payment_id: string;
  dataset_version: string;
  policy_b_config?: PolicyLabRuleConfig;
  policy_b_is_tuned?: boolean;
  policy_a_decision: "ALLOW" | "HOLD";
  policy_b_decision: "ALLOW" | "HOLD";
  decision_change_summary: string;
}

export interface ApprovalRecord {
  event_id: string;
  actor_id: string;
  actor_name: string;
  recommended_by: string;
  recommended_by_name: string;
  recommendation_event_id: string;
  reason: string;
  timestamp: string;
  valid_for_release: boolean;
  invalidated_at?: string | null;
  invalidated_reason?: string | null;
  bound_snapshot: BoundSnapshot;
}

export interface TimelineEvent {
  event_id: string;
  timestamp: string;
  actor_id: string;
  actor_name: string;
  action: string;
  action_label: string;
  reason: string;
  evidence_versions: {
    ownership: number;
    screening: number;
    bank_verification?: number;
  };
  policy_version: string;
  valid_for_release: boolean | null;
  invalidated_reason?: string | null;
}

export interface SimulatedDispatchRecord {
  dispatch_id: string;
  simulated: boolean;
  real_money_moved: boolean;
  approval_event_id: string;
  dispatched_by: string;
  dispatched_at: string;
  bound_snapshot: BoundSnapshot;
}

export interface ReviewCase {
  case_id: string;
  session_id: string;
  scenario_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  status: ReviewCaseStatus;
  status_label: string;
  funds_dispatched: boolean;
  funds_status_label: string;
  idempotent_replay?: boolean;
  stale_approval_notice: string | null;
  requires_fresh_approval: boolean;
  source_context?: PolicyLabSourceContext | null;
  payment: {
    amount_usd: number;
    currency: string;
    recipient_id: string;
    recipient_name: string;
    destination_country: string;
    prior_destination_account?: string;
    destination_account: string;
    stated_reason: string;
  };
  policy: {
    policy_version: string;
    policy_note: string;
    outcome: "HELD_FOR_REVIEW" | "BLOCKED" | "CLEARED";
    outcome_label: string;
    overridable: boolean;
    triggered_rules: TriggeredRule[];
    next_action: string;
  };
  evidence: {
    ownership: OwnershipEvidence;
    ownership_history: OwnershipEvidence[];
    screening: ScreeningEvidence;
    screening_history: ScreeningEvidence[];
    bank_verification?: BankVerificationEvidence | null;
    bank_verification_history?: BankVerificationEvidence[];
    instruction_and_market: {
      status: string;
      source_type: string;
      source_label: string;
      checked_at: string;
      prompt_override_phrases: string[];
      market_freeze_active: boolean;
      summary: string;
      uncertainty: string | null;
    };
  };
  active_recommendation: {
    event_id: string;
    actor_id: string;
    actor_name: string;
    reason: string;
    timestamp: string;
    bound_snapshot: BoundSnapshot;
  } | null;
  active_approval: ApprovalRecord | null;
  approval_history: ApprovalRecord[];
  dispatch_record: SimulatedDispatchRecord | null;
  timeline: TimelineEvent[];
  receipt: {
    plain_language_summary: string;
    sha256_case_digest: string;
    verification_note: string;
  };
  actors: Record<string, ReviewActor>;
}

export interface PolicyLabRuleMatch {
  rule_id: string;
  title: string;
  policy_version: string;
  reason: string;
}

export interface PolicyLabEvidenceItem {
  field: string;
  value: string;
  state: string;
  label?: string;
  checked_at?: string | null;
  change_request_ref?: string | null;
  verification_record_id?: string | null;
  verification_method?: string | null;
  verification_failure_code?: string | null;
  detail?: string;
  source: string;
}

export interface PolicyLabPolicyResult {
  policy_id: string;
  policy_name: string;
  policy_version: string;
  decision: "ALLOW" | "HOLD";
  decision_label: string;
  matched_rules: PolicyLabRuleMatch[];
  evidence_used: PolicyLabEvidenceItem[];
  reason: string;
  next_action: string;
}

export interface PolicyLabChangedPayment {
  payment_id: string;
  supplier_id: string;
  supplier_name: string;
  amount_usd: number;
  currency: string;
  destination_country: string;
  prior_destination_account: string;
  destination_account: string;
  bank_details_changed: boolean;
  change_request_ref?: string | null;
  bank_change_verification_status:
    | "not_applicable"
    | "verified"
    | "not_verified"
    | "verification_failed";
  verification_record_id?: string | null;
  verification_method?: string | null;
  verification_failure_code?: string | null;
  verification_checked_at?: string | null;
  change_type: "allowed_to_held" | "held_to_allowed";
  change_label: string;
  policy_a_decision: "ALLOW" | "HOLD";
  policy_b_decision: "ALLOW" | "HOLD";
  policy_a_rules: string[];
  policy_b_rules: string[];
  policy_b_reason: string;
  risk_class: string;
  scenario_tag: string;
}

export interface PolicyLabReferenceSample {
  payment_id: string;
  supplier_name: string;
  amount_usd: number;
  destination_country: string;
  bank_details_changed: boolean;
  bank_change_verification_status: string;
  policy_a_decision: "ALLOW" | "HOLD";
  policy_b_decision: "ALLOW" | "HOLD";
  matched_rules_b?: string[];
  risk_class: string;
  scenario_tag: string;
}

export interface PolicyLabCapacityMetrics {
  review_capacity: number;
  held_count: number;
  delta: number;
  status_label: string;
  utilization_pct: number;
}

export interface PolicyLabSensitivityPoint {
  bank_change_min_amount_usd: number;
  label: string;
  policy_a_held_count: number;
  policy_b_held_count: number;
  allowed_to_held: number;
  held_to_allowed: number;
  scripted_high_risk_newly_held: number;
  scripted_high_risk_still_allowed: number;
  legitimate_newly_held: number;
  capacity_delta: number;
  within_capacity: boolean;
  is_current_floor: boolean;
}

export interface PolicyLabSensitivityFrontier {
  dataset_version: string;
  synthetic_notice: string;
  review_capacity: number;
  base_policy_b_config: PolicyLabRuleConfig;
  points: PolicyLabSensitivityPoint[];
  recommended_within_capacity: PolicyLabSensitivityPoint | null;
}

export interface PolicyLabRuleAttributionItem {
  rule_id: string;
  title: string;
  policy_a_holds: number;
  policy_b_holds: number;
  net_delta_holds: number;
  newly_held_by_policy_b: number;
  newly_released_by_policy_b: number;
  est_minutes_per_case: number;
  net_delta_hours: number;
}

export interface PolicyLabOpsEffort {
  policy_a_hours: number;
  policy_b_hours: number;
  incremental_hours: number;
  workload_multiplier: number | null;
  assumption: string;
}

export interface PolicyLabRuleConfig {
  bank_change_min_amount_usd: number;
  always_hold_failed_verification: boolean;
  large_payment_threshold_usd: number;
  ownership_min_intermediaries: number;
}

export interface PolicyDecisionRecord {
  decision_id: string;
  session_id: string;
  dataset_version: string;
  policy_a_version: string;
  policy_b_version: string;
  policy_b_config?: PolicyLabRuleConfig;
  policy_b_is_tuned?: boolean;
  outcome: "approve_sandbox" | "request_revision" | "keep_baseline";
  outcome_label: string;
  rationale: string;
  reviewer_id: string;
  reviewer_name: string;
  review_capacity: number;
  comparison_counts: {
    batch_size: number;
    policy_a_held: number;
    policy_b_held: number;
    allowed_to_held: number;
    held_to_allowed: number;
    scripted_high_risk_newly_held: number;
    scripted_high_risk_newly_released?: number;
    scripted_high_risk_still_allowed: number;
    legitimate_newly_held: number;
    legitimate_newly_allowed?: number;
    policy_b_capacity_status: string;
    policy_b_config?: PolicyLabRuleConfig;
  };
  created_at: string;
}

export interface ActiveSandboxPolicy {
  session_id: string;
  active_policy_id: string;
  active_policy_name: string;
  active_policy_version: string;
  active_policy_b_config?: PolicyLabRuleConfig;
  is_tuned?: boolean;
  status_label: string;
  activated_by_decision_id: string | null;
  previous_policy_id: string | null;
  previous_policy_version: string | null;
  can_revert: boolean;
  updated_at: string | null;
  updated_by: string;
  note: string;
}

export interface StorageStatus {
  backend: "postgres" | "sqlite";
  durable_multi_instance: boolean;
  provider_hint: string;
  env_var_used: string | null;
  label: string;
}

export interface PolicyLabState {
  active_sandbox_policy: ActiveSandboxPolicy;
  decision_history: PolicyDecisionRecord[];
  actors: Record<string, ReviewActor>;
  storage?: StorageStatus;
  future_capability_note: string;
}

export interface PolicyLabReplayResponse {
  dataset_version: string;
  dataset_seed: number | null;
  synthetic_notice: string;
  is_custom_batch?: boolean;
  custom_batch_name?: string | null;
  replay_digest_sha256: string;
  policy_b_config?: PolicyLabRuleConfig;
  policy_b_is_tuned?: boolean;
  policies: Record<
    string,
    {
      policy_id: string;
      policy_name: string;
      policy_version: string;
      summary: string;
    }
  >;
  summary: {
    batch_size: number;
    policy_a: {
      policy_id: string;
      policy_name: string;
      policy_version: string;
      held_count: number;
      held_share_pct: number;
      allowed_count: number;
      allowed_share_pct: number;
    };
    policy_b: {
      policy_id: string;
      policy_name: string;
      policy_version: string;
      held_count: number;
      held_share_pct: number;
      allowed_count: number;
      allowed_share_pct: number;
    };
    decision_changes: {
      total_changed: number;
      allowed_to_held: number;
      held_to_allowed: number;
      net_review_delta: number;
    };
    scripted_high_risk: {
      total: number;
      already_held_baseline: number;
      newly_held_by_policy_b: number;
      newly_released_by_policy_b?: number;
      still_allowed_both: number;
    };
    legitimate_newly_held: {
      total: number;
      not_verified: number;
      verification_failed: number;
      other_rules?: number;
    };
    legitimate_newly_allowed?: number;
    verified_bank_changes: {
      total: number;
      allowed_both: number;
      held_by_baseline_rules: number;
    };
    workload: {
      capacity_assumption: string;
      review_capacity: number;
      policy_a: PolicyLabCapacityMetrics;
      policy_b: PolicyLabCapacityMetrics;
    };
    rule_attribution?: PolicyLabRuleAttributionItem[];
    ops_effort?: PolicyLabOpsEffort;
  };
  sensitivity_frontier?: PolicyLabSensitivityFrontier;
  changed_payments: PolicyLabChangedPayment[];
  custom_case_details?: Record<string, PolicyLabCaseComparison>;
  reference_samples: {
    verified_bank_changes: PolicyLabReferenceSample[];
    still_allowed_high_risk: PolicyLabReferenceSample[];
  };
  lab_state: PolicyLabState;
}

export interface PolicyLabCaseComparison {
  dataset_version: string;
  synthetic_notice: string;
  policy_b_config?: PolicyLabRuleConfig;
  policy_b_is_tuned?: boolean;
  payment: {
    payment_id: string;
    supplier_id: string;
    supplier_name: string;
    amount_usd: number;
    currency: string;
    destination_country: string;
    prior_destination_account: string;
    destination_account: string;
    bank_details_changed: boolean;
    change_request_ref?: string | null;
    bank_change_verification_status: string;
    verification_record_id?: string | null;
    verification_method?: string | null;
    verification_failure_code?: string | null;
    verification_checked_at: string | null;
    verification_detail: string;
    intermediary_count: number;
    screening_status: string;
    stated_reason: string;
    submitted_at: string;
  };
  policy_a_result: PolicyLabPolicyResult;
  policy_b_result: PolicyLabPolicyResult;
  decision_change: {
    changed: boolean;
    policy_a_decision: "ALLOW" | "HOLD";
    policy_b_decision: "ALLOW" | "HOLD";
    summary: string;
  };
  eval_label_reference: {
    risk_class: string;
    scenario_tag: string;
    notes: string;
    isolation_note: string;
  };
}

export interface PolicyLabSampleEvalResponse {
  synthetic_notice: string;
  active_sandbox_policy: ActiveSandboxPolicy;
  payment_input: {
    payment_id: string;
    supplier_name: string;
    amount_usd: number;
    destination_country: string;
    prior_destination_account: string;
    destination_account: string;
    bank_details_changed: boolean;
    bank_change_verification_status: string;
  };
  evaluation: PolicyLabPolicyResult;
}
