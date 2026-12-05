import type { Credentials } from "./applications";

export interface Message {
  kind: string;
  subject: string;
  text: string;
  at: string | null;
  channels: Record<string, string>;
}

const names: Record<string, string> = { whatsapp: "WhatsApp", sms: "SMS", mail: "Mail" };
const words: Record<string, string> = {
  PENDING: "waiting to be sent",
  SENDING: "being sent",
  SENT: "sent",
  DELIVERED: "delivered",
  MAILED: "sent",
  UNCONFIRMED: "not confirmed",
  NO_ADDRESS: "no address",
};

export const channelSummary = (channels: Record<string, string>) =>
  Object.entries(channels)
    .map(([channel, status]) => `${names[channel] ?? channel}: ${words[status] ?? status.toLowerCase()}`)
    .join(" · ");

/** Nothing is known about a candidate until the fee is settled; that is "no messages". */
export async function loadMessages(who: Credentials): Promise<Message[]> {
  const response = await fetch(`/api/notify/messages/mine/${who.applicant_id}`, {
    headers: { "x-applicant-token": who.token },
  });
  if (response.status === 404) return [];
  if (!response.ok) throw new Error("messages unavailable");
  return (await response.json()) as Message[];
}
