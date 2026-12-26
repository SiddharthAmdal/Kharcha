import type { JsonRecord } from './client'

export type MoneyValue = number | string | null

export interface SavingsGoalResponse extends JsonRecord {
  id?: string
  goal_id?: string
  name?: string
  title?: string
  target_amount?: MoneyValue
  current_amount?: MoneyValue
  saved_amount?: MoneyValue
  progress_percent?: number
}

export interface ImpulseShieldItem extends JsonRecord {
  id?: string
  item_id?: string
  assessment_id?: string
  item_name?: string
  price?: MoneyValue
  expires_at?: string
  hours_remaining?: number
}

export interface FinancialSnapshotResponse extends JsonRecord {
  as_of?: string
  days_remaining_in_cycle?: number
  monthly_allowance?: MoneyValue
  bank_balance?: MoneyValue
  cash_balance?: MoneyValue
  total_available?: MoneyValue
  reserved_commitments?: MoneyValue
  emergency_reserve?: MoneyValue
  pending_goal_contributions?: MoneyValue
  safe_to_spend?: MoneyValue
  safe_per_day?: MoneyValue
  safe_per_week?: MoneyValue
  total_spent_this_cycle?: MoneyValue
}

export interface DashboardResponse extends JsonRecord {
  snapshot?: FinancialSnapshotResponse
  safe_to_spend?: MoneyValue
  true_safe_to_spend_after_splits?: MoneyValue
  bank_balance?: MoneyValue
  cash_balance?: MoneyValue
  money_saved_by_resisting?: MoneyValue
  impulses_dodged_count?: number
  total_owed_to_you?: MoneyValue
  total_you_owe?: MoneyValue
  net_split_balance?: MoneyValue
  goals_summary?: SavingsGoalResponse[]
  primary_savings_goal?: SavingsGoalResponse
  savings_goal?: SavingsGoalResponse
  shield_items?: ImpulseShieldItem[]
}

export interface LanguageOption extends JsonRecord {
  code?: string
  language_code?: string
  name?: string
  native_name?: string
}

export interface LanguagesResponse extends JsonRecord {
  languages?: LanguageOption[]
  items?: LanguageOption[]
}

export interface LeakInsight extends JsonRecord {
  id?: string
  title?: string
  description?: string
  amount?: MoneyValue
  category?: string
}

export interface LeaksResponse extends JsonRecord {
  insights?: LeakInsight[]
  leaks?: LeakInsight[]
  items?: LeakInsight[]
}

export interface ShieldResponse extends JsonRecord {
  items?: ImpulseShieldItem[]
  shield_items?: ImpulseShieldItem[]
  active_items?: ImpulseShieldItem[]
}

export interface PurchaseAssessmentResponse extends JsonRecord {
  id?: string
  assessment_id?: string
  verdict?: 'BUY' | 'WAIT' | 'AVOID' | string
  buy_probability?: number
  wait_probability?: number
  avoid_probability?: number
  shortfall?: MoneyValue
  coaching_message?: string
  audio_base64?: string
  assessment?: PurchaseAssessmentResponse
  result?: PurchaseAssessmentResponse
}

export interface CashCheckinResponse extends JsonRecord {
  id?: string
  draft_id?: string
  merchant?: string
  amount?: MoneyValue
  category?: string
  payment_method?: string
  audio_base64?: string
}

export interface CashReconcileResponse extends JsonRecord {
  status?: string
  delta?: MoneyValue
  cash_balance?: MoneyValue
}

export interface ReceiptIngestResponse extends JsonRecord {
  id?: string
  draft_id?: string
  merchant?: string
  amount?: MoneyValue
  category?: string
}

export interface SplitEntryResponse extends JsonRecord {
  id?: string
  split_id?: string
  person_name?: string
  amount?: MoneyValue
  direction?: 'owed_to_you' | 'you_owe' | string
  description?: string
}

export interface SplitResponse extends JsonRecord {
  id?: string
  draft_id?: string
  summary?: string
  splits?: SplitEntryResponse[]
  people?: SplitEntryResponse[]
  participants?: SplitEntryResponse[]
  items?: SplitEntryResponse[]
}

export interface SplitLedgerResponse extends JsonRecord {
  splits?: SplitEntryResponse[]
  items?: SplitEntryResponse[]
}

export interface AssistantResponse extends JsonRecord {
  answer?: string
  response?: string
  message?: string
  text?: string
  audio_base64?: string
}

export interface WeeklyBriefResponse extends JsonRecord {
  digest_payload?: JsonRecord | string
  grounded_script?: string
  audio_base64?: string
  week_label?: string
}

export interface VoiceCloneResponse extends JsonRecord {
  cloned_voice_id?: string
  voice_id?: string
  id?: string
  audio_base64?: string
  preview_audio_base64?: string
}

export interface SimulationResponse extends JsonRecord {
  projected_timeline?: string | number
  timeline?: string | number
  months_to_goal?: number
  projected_amount?: MoneyValue
  progress_percent?: number
  explanation?: string
}
