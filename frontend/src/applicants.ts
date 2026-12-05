import { staffRequest } from "./staff";

export interface Applicant {
  applicant_id: string;
  registration_no: string | null;
  name: string;
  email: string;
  first_post: string | null;
  paid: boolean;
}

export interface ApplicantPage {
  total: number;
  paid: number;
  matching: number;
  page_size: number;
  applicants: Applicant[];
}

export interface CardState {
  seat: { centre_id: string; shift: number; seat_no: number } | null;
  card: string | null;
}

export type NoticeState = Record<string, string>;

export interface Row {
  applicant: Applicant;
  seat: string;
  card: string;
  notice: string;
}

const sent = ["DELIVERED", "SENT", "MAILED"];
const channelNames: Record<string, string> = { whatsapp: "WhatsApp", sms: "SMS", mail: "mail" };

/** The channels that carried the "admit card is ready" message, or how far it got. */
export function noticeText(notice: NoticeState | undefined): string {
  const channels = Object.entries(notice ?? {});
  if (channels.length === 0) return "—";
  const through = channels.filter(([, status]) => sent.includes(status)).map(([name]) => channelNames[name] ?? name);
  if (through.length) return `Sent: ${through.join(", ")}`;
  return channels.some(([, status]) => status === "PENDING" || status === "SENDING") ? "Sending" : "Not confirmed";
}

export function toRow(applicant: Applicant, card: CardState | undefined, notice: NoticeState | undefined): Row {
  const seat = card?.seat;
  return {
    applicant,
    seat: seat ? `${seat.centre_id}, shift ${seat.shift}, seat ${seat.seat_no}` : "—",
    card: card?.card === "ISSUED" ? "Released" : card?.card === "QUEUED" ? "Being prepared" : applicant.paid ? "Not released" : "—",
    notice: noticeText(notice),
  };
}

/** One page of applicants, with what the seat and message services know about each. */
export async function loadApplicants(session: string, search: string, fee: string, page: number) {
  const query = new URLSearchParams({ search, fee, page: String(page) });
  const list = await staffRequest<ApplicantPage>(session, `/registration/staff/applicants?${query}`);
  const ids = { applicant_ids: list.applicants.map((a) => a.applicant_id) };
  // A service that is down leaves its columns empty instead of hiding the applicants.
  const [cards, notices] = await Promise.all([
    staffRequest<Record<string, CardState>>(session, "/allocation/cards/status", ids).catch(() => null),
    staffRequest<Record<string, NoticeState>>(session, "/notify/notices/status", ids).catch(() => null),
  ]);
  return {
    list,
    incomplete: cards === null || notices === null,
    rows: list.applicants.map((a) => toRow(a, cards?.[a.applicant_id], notices?.[a.applicant_id])),
  };
}
