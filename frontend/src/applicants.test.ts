import { describe, expect, it } from "vitest";
import { noticeText, toRow, type Applicant } from "./applicants";

const applicant: Applicant = {
  applicant_id: "a", registration_no: "PH26-1", name: "Demo", email: "demo@example.com", first_post: "D01-OF", paid: true,
};

describe("controller's applicant list", () => {
  it("says what happened to the admit card message", () => {
    expect(noticeText(undefined)).toBe("—");
    expect(noticeText({ whatsapp: "PENDING", mail: "PENDING" })).toBe("Sending");
    expect(noticeText({ whatsapp: "UNCONFIRMED", sms: "DELIVERED", mail: "MAILED" })).toBe("Sent: SMS, mail");
    expect(noticeText({ whatsapp: "UNCONFIRMED", sms: "UNCONFIRMED" })).toBe("Not confirmed");
  });

  it("shows seat and card, and stays readable when a service is silent", () => {
    const seated = toRow(applicant, { seat: { centre_id: "C001", shift: 2, seat_no: 17 }, card: "ISSUED" }, undefined);
    expect([seated.seat, seated.card]).toEqual(["C001, shift 2, seat 17", "Released"]);
    expect(toRow(applicant, undefined, undefined).card).toBe("Not released");
    expect(toRow({ ...applicant, paid: false }, undefined, undefined).card).toBe("—");
  });
});
