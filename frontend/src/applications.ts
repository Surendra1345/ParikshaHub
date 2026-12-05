export interface Credentials {
  applicant_id: string;
  token: string;
}

export interface Application {
  name: string;
  status: string;
  payments: { order_id: string; status: string; amount_paise: number }[];
  refunds: { order_id: string; status: string }[];
}

export interface NewApplication {
  name: string;
  date_of_birth: string;
  district_preferences: string[];
}

export const districts = Array.from({ length: 30 }, (_, i) => `District ${String(i + 1).padStart(2, "0")}`);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/registration${path}`, init);
  if (!response.ok) throw new Error(`Request failed (${response.status}). Please try again.`);
  return (await response.json()) as T;
}

const owner = (who: Credentials) => ({ "x-applicant-token": who.token });

export const apply = (details: NewApplication) =>
  request<Credentials>("/applications", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(details),
  });

export const payFee = (who: Credentials) =>
  request(`/applications/${who.applicant_id}/payment`, { method: "POST", headers: owner(who) });

export const loadApplication = (who: Credentials) =>
  request<Application>(`/applications/${who.applicant_id}`, { headers: owner(who) });

/** What the candidate is told about their fee. */
export function feeState(application: Application): "paid" | "waiting" | "unpaid" {
  if (application.status === "CONFIRMED") return "paid";
  return application.payments.some((p) => p.status === "CREATED" || p.status === "PENDING") ? "waiting" : "unpaid";
}
