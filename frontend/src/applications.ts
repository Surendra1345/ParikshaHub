export interface Credentials {
  applicant_id: string;
  token: string;
}

export interface NewApplication {
  name: string;
  guardian_name: string;
  date_of_birth: string;
  gender: string;
  mobile: string;
  email: string;
  address: string;
  pincode: string;
  home_district: string;
  qualification: string;
  needs_wheelchair_access: boolean;
  needs_scribe: boolean;
  district_preferences: string[];
  post_preferences: string[];
  declaration: boolean;
}

export interface Application extends Omit<NewApplication, "declaration"> {
  status: string;
  applied_at: string;
  registration_no?: string | null;
  payments: { order_id: string; status: string; amount_paise: number; paid_at?: string | null }[];
  refunds: { order_id: string; status: string }[];
}

export const genders: Record<string, string> = { female: "Female", male: "Male", other: "Other" };

export const qualifications: Record<string, string> = {
  "10th": "Class 10",
  "12th": "Class 12",
  diploma: "Diploma",
  graduate: "Graduate",
  postgraduate: "Postgraduate",
};

export const MINIMUM_AGE = 18;

/** The latest date of birth that is old enough today. */
export function latestBirthDate(today: Date): string {
  const day = new Date(Date.UTC(today.getFullYear() - MINIMUM_AGE, today.getMonth(), today.getDate()));
  return day.toISOString().slice(0, 10);
}

export function readForm(form: FormData): NewApplication {
  const text = (name: string) => String(form.get(name) ?? "").trim();
  return {
    name: text("name"),
    guardian_name: text("guardian_name"),
    date_of_birth: text("date_of_birth"),
    gender: text("gender"),
    mobile: text("mobile"),
    email: text("email"),
    address: text("address"),
    pincode: text("pincode"),
    home_district: text("home_district"),
    qualification: text("qualification"),
    needs_wheelchair_access: form.has("needs_wheelchair_access"),
    needs_scribe: form.has("needs_scribe"),
    district_preferences: [1, 2, 3].map((i) => text(`preference${i}`)),
    post_preferences: [1, 2, 3, 4, 5].map((i) => text(`post${i}`)).filter(Boolean),
    declaration: form.has("declaration"),
  };
}

/** What the browser cannot check by itself before a step is left. */
export function stepProblem(step: number, details: NewApplication): string {
  if (step === 2 && new Set(details.district_preferences).size !== 3) return "Choose three different exam districts.";
  return "";
}

/** Label and value pairs, used to review an application before and after submitting. */
export function summary(
  a: Omit<NewApplication, "declaration">,
  nameOfPost: (code: string) => string = (code) => code,
): [string, string][] {
  const needs = [a.needs_wheelchair_access && "Wheelchair accessible room", a.needs_scribe && "Scribe"].filter(Boolean);
  return [
    ["Full name", a.name],
    ["Father's, mother's or guardian's name", a.guardian_name],
    ["Date of birth", a.date_of_birth],
    ["Gender", genders[a.gender] ?? a.gender],
    ["Mobile number", a.mobile],
    ["Email", a.email],
    ["Address", `${a.address}, ${a.pincode}`],
    ["Home district", a.home_district],
    ["Highest qualification", qualifications[a.qualification] ?? a.qualification],
    ["Accessibility needs", needs.join(", ") || "None"],
    ["Posts applied for", a.post_preferences.map((code, i) => `${i + 1}. ${nameOfPost(code)}`).join("\n")],
    ["Exam district preferences", a.district_preferences.map((d, i) => `${i + 1}. ${d}`).join("\n")],
  ];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/registration${path}`, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const reason = typeof body?.detail === "string" ? body.detail : "please check the details and try again";
    throw new Error(`Request failed (${response.status}): ${reason}.`);
  }
  return (await response.json()) as T;
}

const owner = (who: Credentials) => ({ "x-applicant-token": who.token });

export const payFee = (who: Credentials) =>
  request<{ order_id: string; status: string }>(`/applications/${who.applicant_id}/payment`, { method: "POST", headers: owner(who) });

export const loadApplication = (who: Credentials) =>
  request<Application>(`/applications/${who.applicant_id}`, { headers: owner(who) });

/** What the candidate is told about their fee. */
export function feeState(application: Application): "paid" | "waiting" | "unpaid" {
  if (application.status === "CONFIRMED") return "paid";
  return application.payments.some((p) => p.status === "CREATED" || p.status === "PENDING") ? "waiting" : "unpaid";
}
