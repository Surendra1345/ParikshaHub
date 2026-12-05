import type { Credentials } from "./applications";

export interface MyCard {
  status: "ISSUED" | "NOT_ISSUED";
  stage?: string;
  version?: number;
  district?: string;
  centre_id?: string;
  shift?: number;
  seat_no?: number;
  exam_date?: string;
  reporting_time?: string;
  start_time?: string;
}

export interface CardCheck {
  valid: boolean;
  reason?: string;
  centre_id?: string;
  shift?: number;
  seat_no?: number;
  exam_date?: string;
  reporting_time?: string;
  start_time?: string;
}

const owner = (who: Credentials) => ({ "x-applicant-token": who.token });

/** Until the fee reaches seat allocation the card service knows nothing; that is "not issued" too. */
export async function loadCard(who: Credentials): Promise<MyCard> {
  const response = await fetch(`/api/allocation/cards/mine/${who.applicant_id}`, { headers: owner(who) });
  if (response.status === 404) return { status: "NOT_ISSUED" };
  if (!response.ok) throw new Error("The admit card service is busy. It will be tried again by itself.");
  return (await response.json()) as MyCard;
}

export async function downloadCard(who: Credentials): Promise<void> {
  const response = await fetch(`/api/allocation/cards/mine/${who.applicant_id}/pdf`, { headers: owner(who) });
  if (!response.ok) throw new Error("The admit card could not be downloaded.");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = "admit-card.pdf";
  link.click();
  URL.revokeObjectURL(link.href);
}
