export type Role = "admin" | "enrollment_specialist" | "employer_hr" | "auditor";
export type PlanType = "medical" | "dental" | "vision";
export type Tier = "employee_only" | "employee_spouse" | "employee_children" | "family";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  employer_id: string | null;
  permissions: string[];
}
export interface Employer {
  id: string;
  name: string;
  group_number: string;
  ein: string;
  industry: string | null;
  state: string;
  is_active: boolean;
  member_count: number | null;
  plan_count: number | null;
}
export interface Plan {
  id: string;
  employer_id: string;
  name: string;
  plan_type: PlanType;
  carrier: string;
  plan_year_start: string;
  plan_year_end: string;
  rates: Partial<Record<Tier, string>>;
  employer_contribution_pct: string;
}
export interface Member {
  id: string;
  employer_id: string;
  subscriber_id: string | null;
  relationship_to_subscriber: "self" | "spouse" | "child" | "domestic_partner";
  employee_number: string | null;
  first_name: string;
  last_name: string;
  hire_date: string | null;
  ssn_masked: string;
}
export interface MemberPHI {
  id: string;
  ssn: string;
  date_of_birth: string;
  email: string | null;
  phone: string | null;
  address: string | null;
}
export interface Enrollment {
  id: string;
  member_id: string;
  plan_id: string;
  coverage_tier: Tier;
  effective_date: string;
  termination_date: string | null;
  status: "active" | "terminated";
  termination_reason: string | null;
  member_name: string;
  plan_name: string;
  plan_type: PlanType;
  monthly_premium: string | null;
  employer_monthly: string | null;
  employee_monthly: string | null;
}
export interface DocumentMeta {
  id: string;
  document_type: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  uploaded_at: string;
}
export interface AuditEvent {
  id: number;
  occurred_at: string;
  actor_email: string | null;
  actor_role: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  request_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
  hash: string;
  prev_hash: string;
}
export interface Dashboard {
  employers: number;
  plans: number;
  members: number;
  subscribers: number;
  active_enrollments: number;
  enrollments_by_plan_type: Record<string, number>;
  monthly_premium_total: string;
  recent_audit_events: number;
}

export const TIER_LABEL: Record<Tier, string> = {
  employee_only: "Employee only",
  employee_spouse: "Employee + spouse",
  employee_children: "Employee + children",
  family: "Family",
};
export const ROLE_LABEL: Record<Role, string> = {
  admin: "Administrator",
  enrollment_specialist: "Enrollment specialist",
  employer_hr: "Employer HR",
  auditor: "Auditor",
};
