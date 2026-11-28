// Monkeypr — front-end types and labels.
// All scoring (AML rules + ML model + final score) runs on the backend on
// PythonAnywhere (see /ml/engine.py). The website only sends the user's answers
// (never the name) and displays the result it gets back.

export type IncomeType =
  | "salary"
  | "internship"
  | "scholarship"
  | "family_gift"
  | "resale"
  | "freelance"
  | "crypto"
  | "betting"
  | "forward_for_someone"
  | "other";

export type Method = "bank_transfer" | "payment_app" | "cheque" | "cash" | "crypto_wallet";
export type Payer = "employer" | "platform" | "institution" | "family" | "friend" | "unknown";
export type Evidence = "official" | "statement_only" | "none";
export type Frequency = "one_off" | "weekly" | "monthly" | "irregular";

export const FREQUENCY_LABEL: Record<Frequency, string> = {
  monthly: "Every month",
  weekly: "Every week",
  irregular: "Irregularly (enter the total for the last 12 months)",
  one_off: "One time",
};

// How the amount is shown next to a source
export const FREQUENCY_SHORT: Record<Frequency, string> = {
  monthly: "/ month",
  weekly: "/ week",
  irregular: "over 12 months",
  one_off: "one-off",
};

export interface IncomeEntry {
  id: string;
  type: IncomeType;
  amount: number; // EUR
  frequency: Frequency;
  method: Method;
  payer: Payer;
  evidence: Evidence;
  note?: string;
}

export type Purpose = "open_account" | "large_deposit" | "rent" | "loan" | "other";
export type Status = "student" | "working_student" | "employed" | "other";

export interface Profile {
  name: string;
  age: number;
  status: Status;
  purpose: Purpose;
}

export const TYPE_LABEL: Record<IncomeType, string> = {
  salary: "Job / part-time salary",
  internship: "Internship stipend",
  scholarship: "Scholarship or grant",
  family_gift: "Gift or allowance from family",
  resale: "Selling items online (Vinted, eBay…)",
  freelance: "Freelance / side hustle",
  crypto: "Crypto or trading gains",
  betting: "Betting or gaming winnings",
  forward_for_someone: "Money I received to pass on to someone else",
  other: "Other",
};

export const METHOD_LABEL: Record<Method, string> = {
  bank_transfer: "Bank transfer",
  payment_app: "Payment app (PayPal, Lydia, Bizum, Revolut…)",
  cheque: "Cheque",
  cash: "Cash",
  crypto_wallet: "Crypto wallet",
};

export const PAYER_LABEL: Record<Payer, string> = {
  employer: "Employer",
  platform: "Platform (Vinted, Uber, Malt…)",
  institution: "School, state or official body",
  family: "Family member",
  friend: "Friend",
  unknown: "Someone I don't really know",
};

export const EVIDENCE_LABEL: Record<Evidence, string> = {
  official: "Official document (payslip, contract, invoice, platform report, gift letter)",
  statement_only: "Only my bank statement",
  none: "Nothing",
};

export const PURPOSE_LABEL: Record<Purpose, string> = {
  open_account: "Opening a bank account",
  large_deposit: "Explaining a large deposit",
  rent: "Renting a flat",
  loan: "Student loan or credit",
  other: "Other",
};

export const STATUS_LABEL: Record<Status, string> = {
  student: "Student (no job)",
  working_student: "Student with a job",
  employed: "Employed",
  other: "Other",
};

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "https://monkeypr.pythonanywhere.com";

const MULT: Record<Frequency, number> = { one_off: 1, weekly: 52, monthly: 12, irregular: 1 };
export const annualise = (e: IncomeEntry) => e.amount * MULT[e.frequency];

export type Severity = "info" | "warning" | "critical";

export interface Flag {
  severity: Severity;
  title: string;
  detail: string;
  points: number;
}

export type MlLabel = "Low" | "Medium" | "High";

export interface MlFactor { feature: string; impact: number; text: string }

export interface MlPrediction {
  label: MlLabel;
  confidence: number;
  probabilities: Record<MlLabel, number>;
  risk_probability: number; // P(High) + 0.5 × P(Medium), 0–1
  top_risk_factors: MlFactor[];
  top_reassuring_factors: MlFactor[];
}

export const ML_LABEL_TEXT: Record<MlLabel, string> = {
  Low: "Low risk",
  Medium: "Medium risk",
  High: "High risk",
};

export interface EntryResult {
  entry: IncomeEntry;
  annual: number;
  risk: number; // rules risk 0–100
  reasons: string[];
  documents: string[];
  ml: MlPrediction;
  score: number; // combined 0–100 for this source (70% rules + 30% ML), computed by the backend
  level: "low" | "medium" | "high";
}

export interface Assessment {
  score: number; // final 0–100
  rulesScore: number;
  mlScore: number;
  rulesWeight: number;
  band: { label: string; tone: "green" | "amber" | "orange" | "red"; summary: string };
  totalAnnual: number;
  purpose: { title: string; items: string[] } | null; // what this user's goal (rent, loan…) requires
  entries: EntryResult[];
  flags: Flag[];
  tips: string[];
}

// Sends the answers to the backend and returns the full assessment.
export async function fetchAssessment(profile: Profile, entries: IncomeEntry[]): Promise<Assessment> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 15000);
  try {
    const r = await fetch(`${API_BASE}/api/assess`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        profile: { age: profile.age, status: profile.status, purpose: profile.purpose }, // no name
        entries: entries.map(({ id, type, amount, frequency, method, payer, evidence }) => ({
          id, type, amount, frequency, method, payer, evidence,
        })),
      }),
      signal: ctrl.signal,
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data?.error || `HTTP ${r.status}`);
    return data as Assessment;
  } finally {
    clearTimeout(timer);
  }
}

export const DEMO_PROFILE: Profile = { name: "Lucía Martín", age: 19, status: "working_student", purpose: "rent" };

export const DEMO_ENTRIES: IncomeEntry[] = [
  { id: "d1", type: "salary", amount: 650, frequency: "monthly", method: "bank_transfer", payer: "employer", evidence: "official" },
  { id: "d2", type: "family_gift", amount: 3000, frequency: "one_off", method: "bank_transfer", payer: "family", evidence: "none" },
  { id: "d3", type: "resale", amount: 1440, frequency: "irregular", method: "payment_app", payer: "platform", evidence: "statement_only" },
  { id: "d4", type: "other", amount: 950, frequency: "one_off", method: "cash", payer: "friend", evidence: "none" },
];
